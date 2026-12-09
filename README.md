# 選票辨識系統：介面

Python 期末專案第 4 部分，負責圖片輸入、預覽、結果顯示、人工複檢與紀錄匯出。使用 Flask、HTML、CSS 和 JavaScript。

選票生成與辨識由其他組員提供，分別透過 adapter 接入。未接上時，對應按鈕會停用；圖片上傳、預覽與人工複檢仍可使用。

判定依據採中選會《公職人員選舉選舉票有效與無效之認定圖例》及《公職人員選舉罷免法》第 64 條。介面顯示模組回傳的結果與依據，詳見 [判定依據](docs/判定依據.md)。

## 啟動

安裝後，macOS 可雙擊 **`開啟選票介面.command`**。保留終端機視窗，結束時按 Ctrl+C。

首次安裝（Python 3.10 以上）：

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python launch.py
```

Windows PowerShell：

```powershell
py -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python launch.py
```

也可用 `.venv/bin/python app.py` 啟動後開啟 <http://127.0.0.1:18770>；Windows 使用 `.venv\Scripts\python app.py`。連接埠被占用時，先關閉先前的服務，或透過 `BALLOT_PORT` 指定其他連接埠。

執行所需模組：`Flask`、`Pillow`，版本範圍見 `requirements.txt`。測試使用 Python 內建 `unittest`。第一次安裝需要網路；安裝完成後，網頁與簡報皆不需要外部網路資源。

## 操作

1. 上傳一張圖片，或在生成模組接上後按「一鍵生成模擬票」。
2. 確認預覽，可縮放檢視或下載圖片。
3. 辨識模組接上後，按「開始辨識」查看分類、候選人、理由、信心度及判定依據。
4. 在人工複檢視窗對照圖片，填寫結果、圖例依據及備註；尚未儲存就離開時會提醒。
5. 從操作紀錄搜尋、篩選或移除單張選票；需要留存圖片與資料時匯出完整 ZIP，也可單獨匯出 CSV／JSON。

「待人工複檢」是系統無法判定時的狀態，不是法定票種。尚未辨識、模組錯誤與待複檢各自顯示。篩選依系統判定，匯出包含本次所有紀錄。

連線中斷或操作逾時時，介面保留畫面與複檢草稿，暫停新增及儲存。按「重新整理狀態」同步；若服務仍在處理原操作，待完成後再同步。

支援靜態 PNG、JPEG、WEBP；每張最多 10 MiB、2,000 萬像素。原始圖檔不會被修改；透明背景補白，並依 EXIF 校正顯示方向。一次服務最多保留 100 張、128 MiB 圖片資料。

紀錄與圖片保存在本機程序記憶體，重新整理網頁仍可看見，關閉或重啟服務後清空。完整 ZIP 含 PNG 圖片、JSON 與 CSV；單獨匯出的 JSON／CSV 不含圖片。ZIP 可離線留存，目前沒有匯入還原功能。這是共用同一程序紀錄的單人本機工具。

## HTML 簡報

直接用瀏覽器開啟 [介面介紹.html](presentation/介面介紹.html)，也可從工作台右上角「專案簡報」進入。共 5 頁，簡介小組主題，重點說明介面使用的 Flask、Pillow、json／csv，以及操作流程與模組串接。

支援方向鍵、Home／End、滑鼠滾輪與觸控翻頁。講稿見 [上台講稿.md](presentation/上台講稿.md)。

## 串接與驗證

- [模組串接說明](docs/模組串接說明.md)：Python adapter、API 欄位與統計資料使用方式。
- [操作與驗證紀錄](docs/操作與驗證紀錄.md)：測試範圍與使用限制。
- `ballot_ui/backend.py`：供組員實作的資料型別與協定。

```sh
.venv/bin/python -m unittest discover -s tests -v
```

`config.json` 提供候選人名稱；原有資料夾設定保留供組員模組使用。

實作參考：[Flask 檔案上傳](https://flask.palletsprojects.com/en/stable/patterns/fileuploads/)、[Flask Quickstart](https://flask.palletsprojects.com/en/stable/quickstart/)。
