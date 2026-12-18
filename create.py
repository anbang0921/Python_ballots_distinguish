import os, cv2, csv, json, random, numpy as np, tkinter as tk
from PIL import Image, ImageDraw, ImageFont

DEFAULT_CFG = {
    "width": 600,
    "height": 400,
    "rows": {"top": 20, "mid": 200, "bottom": 380},
    "cols": [[30,210], [210,390], [390,570]],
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
    cols, r = cfg["cols"], cfg.get("stamp_radius", 20)
    img = Image.new("RGB", (w,h), "white")
    d, font = ImageDraw.Draw(img), ImageFont.load_default(70)
    for i, (x0,x1) in enumerate(cols):
        d.rectangle([x0,top,x1,mid], outline="black", width=3)
        d.rectangle([x0,mid,x1,bot], outline="black", width=3)
        d.text(((x0+x1)//2,(mid+bot)//2), str(i+1), fill="black", font=font, anchor="mm")
    cv_img = cv2.cvtColor(np.array(img), cv2.COLOR_RGB2BGR)
    t = random.choices(["1","2","3","invalid"], weights=[25,25,25,25], k=1)[0]
    if t in ["1","2","3"]:
        x0, x1 = cols[int(t)-1]
        draw_stamp(cv_img, (random.randint(x0+r+5,x1-r-5),random.randint(top+r+5,mid-r-5)), r)
        cnt = 1
    else:
        cnt = random.choice([0,2])
        for idx in random.sample([0,1,2], cnt):
            x0, x1 = cols[idx]
            draw_stamp(cv_img, (random.randint(x0+r+5,x1-r-5),random.randint(top+r+5,mid-r-5)), r)
    return Image.fromarray(cv2.cvtColor(cv_img, cv2.COLOR_BGR2RGB)), t, cnt

def generate():
    os.makedirs("ballots", exist_ok=True)
    cfg = load_config()
    with open("ballots/統計結果.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["檔名", "章數", "結果"])
        for i in range(1, 11):
            img, t, cnt = make_ballot(cfg)
            fn = f"ballot_{i}.png"
            img.save(f"ballots/{fn}")
            w.writerow([fn, cnt, t])
    os.startfile("ballots")

root = tk.Tk()
root.title("選票生成器")
tk.Button(root, text="一次生成 10 張選票", command=generate, padx=20, pady=10).pack(padx=30, pady=30)
root.mainloop()