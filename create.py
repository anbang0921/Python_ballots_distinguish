import os, cv2, csv, random, numpy as np, tkinter as tk
from PIL import Image, ImageDraw, ImageFont

from ballot_config import BALLOT, COLUMNS as COLS, HEIGHT as H, STAMP_RADIUS as R, WIDTH as W

TOP, MID, BOT = BALLOT["top_y"], BALLOT["mid_y"], BALLOT["bottom_y"]

def draw_stamp(img, center, radius=R, color=(35,28,215), thickness=4):
    cx, cy = center
    cv2.circle(img, (cx,cy), radius, color, thickness, cv2.LINE_AA)
    cv2.line(img, (cx,cy-radius), (cx,cy+radius), color, thickness, cv2.LINE_AA)
    dx = dy = int(radius * np.cos(np.radians(45)))
    cv2.line(img, (cx,cy), (cx+dx,cy+dy), color, thickness, cv2.LINE_AA)
    return img

def make_ballot():
    img = Image.new("RGB", (W,H), "white")
    d, font = ImageDraw.Draw(img), ImageFont.load_default(70)
    for k, (x0,y0,x1,y1) in COLS.items():
        d.rectangle([x0,TOP,x1,MID], outline="black", width=3)
        d.rectangle([x0,MID,x1,BOT], outline="black", width=3)
        d.text(((x0+x1)//2,(MID+BOT)//2), k, fill="black", font=font, anchor="mm")
    cv_img = cv2.cvtColor(np.array(img), cv2.COLOR_RGB2BGR)
    columns = list(COLS.values())
    gaps = [(a[2], b[0]) for a, b in zip(columns, columns[1:])]
    t = random.choices(["1","2","3","invalid"], weights=[25,25,25,25], k=1)[0]
    def stamp(k):
        x0, _, x1, _ = COLS[k]
        draw_stamp(cv_img, (random.randint(x0+R+5, x1-R-5), random.randint(TOP+R+5, MID-R-5)))

    if t in COLS:
        cnt = 1
        if random.random() < 0.35:
            # 圓心在空隙，印章只壓到指定候選人的格線。
            x0, _, x1, _ = COLS[t]
            offset = random.randint(5, R-3)
            edges = [left+offset for left, _ in gaps if left == x1]
            edges += [right-offset for _, right in gaps if right == x0]
            draw_stamp(cv_img, (random.choice(edges), random.randint(TOP+R+5, MID-R-5)))
        else:
            stamp(t)
    else:
        cnt = random.choice([0, 1, 2])
        if cnt == 1:
            left, right = random.choice(gaps)
            x = random.randint(left+R+5, right-R-5)
            draw_stamp(cv_img, (x, random.randint(TOP+R+5, MID-R-5)))
        elif cnt == 2:
            for k in random.sample(list(COLS), 2):
                stamp(k)
    return Image.fromarray(cv2.cvtColor(cv_img, cv2.COLOR_BGR2RGB)), t, cnt

def generate():
    out = "data/ballots_testpic"
    os.makedirs(out, exist_ok=True)
    with open(f"{out}/統計結果.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["檔名", "章數", "結果"])
        for i in range(1, 11):
            img, t, cnt = make_ballot()
            fn = f"ballot_{i}.png"
            img.save(f"{out}/{fn}")
            w.writerow([fn, cnt, t])
    if hasattr(os, "startfile"):
        os.startfile(os.path.abspath(out))

if __name__ == "__main__":
    root = tk.Tk()
    root.title("選票生成器")
    tk.Button(root, text="一次生成 10 張選票", command=generate, padx=20, pady=10).pack(padx=30, pady=30)
    root.mainloop()
