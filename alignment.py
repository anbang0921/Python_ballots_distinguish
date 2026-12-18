import cv2
import numpy as np

# 1. 設定橫式標準選票尺寸 (寬 600, 高 400) 與三位候選人的裁切範圍 (x1, y1, x2, y2)
STANDARD_WIDTH = 600
STANDARD_HEIGHT = 400

CANDIDATE_BOXES = {
    "1號候選人": (50, 100, 190, 300),
    "2號候選人": (230, 100, 370, 300),
    "3號候選人": (410, 100, 550, 300)
}

def sort_four_corners(pts):
    #將四個頂點依照 [左上, 右上, 右下, 左下] 排好
    # 先照 X 座標由小到大排，分出「左邊兩點」和「右邊兩點」
    sorted_by_x = sorted(pts, key=lambda p: p[0])
    left_pts = sorted_by_x[:2]
    right_pts = sorted_by_x[2:]

    # 左邊兩點中，Y 較小的是「左上」，較大的是「左下」
    top_left, bottom_left = sorted(left_pts, key=lambda p: p[1])
    # 右邊兩點中，Y 較小的是「右上」，較大的是「右下」
    top_right, bottom_right = sorted(right_pts, key=lambda p: p[1])

    return np.array([top_left, top_right, bottom_right, bottom_left], dtype="float32")

def align_ballot(img):
    #找出選票四個角並拉正為 600x400 (寬x高) 橫式標準尺寸
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    blurred = cv2.GaussianBlur(gray, (5, 5), 0)
    edges = cv2.Canny(blurred, 50, 150)

    contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    contours = sorted(contours, key=cv2.contourArea, reverse=True)

    img_area = img.shape[0] * img.shape[1]

    for contour in contours:
        # 忽略面積小於整張圖 20% 的小框框（避免誤抓候選人格子）
        if cv2.contourArea(contour) < img_area * 0.2:
            continue

        perimeter = cv2.arcLength(contour, True)
        corners = cv2.approxPolyDP(contour, 0.02 * perimeter, True)

        if len(corners) == 4:
            src_corners = sort_four_corners(corners.reshape(4, 2))
            dst_corners = np.array([
                [0, 0],
                [STANDARD_WIDTH, 0],
                [STANDARD_WIDTH, STANDARD_HEIGHT],
                [0, STANDARD_HEIGHT]
            ], dtype="float32")

            matrix = cv2.getPerspectiveTransform(src_corners, dst_corners)
            return cv2.warpPerspective(img, matrix, (STANDARD_WIDTH, STANDARD_HEIGHT))

    # 若找不到外框（例如已經是正面滿版圖），直接縮放成標準尺寸
    return cv2.resize(img, (STANDARD_WIDTH, STANDARD_HEIGHT))

def crop_candidates(aligned_img):
    """步驟二：把橫排的三位候選人格子分別裁切出來"""
    crops = {}
    for name, (x1, y1, x2, y2) in CANDIDATE_BOXES.items():
        crops[name] = aligned_img[y1:y2, x1:x2]
    return crops

# --- 獨立測試區 ---
if __name__ == "__main__":
    # 建立橫式畫布 (高 400, 寬 600, 3通道)
    mock_ballot = np.full((STANDARD_HEIGHT, STANDARD_WIDTH, 3), 255, dtype=np.uint8)
    for name, (x1, y1, x2, y2) in CANDIDATE_BOXES.items():
        cv2.rectangle(mock_ballot, (x1, y1), (x2, y2), (0, 0, 0), 2)
    # 模擬蓋在 2號候選人 框正中央 (300, 200)
    cv2.circle(mock_ballot, (300, 200), 30, (0, 0, 220), 4)

    aligned = align_ballot(mock_ballot)
    crops = crop_candidates(aligned)

    cv2.imshow("Aligned Ballot (600x400)", aligned)
    for name, crop_img in crops.items():
        cv2.imshow(name, crop_img)
    cv2.waitKey(0)
    cv2.destroyAllWindows()