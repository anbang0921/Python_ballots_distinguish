# 選票辨識系統（Project_vote_system）

## 目前使用到的模組（`classifier.py`）

- `opencv-python`（`cv2`）：影像縮放、HSV 紅印章偵測、開／閉運算、輪廓框選與預覽視窗
- `numpy`（`np`）：影像陣列處理、角度計算與隨機選票生成
- `json`（Python 內建）：讀取共用設定檔 `config.json`

安裝方式：

```powershell
pip install opencv-python numpy
```

---

## 各組員需要注意與配合修改的地方

> **臨時新增規格提醒**：按下「生成模擬選票」後改為**一次生成 10 張**，並新增 **`< Prev`（上一張）** 與 **`Next >`（下一張）** 按鍵供回溯切換；選票版型統一改為**橫向 `600 x 400`、由左至右 1、2、3 號**（上方空白蓋章格、下方數字編號），共用規格已寫入 `config.json`。

1. **第 1 部分（模擬選票生成）**：
   - 請讀取 `config.json` 的 `ballot` 區塊，產出橫向 `600 x 400`、由左至右 1、2、3 號的選票。
   - 請提供**一次生成 10 張**的函式（回傳包含 10 張圖片的 `list`）。
   - 可直接 `from classifier import draw_stamp` 共用正式紅印章畫法（圓圈＋中線切半＋圓心 45° 拉至邊緣）。

2. **第 2 部分（影像對齊 `alignment.py`）**：
   - 原本為直向 `400 x 600`（由上至下 3 格），請改為讀取 `config.json` 的橫向 `600 x 400` 與左至右 1、2、3 號欄位座標。

3. **第 4 部分（互動介面 `app.py`）**：
   - 請配合新增：按下「生成模擬選票」一次生成 10 張，並放上 **`< Prev`（上一張）** 與 **`Next >`（下一張）** 按鍵供切換回溯。
   - 介面只需保留「上傳本機圖檔、一鍵生成 10 張模擬票、上一張／下一張、顯示框好圖與結果、（可選）人工複檢」，其餘多餘功能可精簡至 200 行內並直接 `import` 模組串接。

4. **第 5 部分（統計與畫圖 `analytics.py`）**：
   - 可直接接收 10 張選票的辨識結果清單來畫出「選票統計結果圖」與「系統判斷準確率圖」。

---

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
