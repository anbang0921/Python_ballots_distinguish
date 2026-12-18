import os, cv2, random, numpy as np, tkinter as tk
from PIL import Image, ImageDraw, ImageFont

def draw_stamp(img, center, radius=20, color=(35,28,215), thickness=4):
    cx, cy = center
    cv2.circle(img, (cx,cy), radius, color, thickness, cv2.LINE_AA)
    cv2.line(img, (cx,cy-radius), (cx,cy+radius), color, thickness, cv2.LINE_AA)
    dx = dy = int(radius * np.cos(np.radians(45)))
    cv2.line(img, (cx,cy), (cx+dx,cy+dy), color, thickness, cv2.LINE_AA)
    return img

def make_ballot(w=600, h=400, p=20, gap=50, r=20):
    cw, ch = (w-p*2-gap*2)//3, (h-p*2)//2
    img = Image.new("RGB", (w,h), "white")
    d, font = ImageDraw.Draw(img), ImageFont.load_default(70)
    for i in range(3):
        x0 = p+i*(cw+gap)
        d.rectangle([x0,p,x0+cw,p+ch], outline="black", width=3)
        d.rectangle([x0,p+ch,x0+cw,p+ch*2], outline="black", width=3)
        d.text((x0+cw//2,p+ch+ch//2), str(i+1), fill="black", font=font, anchor="mm")
    cv_img = cv2.cvtColor(np.array(img), cv2.COLOR_RGB2BGR)
    draw_stamp(cv_img, (random.randint(r,w-r),random.randint(r,h-r)), r)
    return Image.fromarray(cv2.cvtColor(cv_img, cv2.COLOR_BGR2RGB))

def generate():
    os.makedirs("ballots", exist_ok=True)
    for i in range(1, 11):
        make_ballot().save(f"ballots/ballot_{i}.png")

root = tk.Tk()
root.title("選票生成器")
tk.Button(root, text="一次生成 10 張選票", command=generate, padx=20, pady=10).pack(padx=30, pady=30)
root.mainloop()