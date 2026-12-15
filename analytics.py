"""第 5 部分：選票統計與系統準確率畫圖。

輸入格式與 classifier.classify_ballot() 的回傳值相容：
    {"status": "valid" | "invalid" | "uncertain",
     "winner": "1" | "2" | "3" | None,
     "tag_text": str,
     "marked_image": numpy.ndarray}

人工複檢 / 正確答案（ground truth）可使用下列任一格式：
    "1"、"2"、"3"、"invalid"、"uncertain"
    {"status": "valid", "winner": "1"} 等 dict
    桌面介面的複檢字串，例如「有效票 · 1號 候選人A」「無效票」「不確定票」
"""

from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

import matplotlib.pyplot as plt

LABELS = ["1", "2", "3", "invalid", "uncertain"]
DISPLAY_LABELS = ["Candidate 1", "Candidate 2", "Candidate 3", "Invalid", "Uncertain"]
COLORS = ["#3b82f6", "#22c55e", "#a855f7", "#ef4444", "#f59e0b"]


def result_label(result):
    """把 classifier 的 dict 轉成統一標籤：'1' / '2' / '3' / 'invalid' / 'uncertain'。"""
    if result is None:
        return None
    if isinstance(result, str):
        return parse_review_label(result)
    status = result.get("status")
    if status == "valid":
        return str(result.get("winner"))
    return status


def parse_review_label(text):
    """解析桌面介面的人工複檢字串；尚未複檢回傳 None。"""
    if not text or text == "尚未複檢":
        return None
    if text in LABELS:
        return text
    if "無效" in text:
        return "invalid"
    if "不確定" in text:
        return "uncertain"
    match = re.search(r"([123])\s*號", text)
    if match:
        return match.group(1)
    return None


def summarize_results(results):
    """統計各候選人得票、無效票、不確定票與有效票比例。"""
    results = list(results)
    labels = [result_label(r) for r in results]
    skipped = sum(1 for label in labels if label not in LABELS)
    labels = [label for label in labels if label in LABELS]
    counts = Counter(labels)
    total = len(labels)
    valid = sum(counts[str(i)] for i in (1, 2, 3))
    return {
        "total": total,
        "candidate_1": counts["1"],
        "candidate_2": counts["2"],
        "candidate_3": counts["3"],
        "invalid": counts["invalid"],
        "uncertain": counts["uncertain"],
        "valid": valid,
        "valid_rate": valid / total if total else 0.0,
        "skipped": skipped,  # None 或格式錯誤、未納入統計的筆數
    }


def calculate_accuracy(results, ground_truth):
    """比較系統判定與正確答案，回傳正確數、總數、準確率與逐類別統計。"""
    results = list(results)
    ground_truth = list(ground_truth)
    if len(results) != len(ground_truth):
        raise ValueError(
            f"結果與正確答案筆數不一致：{len(results)} != {len(ground_truth)}")
    pairs = []
    for result, truth in zip(results, ground_truth):
        predicted = result_label(result)
        expected = result_label(truth)
        if predicted in LABELS and expected in LABELS:
            pairs.append((predicted, expected))

    correct = sum(1 for predicted, expected in pairs if predicted == expected)
    per_label = {}
    for label in LABELS:
        total = sum(1 for _, expected in pairs if expected == label)
        hit = sum(1 for predicted, expected in pairs if expected == label and predicted == label)
        per_label[label] = {
            "correct": hit,
            "total": total,
            "accuracy": hit / total if total else None,
        }

    return {
        "correct": correct,
        "total": len(pairs),
        "accuracy": correct / len(pairs) if pairs else 0.0,
        "per_label": per_label,
    }


def _save(fig, save_path):
    if save_path:
        path = Path(save_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(path, dpi=150, bbox_inches="tight")
        plt.close(fig)
        return str(path)
    plt.show()
    plt.close(fig)
    return None


def plot_statistics(results, save_path="output/ballot_statistics.png"):
    """畫選票統計結果圖：三位候選人得票 + 無效票 + 不確定票。"""
    summary = summarize_results(results)
    values = [
        summary["candidate_1"],
        summary["candidate_2"],
        summary["candidate_3"],
        summary["invalid"],
        summary["uncertain"],
    ]

    fig, ax = plt.subplots(figsize=(8, 5))
    bars = ax.bar(DISPLAY_LABELS, values, color=COLORS)
    ax.set_title(f"Ballot Statistics (Total: {summary['total']})")
    ax.set_ylabel("Ballots")
    ax.set_ylim(0, max(values + [1]) * 1.2)
    for bar, value in zip(bars, values):
        ax.text(bar.get_x() + bar.get_width() / 2, value + 0.05, str(value),
                ha="center", va="bottom")
    fig.tight_layout()
    return _save(fig, save_path)


def plot_accuracy(results, ground_truth, save_path="output/accuracy.png"):
    """畫系統判斷準確率圖：整體正確 / 錯誤與準確率百分比。"""
    report = calculate_accuracy(results, ground_truth)
    correct = report["correct"]
    wrong = report["total"] - correct

    fig, ax = plt.subplots(figsize=(6, 5))
    bars = ax.bar(["Correct", "Incorrect"], [correct, wrong],
                  color=["#22c55e", "#ef4444"])
    ax.set_title(f"System Accuracy: {report['accuracy']:.1%} "
                 f"({correct}/{report['total']})")
    ax.set_ylabel("Ballots")
    ax.set_ylim(0, max(correct, wrong, 1) * 1.2)
    for bar, value in zip(bars, [correct, wrong]):
        ax.text(bar.get_x() + bar.get_width() / 2, value + 0.05, str(value),
                ha="center", va="bottom")
    fig.tight_layout()
    return _save(fig, save_path)


def create_report(results, ground_truth=None, output_dir="output"):
    """一次產生統計摘要、統計圖；有正確答案時再產生準確率圖。"""
    results = list(results)
    if ground_truth is not None:
        ground_truth = list(ground_truth) or None
    output_dir = Path(output_dir)
    report = {
        "summary": summarize_results(results),
        "statistics_chart": plot_statistics(
            results, output_dir / "ballot_statistics.png"),
        "accuracy": None,
        "accuracy_chart": None,
    }
    if ground_truth is not None:
        report["accuracy"] = calculate_accuracy(results, ground_truth)
        report["accuracy_chart"] = plot_accuracy(
            results, ground_truth, output_dir / "accuracy.png")
    return report


def analyze_ballots(ballots, output_dir="output"):
    """給桌面介面用：ballots 是 app.py 裡 Ballot 物件的清單。

    只統計已辨識（result 不為 None）的票；
    準確率只計算已人工複檢的票。
    """
    classified = [b for b in ballots if getattr(b, "result", None) is not None]
    results = [b.result for b in classified]
    reviewed = [(b.result, b.review) for b in classified
                if parse_review_label(getattr(b, "review", None)) is not None]
    ground_truth = [review for _, review in reviewed] or None
    reviewed_results = [result for result, _ in reviewed]
    report = create_report(results, None, output_dir)
    if ground_truth:
        report["accuracy"] = calculate_accuracy(reviewed_results, ground_truth)
        report["accuracy_chart"] = plot_accuracy(
            reviewed_results, ground_truth,
            Path(output_dir) / "accuracy.png")
    return report


if __name__ == "__main__":
    # 假資料示範：10 張票的辨識結果與正確答案
    demo_results = [
        {"status": "valid", "winner": "1"},
        {"status": "valid", "winner": "1"},
        {"status": "valid", "winner": "2"},
        {"status": "valid", "winner": "3"},
        {"status": "valid", "winner": "2"},
        {"status": "invalid", "winner": None},
        {"status": "uncertain", "winner": None},
        {"status": "valid", "winner": "3"},
        {"status": "invalid", "winner": None},
        {"status": "valid", "winner": "1"},
    ]
    demo_truth = ["1", "1", "2", "3", "3",
                  "invalid", "uncertain", "3", "invalid", "2"]

    report = create_report(demo_results, demo_truth)
    print("統計摘要：", report["summary"])
    print("準確率：", f"{report['accuracy']['accuracy']:.1%}",
          f"({report['accuracy']['correct']}/{report['accuracy']['total']})")
    print("統計圖：", report["statistics_chart"])
    print("準確率圖：", report["accuracy_chart"])
