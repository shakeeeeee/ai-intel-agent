# AI 情報代理人

## 目標
每天早上自動整理加密貨幣情報，用 AI 摘要後推播到我的手機。

## 功能
- [x] 1. 抓取幣價（`fetch_prices.py`，資料來源：CoinGecko；含 24 小時、7 天、30 天漲跌、離歷史高點多遠、BTC 市佔率）
- [x] 2. 存進資料庫（`save_prices.py`，SQLite 檔案 `prices.db`）
- [x] 3. AI 分析趨勢（`summarize.py`，模型：OpenAI `gpt-6.2-sol`；只做數據分析，不給投資建議）
- [x] 4. 推播到 Telegram（`notify.py`；排版在 `report.py`：短期和長期判斷、價格表、長期漲跌表、重點、觀察、頭條連結、資料時間）
- [x] 每天自動執行（`run_daily.py` + GitHub Actions）

## 追蹤幣種
- BTC
- ETH
- BNB
- SUI

## 推播時間
每天早上 8:23（台灣時間），由免費定時服務 cron-job.org 去啟動 GitHub Actions 執行（GitHub 自己的排程在這個專案一直沒有啟動，所以不用）。
- 設定檔：`.github/workflows/daily.yml`
- cron-job.org 觸發後，GitHub 通常一兩分鐘內開始執行，整個流程約 2～3 分鐘
- 雲端每次都是全新的電腦，所以雲端上不會保留每天的價格紀錄

## 怎麼執行

### 需要的套件
```
pip install requests openai python-dotenv
```

### 需要的金鑰（放在 `.env`，不會被 git 記錄）
```
OPENAI_API_KEY=OpenAI 的金鑰
TELEGRAM_BOT_TOKEN=Telegram 機器人金鑰（向 @BotFather 申請）
TELEGRAM_CHAT_ID=聊天室編號（不知道的話，先執行 python notify.py 會幫你查）
FRED_API_KEY=FRED 的免費金鑰（到 fredaccount.stlouisfed.org 註冊後，在 My Account → API Keys 申請；沒有的話只是少【總經】段）
SOSO_API_KEY=SoSoValue 的免費金鑰（到 sosovalue.com/developer/dashboard 開通後建立；沒有的話只是少 ETF 資金流）
```
在 GitHub 上執行時，這 5 個要設定在 repo 的 Settings → Secrets and variables → Actions。

### 在自己電腦上執行
| 指令 | 做什麼 |
|---|---|
| `python fetch_prices.py` | 只抓價格、各期間漲跌、離高點和 BTC 市佔率，印在畫面上 |
| `python save_prices.py` | 抓價格並存進資料庫 |
| `python fetch_fear_greed.py` | 只抓恐慌與貪婪指數，印在畫面上 |
| `python fetch_stablecoins.py` | 只抓美元穩定幣總供給和增減，印在畫面上 |
| `python fetch_derivatives.py` | 只抓 OKX 的資金費率和未平倉量，印在畫面上 |
| `python fetch_macro.py` | 只抓聯準會政策利率和美債殖利率，印在畫面上 |
| `python fetch_etf_flows.py` | 只抓美國 BTC、ETH 現貨 ETF 的資金流入流出，印在畫面上 |
| `python fetch_news.py` | 只抓過去 24 小時的新聞標題和各幣被提到幾則，印在畫面上 |
| `python fetch_history.py` | 只抓一年的每日價格，算 90／180／365 天漲跌和 200 日均價，印在畫面上 |
| `python summarize.py` | 讀資料庫最新一批，請 AI 寫判斷和重點 |
| `python notify.py` | 讀資料庫最新一批，寫判斷並推播（只有價格；完整版用 `run_daily.py`） |
| `python run_daily.py` | 一條龍：抓價格 → 存資料庫 → 抓恐慌指數、穩定幣、資金費率和未平倉量、總經、ETF 資金流、新聞 → AI 判斷 → 排版 → 推播 |

### 在 GitHub 上手動執行
到 repo 的 Actions → 每日幣價摘要推播 → Run workflow。

## 未來功能
- [x] 恐慌與貪婪指數（`fetch_fear_greed.py`，資料來源：alternative.me，含 7 天、30 天、半年比較）
- [x] 價格延伸數據：7 天、30 天漲跌、離歷史高點、BTC 市佔率（CoinGecko，只給 AI 分析，不存資料庫）
- [x] 穩定幣總供給（`fetch_stablecoins.py`，資料來源：DefiLlama，含 1、7、30、180 天比較，不存資料庫）
- [x] 資金費率、未平倉量（`fetch_derivatives.py`，資料來源：OKX，只看 OKX 一家，不存資料庫）
- [ ] 交易所資金流入流出
- [ ] 鏈上資金流入流出
- [x] 總經：聯準會政策利率、2 年和 10 年期美債殖利率、利差（`fetch_macro.py`，資料來源：FRED，需要免費金鑰）
- [x] 美國現貨 ETF 資金流：BTC、ETH（`fetch_etf_flows.py`，資料來源：SoSoValue，需要免費金鑰；SUI、BNB 沒有收錄）
- [ ] 總經訊號：美股
- [x] 新聞情緒（`fetch_news.py`，CoinDesk、Cointelegraph、Decrypt、The Block 的 RSS 標題，免費不用金鑰；AI 只歸納語氣和主題，不判定漲跌原因）
- [x] 長期判斷（`fetch_history.py`，資料來源：CoinGecko 免費版一年每日價格；程式算 90／180／365 天漲跌、現價比 200 日均價、200 日均價的方向；標題列寫「短期○○｜長期○○」）
- [ ] 綜合指數：整合以上訊號
