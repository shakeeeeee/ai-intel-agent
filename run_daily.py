"""
每天要跑的「一條龍」：抓價格 → 存資料庫 → AI 寫摘要 → 推播到 Telegram

執行方式：python run_daily.py
GitHub Actions 每天早上 9 點（台灣時間）會自動執行這個檔案。

任何一步失敗就停下來、不推播，並回報「失敗」給 GitHub，
GitHub 會在執行紀錄顯示紅色叉叉，並寄 email 通知你。
"""

import os
import sys

from dotenv import load_dotenv

# 沿用前面 4 個功能寫好的東西，不重寫一次
from fetch_prices import PriceFetchError, fetch_prices, print_prices
from notify import NotifyError, build_message, send_message
from save_prices import PriceSaveError, save_prices
from summarize import PROJECT_DIR, SummaryError, load_latest_prices, summarize

# ============================================================
# 1. 小工具：失敗時印出原因並結束
# ============================================================

def fail(step, reason):
    """印出哪一步失敗、為什麼，然後以「失敗」結束程式。"""
    print(f"【失敗】{step}失敗：{reason}")
    print("這次沒有推播。")
    # 結束碼 1 代表「失敗」，GitHub 看到就會標成紅色叉叉並通知你
    sys.exit(1)


# ============================================================
# 2. 主流程
# ============================================================

def main():
    # 讀設定：在你電腦上從 .env 讀；在 GitHub 上從 Secrets 讀（GitHub 會先放好）
    load_dotenv(PROJECT_DIR / ".env")
    token = os.getenv("TELEGRAM_BOT_TOKEN")
    chat_id = os.getenv("TELEGRAM_CHAT_ID")

    # 第 0 步：先檢查 Telegram 設定。沒設好就直接結束，免得白白呼叫 AI 花錢
    if not token or not chat_id:
        fail("檢查設定", "缺少 TELEGRAM_BOT_TOKEN 或 TELEGRAM_CHAT_ID，請檢查 .env 或 GitHub 的 Secrets。")

    # 第 1 步：抓價格
    print("【1/4】抓取幣價…")
    try:
        prices = fetch_prices()
    except PriceFetchError as e:
        fail("抓取幣價", e)
    print_prices(prices)

    # 第 2 步：存進資料庫
    print("【2/4】存進資料庫…")
    try:
        saved, total = save_prices(prices)
    except PriceSaveError as e:
        fail("儲存", e)
    if saved == 0:
        fail("儲存", "這次每個幣都沒有價格資料，沒有東西可以存。")
    print(f"已存入 {saved} 筆，資料庫目前共有 {total} 筆。")

    # 第 3 步：AI 寫摘要（讀的就是剛剛存進去的這一批）
    print("【3/4】請 AI 寫摘要…")
    try:
        fetched_at, latest = load_latest_prices()
        summary = summarize(fetched_at, latest)
    except SummaryError as e:
        fail("產生摘要", e)

    # 第 4 步：推播到 Telegram
    print("【4/4】推播到 Telegram…")
    message = build_message(fetched_at, summary)
    try:
        send_message(token, chat_id, message)
    except NotifyError as e:
        print("以下是這次的摘要，沒有傳出去：")
        print(message)
        fail("推播", e)

    print("【完成】已推播到 Telegram，內容如下：")
    print()
    print(message)


if __name__ == "__main__":
    main()
