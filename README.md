# 選票辨識系統 v3

v3 修正了欄內、欄外各蓋一章時的判定。例如，一章蓋在 2 號欄內，另一章落在 2、3 號之間，完全沒碰到格線，系統會判為無效票（`INVALID (MULTI)`）。

票面沿用 v2 的 600 × 400 橫式版型。相鄰兩欄的格線相距 72 像素，圈選章約寬 45 像素。產票、校正和辨識共用 `config.json` 的座標。v2 選票可直接使用，v1 選票需重新生成。

## 啟動桌面版

使用 Python 3.10 以上版本，並確認已安裝 Tkinter。在專案資料夾執行以下指令。

```sh
python -m pip install -r requirements.txt
python app.py
```

macOS 也可以雙擊「開啟選票辨識.command」。程式會優先使用專案內的 `.venv`。

## 操作方式

1. 按「一鍵生成模擬票」，每次新增 10 張 600 × 400 的選票。也可以按「上傳本機圖檔」，一次選取多張 PNG、JPG 或 WebP。
2. 用 Prev、Next 或鍵盤左右鍵翻頁。按「顯示結果圖」查看印章位置與判定，再按「顯示原圖」比對。
3. 如果照片有歪斜，可以切換「校正照片」。長寬比為 3 比 2 的圖片預設不校正，其他比例預設開啟。模擬票直接辨識。
4. 按「人工複檢」記下這張票的判定。系統會保留原本的辨識結果，方便比對。
5. 按「統計全部」辨識所有已載入的選票並顯示圖表。模擬票準確率只比對產票時的答案，人工複檢相符率只計入已複檢的票。

圖表會依時間分別存到 `output/`。關閉程式後，模擬票和逐張複檢紀錄不會保留。

單張圖片上限為 10 MB、2,000 萬像素。圖片解碼後合計上限為 256 MiB，超過時請分批開啟。

## 模組分工

| 檔案 | 功能 |
| --- | --- |
| `ballot_config.py`、`config.json` | 共用票面尺寸、候選欄格線座標與印章半徑 |
| `create.py` | `make_ballot()` 產生一張選票和對應答案 |
| `alignment.py` | `align_ballot()` 校正照片 |
| `classifier.py` | `classify_ballot()` 辨識印章，回傳判定和標記圖 |
| `app.py`、`report_view.py` | 顯示選票、記錄複檢結果、切換統計圖表 |
| `analytics.py` | 統計票數，比對答案並產生圖表 |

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
| `nearest` | `str \| None` | 單一印章最近的候選欄。等距、無章或多章時為 `None`。計票使用 `winner`。 |
| `tag_text` | `str` | 圖上的判定文字，無效票區分空白、欄外與複選。 |
| `marked_image` | `numpy.ndarray` | 已框出紅印章（有效綠框／無效紅框／不確定橘框）並在左上角標示結果的 BGR 圖片 |

### 3. 印章位置怎麼判讀

系統逐一計算紅色印跡到三個候選欄的最短距離。印跡在欄內或碰到格線時，距離為零。例如，印章的圓心在 1、2 號之間，紅色印跡只壓到 1 號格線，這票就計給 1 號。

| 印章位置 | 系統判定 |
| --- | --- |
| 所有印章都落在同一欄內或只壓到該欄格線 | 有效票，計給該候選人 |
| 所有印章都在欄外，沒碰到任何格線 | 無效票，靠近某欄也不計票 |
| 空白，或分別蓋在不同候選欄 | 無效票 |
| 一章落在欄內或壓到單一欄的格線，另一章完全在欄外 | 無效票 |
| 同一片印跡同時碰到兩欄，無法分辨圈選對象 | 不確定票，交由人工複檢 |

壓線與欄間空隙的判讀參考[中選會《公職人員選舉選舉票有效與無效之認定圖例》](https://info.cec.gov.tw/vote2026/static/file/fb2c5ff658f6446b84b6b9479dd69da3.pdf)的有效票第 12 至 16 例、無效票第 6 例。欄內外各一章的判定和「不確定票」分類是本專案的模擬規則。程式只處理印章位置，不涵蓋所有法定認定情形。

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

執行票面與統計測試請用 `python -m unittest test_ballot_layout test_analytics -v`。
