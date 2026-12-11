import cv2
import numpy as np

STANDARD_WIDTH = 400
STANDARD_HEIGHT = 600

CANDIDATE_BOXES = {
    "1號候選人": (100, 100, 300, 200),
    "2號候選人": (100, 250, 300, 350),
    "3號候選人": (100, 400, 300, 500)
}

def order_points(pts):
    rect = np.zeros((4, 2), dtype="float32")
    s = pts.sum(axis=1)
    rect[0] = pts[np.argmin(s)]
    rect[2] = pts[np.argmax(s)]
    diff = np.diff(pts, axis=1)
    rect[1] = pts[np.argmin(diff)]
    rect[3] = pts[np.argmax(diff)]
    return rect

def align_ballot(img):
    #將歪斜選票拉正為 400x600 標準尺寸
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    blurred = cv2.GaussianBlur(gray, (5, 5), 0)
    edged = cv2.Canny(blurred, 50, 150)
    
    contours, _ = cv2.findContours(edged, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    contours = sorted(contours, key=cv2.contourArea, reverse=True)
    
    img_area = img.shape[0] * img.shape[1]
    for c in contours:
        if cv2.contourArea(c) < img_area * 0.2:
            continue
        peri = cv2.arcLength(c, True)
        approx = cv2.approxPolyDP(c, 0.02 * peri, True)
        if len(approx) == 4:
            src_pts = order_points(approx.reshape(4, 2))
            dst_pts = np.array([
                [0, 0],
                [STANDARD_WIDTH - 1, 0],
                [STANDARD_WIDTH - 1, STANDARD_HEIGHT - 1],
                [0, STANDARD_HEIGHT - 1]
            ], dtype="float32")
            M = cv2.getPerspectiveTransform(src_pts, dst_pts)
            return cv2.warpPerspective(img, M, (STANDARD_WIDTH, STANDARD_HEIGHT))
            
    return cv2.resize(img, (STANDARD_WIDTH, STANDARD_HEIGHT))

def crop_candidates(aligned_img):
    #步驟二：從拉正後的 400x600 選票中，裁切出三位候選人的獨立小圖
    cropped_dict = {}
    for name, (x1, y1, x2, y2) in CANDIDATE_BOXES.items():
        # NumPy 陣列切片語法：img[y起始:y結束, x起始:x結束]
        cropped_dict[name] = aligned_img[y1:y2, x1:x2]
    return cropped_dict

if __name__ == "__main__":
    #自己先畫一張 400x600 的假選票（含三個候選人框與2號蓋章）
    mock_ballot = np.full((600, 400, 3), 255, dtype=np.uint8)
    for name, (x1, y1, x2, y2) in CANDIDATE_BOXES.items():
        cv2.rectangle(mock_ballot, (x1, y1), (x2, y2), (0, 0, 0), 2)
    cv2.circle(mock_ballot, (200, 300), 30, (0, 0, 220), 4) # 蓋在2號框

    #執行對齊與裁切
    aligned = align_ballot(mock_ballot)
    crops = crop_candidates(aligned)

    #顯示裁切出來的三個部分
    cv2.imshow("Full Aligned Ballot", aligned)
    for name, crop_img in crops.items():
        cv2.imshow(f"Crop - {name}", crop_img)
    cv2.waitKey(0)
    cv2.destroyAllWindows()