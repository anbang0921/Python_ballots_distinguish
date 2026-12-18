import json #引入JSON 讀取預設值的資料
import cv2
import numpy as np

# 從 config.json 讀取選票尺寸、候選人欄位與判定預設值
with open("config.json", "r", encoding="utf-8") as f:
    Config = json.load(f)

BALLOT_WIDTH = Config["ballot"]["width"]
BALLOT_HEIGHT = Config["ballot"]["height"]
TOP_Y = Config["ballot"]["top_y"]
MID_Y = Config["ballot"]["mid_y"]
BOTTOM_Y = Config["ballot"]["bottom_y"]
CANDIDATE_COLUMNS = Config["ballot"]["candidate_columns"]

MIN_CONTOUR_AREA = Config["classifier"]["min_contour_area"]
OVERLAP_MIN_PX = Config["classifier"]["overlap_min_px"]


# 紅色在 HSV 色彩空間的上下界
RED_LOWER_1 = np.array([0, 80, 60])
RED_UPPER_1 = np.array([10, 255, 255])
RED_LOWER_2 = np.array([170, 80, 60])
RED_UPPER_2 = np.array([180, 255, 255])



def draw_stamp(img, center, radius=30, color=(35, 28, 215), thickness=4):
    # 繪製正式選票印章（圓圈 + 垂直線切一半 + 圓心開 45 度拉到邊緣）
    cx = center[0]
    cy = center[1]

    cv2.circle(img, (cx, cy), radius, color, thickness, cv2.LINE_AA)
    cv2.line(img, (cx, cy - radius), (cx, cy + radius), color, thickness, cv2.LINE_AA)

    angle = np.radians(45)
    dx = int(radius * np.cos(angle))
    dy = int(radius * np.sin(angle))
    cv2.line(img, (cx, cy), (cx + dx, cy + dy), color, thickness, cv2.LINE_AA)
    return img



def find_all_stamps(img):
    # 在整張選票上用 HSV 抓出所有紅色印章的外框座標
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    mask1 = cv2.inRange(hsv, RED_LOWER_1, RED_UPPER_1)
    mask2 = cv2.inRange(hsv, RED_LOWER_2, RED_UPPER_2)
    red_mask = cv2.bitwise_or(mask1, mask2)

    # 去雜點 再連成完整一塊 (防止印章割裂變多塊)
    open_kernel = np.ones((3, 3), np.uint8)
    close_kernel = np.ones((9, 9), np.uint8)
    red_mask = cv2.morphologyEx(red_mask, cv2.MORPH_OPEN, open_kernel)
    red_mask = cv2.morphologyEx(red_mask, cv2.MORPH_CLOSE, close_kernel)

    contours, _ = cv2.findContours(red_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    stamp_boxes = []
    for c in contours:
        if cv2.contourArea(c) >= MIN_CONTOUR_AREA:
            stamp_boxes.append(cv2.boundingRect(c))

    return stamp_boxes


def get_touched_candidates(stamp_box):
    # 檢查印章外框壓到了哪幾位候選人的欄位
    sx1, sy1, sw, sh = stamp_box
    sx2 = sx1 + sw
    sy2 = sy1 + sh
    touched = []

    for num, (cx1, cy1, cx2, cy2) in CANDIDATE_COLUMNS.items():
        overlap_x = min(sx2, cx2) - max(sx1, cx1)
        overlap_y = min(sy2, cy2) - max(sy1, cy1)
        if overlap_x >= OVERLAP_MIN_PX and overlap_y >= OVERLAP_MIN_PX:
            touched.append(num)

    return touched


def classify_ballot(img):
    # 設定為寬 600、高 400
    aligned_img = cv2.resize(img, (BALLOT_WIDTH, BALLOT_HEIGHT))
    stamp_boxes = find_all_stamps(aligned_img)

    touched_set = set()   
    has_cross_border = False  

    for box in stamp_boxes:
        touched = get_touched_candidates(box)
        if len(touched) >= 2:
            has_cross_border = True
        for num in touched:
            touched_set.add(num)

    winner = None
    if has_cross_border:
        status = "uncertain"
        box_color = (0, 165, 255)
        tag_text = "UNCERTAIN"
    elif len(touched_set) >= 2:
        status = "invalid"
        box_color = (0, 0, 220)
        tag_text = "INVALID (MULTI)"
    elif len(touched_set) == 1:
        status = "valid"
        winner = list(touched_set)[0]
        box_color = (0, 180, 0)
        tag_text = "VALID (#" + winner + ")"
    else:
        status = "invalid"
        box_color = (0, 0, 220)
        tag_text = "INVALID (BLANK)"

    # 在選票上框出印章，並在左上角標示結果
    marked_img = aligned_img.copy()
    for (x, y, w, h) in stamp_boxes:
        cv2.rectangle(marked_img, (x - 4, y - 4), (x + w + 4, y + h + 4), box_color, 2)
    cv2.putText(marked_img, tag_text, (20, 36), cv2.FONT_HERSHEY_SIMPLEX, 0.9, box_color, 2, cv2.LINE_AA)

    return {
        "status": status,
        "winner": winner,
        "tag_text": tag_text,
        "marked_image": marked_img,
    }


'''
# === 以下 生成 10 張 600x400 模擬選票 與 上一頁／下一頁 之跳轉功能 都為測試 ===
def make_random_ballots(count=10):
    # 一次生成 10 張選票
    ballots = []
    col_items = list(CANDIDATE_COLUMNS.items())

    for i in range(count):
        ballot = np.full((BALLOT_HEIGHT, BALLOT_WIDTH, 3), 255, dtype=np.uint8)

        # 畫出由左至右 3 欄（上方蓋章格 + 下方編號格）
        for num, (x1, y1, x2, y2) in col_items:
            cv2.rectangle(ballot, (x1, TOP_Y), (x2, MID_Y), (0, 0, 0), 2)
            cv2.rectangle(ballot, (x1, MID_Y), (x2, BOTTOM_Y), (0, 0, 0), 2)
            text_x = (x1 + x2) // 2 - 20
            text_y = (MID_Y + BOTTOM_Y) // 2 + 22
            cv2.putText(ballot, num, (text_x, text_y), cv2.FONT_HERSHEY_SIMPLEX, 2.2, (0, 0, 0), 4, cv2.LINE_AA)

        ticket_type = np.random.choice(
            ["valid", "blank", "multiple", "uncertain"],
            p=[0.50, 0.15, 0.15, 0.20]
        )

        if ticket_type == "valid":
            idx = int(np.random.randint(0, len(col_items)))
            x1, y1, x2, y2 = col_items[idx][1]
            # 各種有效票：正常格內、蓋在 123 候選人區、同欄重複蓋章、壓上方外框
            style = np.random.choice(["top", "number", "repeat", "top_edge"])
            if style == "top":
                cx = int(np.random.randint(x1 + 40, x2 - 40))
                cy = int(np.random.randint(TOP_Y + 40, MID_Y - 40))
                draw_stamp(ballot, (cx, cy))
            elif style == "number":
                cx = int(np.random.randint(x1 + 40, x2 - 40))
                cy = int(np.random.randint(MID_Y + 35, BOTTOM_Y - 35))
                draw_stamp(ballot, (cx, cy))
            elif style == "repeat":
                for r in range(2):
                    cx = int(np.random.randint(x1 + 40, x2 - 40))
                    cy = int(np.random.randint(TOP_Y + 40, BOTTOM_Y - 40))
                    draw_stamp(ballot, (cx, cy))
            else:
                cx = int(np.random.randint(x1 + 40, x2 - 40))
                draw_stamp(ballot, (cx, TOP_Y - 10))

        elif ticket_type == "multiple":
            picked = np.random.choice(len(col_items), size=2, replace=False)
            for idx in picked:
                x1, y1, x2, y2 = col_items[int(idx)][1]
                cx = int(np.random.randint(x1 + 40, x2 - 40))
                cy = int(np.random.randint(TOP_Y + 40, BOTTOM_Y - 40))
                draw_stamp(ballot, (cx, cy))

        elif ticket_type == "uncertain":
            # 故意設定成蓋在兩個候選人中間的分隔線上
            divider_x = int(np.random.choice([210, 390]))
            cy = int(np.random.randint(TOP_Y + 40, BOTTOM_Y - 40))
            draw_stamp(ballot, (divider_x, cy))

        ballots.append(ballot)

    return ballots

#主程式
if __name__ == "__main__":
    ballots = make_random_ballots(10)
    results = []
    for i in range(len(ballots)):
        results.append(classify_ballot(ballots[i]))

    state = {"index": 0}
    win_name = "Ballot Classifier"

    def show_current():
        img = results[state["index"]]["marked_image"]
        canvas = np.full((BALLOT_HEIGHT + 60, BALLOT_WIDTH, 3), 240, dtype=np.uint8)
        canvas[0:BALLOT_HEIGHT, 0:BALLOT_WIDTH] = img

        #做出一個 < Prev 的按鈕
        cv2.rectangle(canvas, (40, 410), (190, 450), (80, 80, 80), -1)
        cv2.putText(canvas, "< Prev", (75, 437), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2, cv2.LINE_AA)

        page_text = str(state["index"] + 1) + " / " + str(len(results))
        cv2.putText(canvas, page_text, (270, 437), cv2.FONT_HERSHEY_SIMPLEX, 0.75, (40, 40, 40), 2, cv2.LINE_AA)
        
        #做出一個 Next > 的按鈕
        cv2.rectangle(canvas, (410, 410), (560, 450), (80, 80, 80), -1)
        cv2.putText(canvas, "Next >", (448, 437), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2, cv2.LINE_AA)

        cv2.imshow(win_name, canvas)

    #滑鼠點擊監聽函式 能觀察使用者在視窗上點了哪裡
    def on_mouse(event, x, y, flags, param):
        if event == cv2.EVENT_LBUTTONDOWN:
            if 40 <= x <= 190 and 410 <= y <= 450 and state["index"] > 0:
                state["index"] = state["index"] - 1
                show_current()
            elif 410 <= x <= 560 and 410 <= y <= 450 and state["index"] < len(results) - 1:
                state["index"] = state["index"] + 1
                show_current()

    cv2.namedWindow(win_name)
    cv2.setMouseCallback(win_name, on_mouse)
    show_current()

    while cv2.getWindowProperty(win_name, cv2.WND_PROP_VISIBLE) >= 1:
        cv2.waitKey(50)

    cv2.destroyAllWindows()
'''
