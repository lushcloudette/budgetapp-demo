# 雲記帳（Budget App Demo）

一個輕量、單人使用的記帳與訂閱管理 Web App（支援加到手機主畫面作為 PWA 使用），主打簡單好用、不會忘記固定扣款。

提供兩種使用方式：
- **網頁版（GitHub Pages）**：根目錄 `index.html` 直接使用瀏覽器 `localStorage` 存檔，無需後端伺服器即可完整記帳。
- **本機完整版（FastAPI + SQLite）**：透過 `budget_server.py` 搭配本機 SQLite 資料庫運行。

## 主要功能

- **日常收支記帳**：新增、編輯、刪除收入與支出明細，並支援自訂記帳分類（首次啟動會建立「飲食、交通、訂閱、娛樂、購物、醫療、居住、人情、其他」預設分類）。
- **訂閱與固定支出管理**：記錄每月或每年定期扣款項目；標記「已扣款」時會自動記一筆支出，並將下次扣款日期自動推進至下一期。
- **儀表板與月度預留**：即時統計本月收支、各分類花費、7 天內即將扣款項目、每月平均固定支出，以及本月／下月手動預留金額。
- **帳戶餘額計算**：設定起始金額與起始日期後，自動依照後續收支算出目前餘額。
- **匯出 CSV**：一鍵匯出全部記帳明細（採用 UTF-8 BOM 編碼，用 Excel 開啟中文不亂碼）。

## 檔案結構

```text
budgetapp-demo/
├── index.html             # GitHub Pages 靜態網頁版（使用瀏覽器 localStorage 存檔）
├── manifest.json          # PWA 設定檔
├── budget_server.py       # FastAPI 後端 API 與 SQLite 資料表設定
├── static/
│   ├── index.html         # 搭配 FastAPI 後端的前端單頁式介面
│   ├── icon.png           # App 圖示（512x512）
│   └── icon_192.png       # App 圖示（192x192）
├── run_server.sh          # 本機啟動伺服器的參考腳本
├── start_cloudflared.sh   # 搭配 Cloudflare Tunnel 產生外部連線的參考腳本
└── .gitignore             # 排除本機資料庫 budget.db、紀錄檔與環境變數
```

## 本機啟動方式

1. **安裝 Python 套件**（建議使用 Python 3.9 以上版本）：

   ```bash
   pip install fastapi uvicorn
   ```

2. **啟動伺服器**：

   ```bash
   python3 -m uvicorn budget_server:app --host 0.0.0.0 --port 8766
   ```

3. **開啟頁面**：
   在瀏覽器打開 `http://localhost:8766` 即可開始使用。首次啟動時會自動在專案目錄建立 `budget.db` 資料庫檔案。

> 若要使用 `run_server.sh` 或 `start_cloudflared.sh`，請先將腳本內的路徑調整為你電腦實際的專案與環境路徑。
