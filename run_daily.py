"""
每天要跑的「一條龍」：抓價格 → 存資料庫 → 抓恐慌指數、穩定幣、資金費率和未平倉量、總經、ETF 資金流、新聞 → AI 寫摘要 → 推播到 Telegram

執行方式：python run_daily.py
GitHub Actions 每天早上 9 點（台灣時間）會自動執行這個檔案。

價格、存檔、摘要、推播任何一步失敗就停下來、不推播，並回報「失敗」給 GitHub，
GitHub 會在執行紀錄顯示紅色叉叉，並寄 email 通知你。
只有 BTC 市佔率、恐慌指數、穩定幣、資金費率和未平倉量、總經、ETF 資金流、新聞例外：抓不到時照樣推播，摘要少寫那一部分。
"""

import os
import sys

from dotenv import load_dotenv

# 沿用前面寫好的功能，不重寫一次
from fetch_derivatives import DerivativesError, fetch_derivatives, format_derivatives
from fetch_macro import MacroError, fetch_macro, format_macro
from fetch_etf_flows import EtfFlowError, fetch_etf_flows, format_etf_flows
from fetch_news import NewsError, fetch_news, format_news, summary_line
from fetch_fear_greed import SOURCE_NOTE, FearGreedError, fetch_fear_greed, format_fear_greed
from fetch_stablecoins import StablecoinError, fetch_stablecoins, format_stablecoins
from fetch_prices import (
    DominanceFetchError,
    PriceFetchError,
    fetch_btc_dominance,
    fetch_prices,
    format_market_extras,
    print_prices,
)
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
    print("【1/5】抓取幣價和 BTC 市佔率…")
    try:
        prices = fetch_prices()
    except PriceFetchError as e:
        fail("抓取幣價", e)
    print_prices(prices)

    # 同一步順便抓 BTC 市佔率。抓不到不算失敗，摘要少寫市佔率就好
    btc_dominance = None
    try:
        btc_dominance = fetch_btc_dominance()
    except DominanceFetchError as e:
        print(f"【注意】BTC 市佔率暫時抓不到（{e}），這次摘要不寫市佔率。")

    # 把 7 天／30 天漲跌、離高點、市佔率整理成文字，等一下交給 AI
    market_extras_text = format_market_extras(prices, btc_dominance)
    print(market_extras_text)

    # 第 2 步：存進資料庫
    print("【2/5】存進資料庫…")
    try:
        saved, total = save_prices(prices)
    except PriceSaveError as e:
        fail("儲存", e)
    if saved == 0:
        fail("儲存", "這次每個幣都沒有價格資料，沒有東西可以存。")
    print(f"已存入 {saved} 筆，資料庫目前共有 {total} 筆。")

    # 第 3 步：抓恐慌與貪婪指數和穩定幣總供給。抓不到不算失敗，摘要少寫那一段就好
    print("【3/5】抓取恐慌與貪婪指數、穩定幣總供給、資金費率和未平倉量、總經、ETF 資金流、新聞…")
    fear_greed_text = None
    try:
        fear_greed_text = format_fear_greed(fetch_fear_greed())
        print(fear_greed_text)
    except FearGreedError as e:
        print(f"【注意】恐慌指數暫時抓不到（{e}），這次摘要不寫情緒。")

    stablecoin_text = None
    try:
        stablecoin_text = format_stablecoins(fetch_stablecoins())
        print(stablecoin_text)
    except StablecoinError as e:
        print(f"【注意】穩定幣總供給暫時抓不到（{e}），這次摘要不寫穩定幣。")

    # 某個幣抓不到只會少那個幣；全部都抓不到才會跳到 except
    derivatives_text = None
    try:
        derivatives_text = format_derivatives(fetch_derivatives())
        print(derivatives_text)
    except DerivativesError as e:
        print(f"【注意】資金費率和未平倉量暫時抓不到（{e}），這次摘要不寫這兩項。")

    # 總經：沒金鑰或抓不到都不算失敗，摘要少寫【總經】就好
    macro_text = None
    try:
        macro_text = format_macro(fetch_macro())
        print(macro_text)
    except MacroError as e:
        print(f"【注意】總經資料暫時抓不到（{e}），這次摘要不寫總經。")

    # ETF 資金流：沒金鑰或抓不到都不算失敗，摘要少寫 ETF 就好
    etf_text = None
    try:
        etf_text = format_etf_flows(fetch_etf_flows())
        print(etf_text)
    except EtfFlowError as e:
        print(f"【注意】ETF 資金流暫時抓不到（{e}），這次摘要不寫 ETF。")

    # 新聞標題：某一家抓不到就用其他家；全部抓不到照樣推播，摘要少寫【新聞】
    # 只印一行統計，不印整串標題（標題是別人寫的，可能有終端機印不出來的字）
    news_text = None
    try:
        news = fetch_news()
        news_text = format_news(news)
        print(summary_line(news))
    except NewsError as e:
        print(f"【注意】新聞標題暫時抓不到（{e}），這次摘要不寫新聞。")

    # 第 4 步：AI 寫摘要（讀的就是剛剛存進去的這一批）
    print("【4/5】請 AI 寫摘要…")
    try:
        fetched_at, latest = load_latest_prices()
        summary = summarize(
            fetched_at, latest, fear_greed_text, market_extras_text, stablecoin_text,
            derivatives_text, macro_text, etf_text, news_text,
        )
    except SummaryError as e:
        fail("產生摘要", e)

    # 第 5 步：推播到 Telegram
    print("【5/5】推播到 Telegram…")
    message = build_message(fetched_at, summary)
    if fear_greed_text:
        # alternative.me 規定顯示指數時要標註來源
        message += f"\n{SOURCE_NOTE}"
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
