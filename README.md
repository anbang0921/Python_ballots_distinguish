# 選票辨識系統 v1

## 啟動桌面版

使用 Python 3.10 以上版本，並確認已安裝 Tkinter。在專案資料夾執行以下指令。

```sh
python -m pip install -r requirements.txt
python app.py
```

macOS 也可以雙擊「開啟選票辨識.command」。程式會優先使用專案內的 `.venv`。

## 操作方式

1. 按「一鍵生成模擬票」，每次新增 10 張 600 × 400 的選票。也可以按「上傳本機圖檔」，一次選取多張 PNG、JPG 或 WebP。
2. 用 Prev、Next 或鍵盤左右鍵翻頁。按「顯示結果圖」查看印章位置與判定，再按「顯示原圖」比對。
3. 如果照片有歪斜，可以切換「校正照片」。長寬比為 3 比 2 的圖片預設不校正，其他比例預設開啟。模擬票直接辨識。
4. 按「人工複檢」記下這張票的判定。系統會保留原本的辨識結果，方便比對。
5. 按「統計全部」辨識所有已載入的選票並顯示圖表。模擬票準確率只比對產票時的答案，人工複檢相符率只計入已複檢的票。

圖表會依時間分別存到 `output/`。關閉程式後，模擬票和逐張複檢紀錄不會保留。

單張圖片上限為 10 MB、2,000 萬像素。圖片解碼後合計上限為 256 MiB，超過時請分批開啟。

## 模組分工

| 檔案 | 功能 |
| --- | --- |
| `create.py` | `make_ballot()` 產生一張選票和對應答案 |
| `alignment.py` | `align_ballot()` 校正照片 |
| `classifier.py`、`config.json` | `classify_ballot()` 辨識印章，回傳判定和標記圖 |
| `app.py`、`report_view.py` | 顯示選票、記錄複檢結果、切換統計圖表 |
| `analytics.py` | 統計票數，比對答案並產生圖表 |

## 對接 `classifier.py` 注意事項

### 1. 呼叫方式與輸入格式
```python
from classifier import classify_ballot

result = classify_ballot(img_bgr)
```
- **輸入 `img_bgr`**：必須是 OpenCV **BGR** 格式的 `numpy.ndarray`。
  - 若介面端拿到的是 **PIL RGB** 圖片，請先轉成 BGR 再傳入：
    ```python
    img_bgr = cv2.cvtColor(np.array(pil_img), cv2.COLOR_RGB2BGR)
    ```
- **設定檔**：執行時專案根目錄須有 `config.json`（含 `ballot` 與 `classifier` 區塊）。

### 2. 回傳格式（`dict`）
| 欄位 | 型別 | 說明 |
| --- | --- | --- |
| `status` | `str` | `"valid"`（有效）、`"invalid"`（無效）、`"uncertain"`（不確定） |
| `winner` | `str \| None` | 有效票回傳 `"1"`、`"2"` 或 `"3"`；其餘回傳 `None` |
| `tag_text` | `str` | 英文標籤：`VALID (#1~3)`、`INVALID (BLANK)`、`INVALID (MULTI)`、`UNCERTAIN` |
| `marked_image` | `numpy.ndarray` | 已框出紅印章（有效綠框／無效紅框／不確定橘框）並在左上角標示結果的 BGR 圖片 |

### 3. 判定規則（依中選會認定圖例）
- **有效票**：印章僅落在單一候選人整欄內（包含蓋在上方空白格、蓋在下方 `1/2/3` 數字區、同欄重複蓋章、壓在單一候選人的上方外框）。
- **不確定票**：單一印章橫跨在兩位候選人中間的分隔線上（1-2 或 2-3 之間），需人工複檢。
- **無效票**：兩位以上不同候選人皆被蓋章（複選），或三個欄位皆無印章（空白）。


## 第 5 部分：統計與畫圖（analytics.py）

接收 classifier 的辨識結果清單，產生選票統計圖與系統準確率圖，
圖片存放在 `output/`。需安裝 `matplotlib`（已列入 requirements.txt）。

```python
from analytics import create_report

# results 是 classify_ballot() 回傳 dict 的清單
# ground_truth 是正確答案清單，例如 ["1", "2", "invalid", ...]
report = create_report(results, ground_truth)
print(report["summary"])    # 各候選人得票、無效票、不確定票
print(report["accuracy"])   # 正確數與準確率
```

桌面介面可直接用 `analyze_ballots(ballots)`，會自動以人工複檢結果計算準確率。

測試：`python3 -m unittest test_analytics -v`
