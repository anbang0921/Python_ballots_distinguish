import os, cv2, csv, json, random, numpy as np, tkinter as tk
from PIL import Image, ImageDraw, ImageFont

DEFAULT_CFG = {
    "width": 600,
    "height": 400,
    "rows": {"top": 20, "mid": 200, "bottom": 380},
    "cols": [[30, 210], [210, 390], [390, 570]], 
    "stamp_radius": 20
}

def load_config(path="config.json"):
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    return DEFAULT_CFG

def draw_stamp(img, center, radius=20, color=(35,28,215), thickness=4):
    cx, cy = center
    cv2.circle(img, (cx,cy), radius, color, thickness, cv2.LINE_AA)
    cv2.line(img, (cx,cy-radius), (cx,cy+radius), color, thickness, cv2.LINE_AA)
    dx = dy = int(radius * np.cos(np.radians(45)))
    cv2.line(img, (cx,cy), (cx+dx,cy+dy), color, thickness, cv2.LINE_AA)
    return img

def make_ballot(cfg):
    w, h = cfg["width"], cfg["height"]
    top, mid, bot = cfg["rows"]["top"], cfg["rows"]["mid"], cfg["rows"]["bottom"]
    cols = cfg["cols"]
    r = cfg.get("stamp_radius", 20)

    img = Image.new("RGB", (w,h), "white")
    d, font = ImageDraw.Draw(img), ImageFont.load_default(70)

    for i, (x0, x1) in enumerate(cols):
        d.rectangle([x0, top, x1, mid], outline="black", width=3)
        d.rectangle([x0, mid, x1, bot], outline="black", width=3)
        d.text(((x0+x1)//2, (mid+bot)//2), str(i+1), fill="black", font=font, anchor="mm")

    cv_img = cv2.cvtColor(np.array(img), cv2.COLOR_RGB2BGR)

    ticket_type = random.choices(
        ["1", "2", "3", "blank", "invalid_multi"],
        weights=[25, 25, 25, 10, 15], k=1
    )[0]

    def stamp_in_col(col_idx):
        x0, x1 = cols[col_idx]
        cx = random.randint(x0 + r + 5, x1 - r - 5)
        cy = random.randint(top + r + 5, mid - r - 5)
        draw_stamp(cv_img, (cx, cy), r)

    if ticket_type in ["1", "2", "3"]:
        stamp_in_col(int(ticket_type) - 1)
    elif ticket_type == "invalid_multi":
        for idx in random.sample([0, 1, 2], 2):
            stamp_in_col(idx)


    return Image.fromarray(cv2.cvtColor(cv_img, cv2.COLOR_BGR2RGB)), ticket_type

def generate():
    os.makedirs("ballots", exist_ok=True)
    cfg = load_config()
    csv_path = "ballots/labels.csv"

    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["filename", "expected_label"])
        for i in range(1, 11):
            img, label = make_ballot(cfg)
            fname = f"ballot_{i}.png"
            img.save(f"ballots/{fname}")
            writer.writerow([fname, label])

    os.startfile("ballots")

root = tk.Tk()
root.title("選票生成器")
tk.Button(root, text="一次生成 10 張選票", command=generate, padx=20, pady=10).pack(padx=30, pady=30)
root.mainloop()