import os
import subprocess
import sys
import tkinter as tk
from tkinter import messagebox, ttk

from analytics import analyze_ballots, calculate_accuracy, plot_accuracy


def show_report(root, ballots, folder):
    def open_folder():
        try:
            if sys.platform == "win32":
                os.startfile(folder.resolve())
            else:
                subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(folder.resolve())])
        except OSError:
            messagebox.showinfo("圖表已儲存", str(folder.resolve()), parent=dialog)

    report = analyze_ballots(ballots, folder)
    s = report["summary"]
    counts = "　".join(f"{i} 號 {s[f'candidate_{i}']} 票" for i in (1, 2, 3))
    counts += f"　無效 {s['invalid']} 票　不確定 {s['uncertain']} 票"
    pages = [("得票統計", report["statistics_chart"])]
    samples = [b for b in ballots if b.expected is not None]
    if samples:
        results, labels = zip(*((b.result, b.expected) for b in samples))
        score = calculate_accuracy(results, labels)
        chart = plot_accuracy(results, labels, folder / "simulation.png")
        pages.append((f"模擬票準確率 {score['correct']}/{score['total']}", chart))
    if score := report["accuracy"]:
        pages.append((f"人工複檢相符 {score['correct']}/{score['total']}", report["accuracy_chart"]))

    images = [(title, tk.PhotoImage(file=path).subsample(2)) for title, path in pages]
    dialog = tk.Toplevel(root)
    dialog.title(f"選票統計　共 {len(ballots)} 張")
    dialog.transient(root)
    dialog.resizable(False, False)
    ttk.Label(dialog, text=counts, font=("TkDefaultFont", 15, "bold")).pack(pady=14)
    tabs = ttk.Notebook(dialog)
    tabs.pack(padx=18, fill="both", expand=True)
    for title, photo in images:
        view = tk.Label(tabs, image=photo, bg="white", borderwidth=0)
        view.image = photo
        tabs.add(view, text=title)
    ttk.Button(dialog, text="關閉", command=dialog.destroy).pack(side="right", padx=18, pady=12)
    ttk.Button(dialog, text="開啟圖表資料夾", command=open_folder).pack(side="left", padx=18, pady=12)
    if not report["accuracy"]:
        ttk.Label(dialog, text="完成人工複檢後可比對結果").pack(pady=15)
    dialog.bind("<Escape>", lambda event: dialog.destroy())
    dialog.update_idletasks()
    x = root.winfo_rootx() + (root.winfo_width() - dialog.winfo_reqwidth()) // 2
    y = root.winfo_rooty() + (root.winfo_height() - dialog.winfo_reqheight()) // 2
    dialog.geometry(f"+{max(x, 0)}+{max(y, 30)}")
    dialog.grab_set()
