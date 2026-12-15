# 選票辨識系統（Project_vote_system）

## 桌面版

使用 Python 3.10 以上版本，並確認 Python 已包含 Tkinter。在專案資料夾執行以下指令。

```sh
python -m pip install -r requirements.txt
python app.py
```

Mac 也可以雙擊「開啟選票辨識.command」。程式會優先使用專案的 `.venv`。

「上傳本機圖檔」可以一次選多張 PNG、JPG 或 WebP。用 Prev、Next 或鍵盤左右鍵切換選票。按「顯示結果圖」查看判定，再按「顯示原圖」比對。從「人工複檢」選取結果後，畫面會同時顯示系統和人工判定。關閉視窗後不保留紀錄。

單張圖片上限為 10 MB、2,000 萬像素。本機圖片解碼後合計上限為 256 MiB，超過時請分批開啟。

## 生成與辨識模組

以下檔案放在同一個資料夾。更換模組後，請重新開啟程式。

| 檔案 | 介面呼叫方式 | 目前狀態 |
| --- | --- | --- |
| `classifier.py`、`config.json` | `classify_ballot(image)` | 已接上辨識，回傳欄位見下方說明 |
| `generator.py` | `generate_ballots(10)` | 預留入口，檔案就位後按鈕自動啟用 |

兩個模組共用 OpenCV 的 BGR 圖片。生成函式回傳一個清單，內含 10 張 `numpy.ndarray`。每張寬 600、高 400，`shape` 為 `(400, 600, 3)`，`dtype` 為 `uint8`。生成和上傳的票都能逐張辨識。

若組員原本的函式名稱不同，可在各自模組加上同名函式，轉接現有程式。人工複檢選單直接讀取 `config.json` 的 `candidates`，依編號列出候選人。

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
   - 使用 Tkinter 提供上傳、生成、上一張、下一張、結果圖切換與人工複檢。生成按鈕會在接上模組後啟用。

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


## 第 5 部分：統計與畫圖（analytics.py）

接收 classifier 的辨識結果清單，產生選票統計圖與系統準確率圖，
圖片存放在 `output/`。需安裝 `matplotlib`（已列入 requirements.txt）。

```python
from analytics import create_report

# results 是 classify_ballot() 回傳 dict 的清單
# ground_truth 是正確答案清單，例如 ["1", "2", "invalid", ...]
report = create_report(results, ground_truth)
print(report["summary"])    # 各候選人得票、無效票、不確定票
print(report["accuracy"])   # 正確數與準確率
```

桌面介面可直接用 `analyze_ballots(ballots)`，會自動以人工複檢結果計算準確率。

測試：`python3 -m unittest test_analytics -v`
