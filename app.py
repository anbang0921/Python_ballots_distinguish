import json
import os
import tkinter as tk
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

os.environ.setdefault("OPENCV_IO_MAX_IMAGE_PIXELS", "20000000")
os.chdir(Path(__file__).resolve().parent)  # classifier 從專案目錄讀取 config.json
import cv2
import numpy as np
from classifier import classify_ballot

generate_ballots = None
if Path("generator.py").is_file():
    from generator import generate_ballots

BG, INK, GRAY, RED = "#f4f5f7", "#202328", "#616875", "#b83530"
PENDING = "尚未複檢"


@dataclass
class Ballot:
    name: str
    image: np.ndarray
    result: dict | None = None
    marked: bool = False
    review: str = PENDING


class BallotApp:
    def __init__(self, root):
        self.root = root
        self.ballots = []
        self.index = 0
        root.title("選票辨識")
        root.geometry("860x660+%d+%d" % (max(0, (root.winfo_screenwidth()-860)//2), max(40, (root.winfo_screenheight()-660)//2)))
        root.minsize(690, 490)
        bg, fg = BG, INK
        style = ttk.Style(root)
        if style.theme_use() == "aqua":
            with suppress(tk.TclError):
                root.tk.call("::tk::unsupported::MacWindowStyle", "appearance", root, "aqua")
            bg, fg = "systemWindowBackgroundColor", "systemLabelColor"
            for name in ("TButton", "TMenubutton"):
                style.map(name, foreground=[("disabled", "#939399"), ("pressed", "white")])
        root.configure(bg=bg)

        top = tk.Frame(root, bg=bg)
        top.pack(fill="x", padx=20, pady=16)
        self.upload = ttk.Button(top, text="上傳本機圖檔", command=self.upload_files)
        self.upload.pack(side="left")
        self.generate = ttk.Button(top, text="一鍵生成模擬票", command=self.generate_batch)
        self.generate.pack(side="left", padx=8)
        if generate_ballots is None:
            self.generate.state(["disabled"])
        self.next = ttk.Button(top, text="Next >", command=lambda: self.show(1))
        self.next.pack(side="right")
        self.count = tk.Label(top, bg=bg, fg=fg, width=9)
        self.count.pack(side="right")
        self.prev = ttk.Button(top, text="< Prev", command=lambda: self.show(-1))
        self.prev.pack(side="right")

        self.canvas = tk.Canvas(root, bg="white", highlightthickness=1, highlightbackground="#dadee5")
        self.canvas.pack(expand=True, fill="both", padx=22)
        self.canvas.bind("<Configure>", self.draw)
        bottom = tk.Frame(root, bg=bg)
        bottom.pack(fill="x", padx=20, pady=16)
        self.status = tk.Label(bottom, bg=bg, fg=fg, anchor="w", justify="left")
        self.status.pack(side="left")
        self.review = ttk.Menubutton(bottom, text="人工複檢")
        self.review.pack(side="right")
        self.menu = tk.Menu(self.review, tearoff=False)
        self.review.configure(menu=self.menu)
        self.choice = tk.StringVar()
        candidates = json.loads(Path("config.json").read_text(encoding="utf-8"))["candidates"]
        options = ["有效票 · " + name for name in candidates] + ["無效票", "不確定票"]
        for text in options:
            self.menu.add_radiobutton(label=text, value=text, variable=self.choice, command=self.save_review)
        self.menu.add_separator()
        self.menu.add_command(label="清除複檢紀錄", command=lambda: self.save_review(PENDING))
        self.result = ttk.Button(bottom, text="顯示結果圖", command=self.toggle_result)
        self.result.pack(side="right", padx=8)
        root.bind("<Left>", lambda event: self.show(-1))
        root.bind("<Right>", lambda event: self.show(1))
        self.show()

    def upload_files(self):
        paths = filedialog.askopenfilenames(title="選取選票", filetypes=[("圖片", "*.png *.jpg *.jpeg *.webp")])
        batch = []
        available = 256 * 1024**2 - sum(b.image.nbytes for b in self.ballots)
        for path in map(Path, paths):
            try:
                if path.stat().st_size > 10 * 1024 * 1024:
                    continue
                mode = cv2.IMREAD_COLOR if path.suffix.lower() in (".jpg", ".jpeg") else cv2.IMREAD_UNCHANGED
                image = cv2.imdecode(np.fromfile(path, np.uint8), mode)
                if image is None or image.shape[0] * image.shape[1] * 3 > available:
                    continue
                if image.dtype == np.uint16:
                    image = cv2.convertScaleAbs(image, alpha=1/257)
                if image.ndim == 2:
                    image = cv2.cvtColor(image, cv2.COLOR_GRAY2BGR)
                if image.shape[2] == 4:  # 透明區域以白色票紙為底
                    alpha = image[:, :, 3:].astype(np.uint16)
                    image = 255 - ((255 - image[:, :, :3]) * alpha // 255).astype(np.uint8)
                available -= image.nbytes
                batch.append(Ballot(path.name, image))
            except (OSError, cv2.error):
                continue
        self.add(batch)
        if len(batch) < len(paths):
            messagebox.showwarning("未載入部分圖片", f"已略過 {len(paths)-len(batch)} 張。請確認格式及大小，或分批開啟。")

    def generate_batch(self):
        if generate_ballots is None:
            return
        try:
            images = generate_ballots(10)
            if len(images) != 10 or any(img.shape != (400, 600, 3) or img.dtype != np.uint8 for img in images):
                raise ValueError("請回傳 10 張 600 × 400 的 BGR 圖片。")
        except Exception as error:
            messagebox.showerror("無法生成模擬票", str(error))
            return
        self.add([Ballot(f"模擬票 {i}", image) for i, image in enumerate(images, 1)])

    def add(self, batch):
        if batch:
            self.index = len(self.ballots)
            self.ballots.extend(batch)
            self.show()

    def toggle_result(self):
        ballot = self.ballots[self.index]
        if ballot.result is None:
            try:
                ballot.result = classify_ballot(ballot.image)
            except Exception as error:
                messagebox.showerror("無法辨識", str(error))
                return
        ballot.marked = not ballot.marked
        self.show()

    def save_review(self, value=None):
        self.ballots[self.index].review = value or self.choice.get()
        self.show()

    def show(self, step=0):
        total = len(self.ballots)
        self.index = max(0, min(self.index + step, total - 1))
        self.count.config(text=f"{self.index + 1 if total else 0} / {total}")
        self.prev.config(state="normal" if self.index else "disabled")
        self.next.config(state="normal" if self.index + 1 < total else "disabled")
        for button in (self.result, self.review):
            button.config(state="normal" if total else "disabled")
        if total:
            ballot = self.ballots[self.index]
            self.root.title(f"{ballot.name} — 選票辨識")
            self.choice.set(ballot.review)
            label = "尚未辨識"
            if ballot.result:
                status, winner = ballot.result["status"], ballot.result["winner"]
                label = {"valid": f"有效票 · {winner} 號", "invalid": "無效票", "uncertain": "不確定票"}[status]
            self.status.config(text=f"系統　{label}　　　人工　{ballot.review}")
            self.result.config(text="顯示原圖" if ballot.marked else "顯示結果圖")
        self.draw()

    def draw(self, event=None):
        c = self.canvas
        w, h = c.winfo_width(), c.winfo_height()
        if min(w, h) < 40:
            return
        c.delete("all")
        x, y = w // 2, h // 2
        if not self.ballots:
            c.create_rectangle(x-48, y-76, x+48, y-12, outline="#bdc4ce", width=2)
            for offset in (-16, 16):
                c.create_line(x+offset, y-76, x+offset, y-12, fill="#bdc4ce", width=2)
            c.create_line(x-48, y-34, x+48, y-34, fill="#bdc4ce", width=2)
            c.create_oval(x-10, y-65, x+10, y-45, outline=RED, width=2)
            c.create_line(x, y-65, x, y-45, fill=RED, width=2)
            c.create_line(x, y-55, x+7, y-62, fill=RED, width=2)
            c.create_text(x, y+24, text="尚未載入選票", fill=INK, font=("TkDefaultFont", 18, "bold"))
            c.create_text(x, y+57, text="可一次選取多張 PNG、JPG 或 WebP 圖片", fill=GRAY)
            return
        ballot = self.ballots[self.index]
        image = ballot.result["marked_image"] if ballot.marked else ballot.image
        height, width = image.shape[:2]
        scale = min((w-32)/width, (h-32)/height)
        size = (max(1, round(width*scale)), max(1, round(height*scale)))
        preview = cv2.resize(image, size, interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_LINEAR)
        self.photo = tk.PhotoImage(data=cv2.imencode(".png", preview)[1].tobytes())
        c.create_image(x, y, image=self.photo)


if __name__ == "__main__":
    window = tk.Tk()
    app = BallotApp(window)
    window.mainloop()
