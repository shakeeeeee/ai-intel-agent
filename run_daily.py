"""
每天要跑的「一條龍」：抓價格 → 存資料庫 → 抓其他資料 → AI 寫判斷 → 排版、推播到 Telegram

其他資料：一年價格（長期數字）、恐慌指數、穩定幣、資金費率和未平倉量、總經、ETF 資金流、新聞

執行方式：python run_daily.py
GitHub Actions 每天早上 8:23（台灣時間）會自動執行這個檔案（GitHub 排程可能晚一些）。

價格、存檔、摘要、推播任何一步失敗就停下來、不推播，並回報「失敗」給 GitHub，
GitHub 會在執行紀錄顯示紅色叉叉，並寄 email 通知你。
只有 BTC 市佔率、一年價格、恐慌指數、穩定幣、資金費率和未平倉量、總經、ETF 資金流、新聞例外：
抓不到時照樣推播，摘要少寫那一部分。
"""

import os
import sys

from dotenv import load_dotenv

# 沿用前面寫好的功能，不重寫一次
from fetch_derivatives import DerivativesError, fetch_derivatives, format_derivatives
from fetch_etf_flows import EtfFlowError, fetch_etf_flows, format_etf_flows
from fetch_history import HistoryError, fetch_history, format_history
from fetch_fear_greed import SOURCE_NOTE, FearGreedError, fetch_fear_greed, format_fear_greed
from fetch_macro import MacroError, fetch_macro, format_macro
from fetch_news import NewsError, fetch_news, format_news, safe_print, summary_line
from fetch_prices import (
    DominanceFetchError,
    PriceFetchError,
    fetch_btc_dominance,
    fetch_prices,
    format_market_extras,
    print_prices,
)
from fetch_stablecoins import StablecoinError, fetch_stablecoins, format_stablecoins
from notify import NotifyError, send_message
from report import build_report, plain_text, short_date
from save_prices import PriceSaveError, save_prices
from summarize import PROJECT_DIR, SummaryError, load_latest_prices, summarize

# ============================================================
# 1. 小工具
# ============================================================

def fail(step, reason):
    """印出哪一步失敗、為什麼，然後以「失敗」結束程式。"""
    print(f"【失敗】{step}失敗：{reason}")
    print("這次沒有推播。")
    # 結束碼 1 代表「失敗」，GitHub 看到就會標成紅色叉叉並通知你
    sys.exit(1)


def try_fetch(name, fetch, error_class, skip_note):
    """
    抓一項「抓不到也沒關係」的資料。
    成功就回傳資料；失敗就印出提醒、回傳 None，讓流程繼續往下走。
    """
    try:
        return fetch()
    except error_class as e:
        print(f"【注意】{name}暫時抓不到（{e}），{skip_note}")
        return None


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

    # 第 1 步：抓價格（這一步失敗就整個停下來）
    print("【1/5】抓取幣價和 BTC 市佔率…")
    try:
        prices = fetch_prices()
    except PriceFetchError as e:
        fail("抓取幣價", e)
    print_prices(prices)

    # 同一步順便抓 BTC 市佔率。抓不到不算失敗，摘要少寫市佔率就好
    btc_dominance = try_fetch("BTC 市佔率", fetch_btc_dominance, DominanceFetchError,
                              "這次摘要不寫市佔率。")

    # 第 2 步：存進資料庫
    print("【2/5】存進資料庫…")
    try:
        saved, total = save_prices(prices)
    except PriceSaveError as e:
        fail("儲存", e)
    if saved == 0:
        fail("儲存", "這次每個幣都沒有價格資料，沒有東西可以存。")
    print(f"已存入 {saved} 筆，資料庫目前共有 {total} 筆。")

    # 第 3 步：抓其他資料。每一項抓不到都不算失敗，摘要少寫那一部分就好
    print("【3/5】抓取一年價格、恐慌與貪婪指數、穩定幣總供給、資金費率和未平倉量、總經、ETF 資金流、新聞…")
    history = try_fetch("一年價格", fetch_history, HistoryError, "這次不寫長期判斷。")
    fear_greed = try_fetch("恐慌指數", fetch_fear_greed, FearGreedError, "這次摘要不寫情緒。")
    stablecoins = try_fetch("穩定幣總供給", fetch_stablecoins, StablecoinError, "這次摘要不寫穩定幣。")
    derivatives = try_fetch("資金費率和未平倉量", fetch_derivatives, DerivativesError,
                            "這次摘要不寫這兩項。")
    macro = try_fetch("總經資料", fetch_macro, MacroError, "這次摘要不寫總經。")
    etf_flows = try_fetch("ETF 資金流", fetch_etf_flows, EtfFlowError, "這次摘要不寫 ETF。")
    news = try_fetch("新聞標題", fetch_news, NewsError, "這次摘要不寫新聞。")

    # 把抓到的資料整理成文字，交給 AI（沒抓到的就跳過）；新聞放最後
    sections = [format_market_extras(prices, btc_dominance)]
    if history:
        sections.append(format_history(history))
    if fear_greed:
        sections.append(format_fear_greed(fear_greed))
    if stablecoins:
        sections.append(format_stablecoins(stablecoins))
    if derivatives:
        sections.append(format_derivatives(derivatives))
    if macro:
        sections.append(format_macro(macro))
    if etf_flows:
        sections.append(format_etf_flows(etf_flows))
    if news:
        sections.append(format_news(news))

    # 印出給 AI 的資料（新聞只印一行統計，標題是別人寫的，可能有終端機印不出來的字）
    for text in sections[:-1] if news else sections:
        print(text)
    if news:
        print(summary_line(news))

    # 各項資料的日期，排版時放在訊息底部（例如 ETF、殖利率會晚 1～2 天）
    data_times = {}
    if fear_greed:
        data_times["恐貪"] = short_date(fear_greed["date"])
    if stablecoins:
        data_times["穩定幣"] = short_date(stablecoins["date"])
    if etf_flows:
        etf_dates = [item["date"] for item in etf_flows.values() if item]
        data_times["ETF"] = short_date(max(etf_dates))
    if macro:
        yield_dates = [item["date"] for item in macro["yields"].values() if item]
        if yield_dates:
            data_times["殖利率"] = short_date(max(yield_dates))

    # 第 4 步：AI 寫判斷（讀的就是剛剛存進去的這一批）
    print("【4/5】請 AI 寫判斷…")
    try:
        fetched_at, latest = load_latest_prices()
        result = summarize(
            fetched_at, latest, sections,
            headline_count=len(news["headlines"]) if news else 0,
            with_long_term=bool(history),
        )
    except SummaryError as e:
        fail("產生摘要", e)

    # 第 5 步：排版、推播到 Telegram
    print("【5/5】排版、推播到 Telegram…")
    # alternative.me 規定顯示指數時要標註來源
    source_notes = [SOURCE_NOTE] if fear_greed else []
    message = build_report(fetched_at, prices, result, news, data_times, source_notes, history)
    try:
        send_message(token, chat_id, message, html_format=True)
    except NotifyError as e:
        print("以下是這次的摘要，沒有傳出去：")
        safe_print(plain_text(message))
        fail("推播", e)

    print("【完成】已推播到 Telegram，內容如下：")
    print()
    safe_print(plain_text(message))


if __name__ == "__main__":
    main()
