"""
抓取加密貨幣價格（資料來源：CoinGecko 免費 API）

執行方式：python fetch_prices.py
需要套件：pip install requests
"""

import unicodedata

import requests

# ============================================================
# 1. 設定區：要改幣種、網址、等待時間，都在這裡改
# ============================================================

# 要追蹤的幣種
# 左邊：印出來給人看的代號；右邊：CoinGecko 用的 id
# 以後要加幣種，在這裡多加一行就好
COINS = {
    "BTC": "bitcoin",
    "ETH": "ethereum",
    "BNB": "binancecoin",
    "SUI": "sui",
}

# CoinGecko 免費 API 的「簡易價格」網址
COINGECKO_URL = "https://api.coingecko.com/api/v3/simple/price"

# 最多等幾秒，超過就放棄，避免程式卡住
TIMEOUT_SECONDS = 10


# ============================================================
# 2. 自訂錯誤：抓資料失敗時用這個，裡面放看得懂的中文訊息
# ============================================================

class PriceFetchError(Exception):
    """抓價格失敗時丟出的錯誤，訊息是給人看的中文。"""


# ============================================================
# 3. 抓資料：向 CoinGecko 要價格，整理成統一格式
# ============================================================

def fetch_prices(coins=COINS):
    """
    向 CoinGecko 抓幣價，回傳統一格式的清單，例如：
    [{"symbol": "BTC", "price_usd": 97000.0, "change_24h": 2.31, "source": "CoinGecko"}, ...]

    之後的功能（存資料庫、AI 摘要、推播）只要讀這個清單就好，
    不需要知道資料是從哪裡來的。
    以後要加別的資料來源，就再寫一個回傳同樣格式的函式。
    """
    # 要送給 API 的參數：哪些幣、用美元計價、要附上 24 小時漲跌幅
    params = {
        "ids": ",".join(coins.values()),
        "vs_currencies": "usd",
        "include_24hr_change": "true",
    }

    # 送出請求，並把各種「連不上」的狀況翻成中文錯誤
    try:
        response = requests.get(COINGECKO_URL, params=params, timeout=TIMEOUT_SECONDS)
    except requests.exceptions.Timeout:
        raise PriceFetchError(f"連線逾時（超過 {TIMEOUT_SECONDS} 秒沒回應），請稍後再試。")
    except requests.exceptions.ConnectionError:
        raise PriceFetchError("無法連線到 CoinGecko，請檢查網路是否正常。")
    except requests.exceptions.RequestException as e:
        raise PriceFetchError(f"發送請求時發生問題：{e}")

    # 檢查狀態碼：200 代表成功，其他都算失敗
    if response.status_code == 429:
        raise PriceFetchError("請求太頻繁了（狀態碼 429）。免費版有次數限制，請等一分鐘再試。")
    if response.status_code != 200:
        raise PriceFetchError(f"CoinGecko 回傳錯誤（狀態碼 {response.status_code}），請稍後再試。")

    # 把回傳的文字轉成 Python 字典
    try:
        data = response.json()
    except ValueError:
        raise PriceFetchError("CoinGecko 回傳的資料格式看不懂，可能是對方暫時有問題。")

    # 整理成統一格式；某個幣沒資料就填 None，不讓整個程式失敗
    results = []
    for symbol, coin_id in coins.items():
        coin_data = data.get(coin_id, {})
        results.append({
            "symbol": symbol,
            "price_usd": coin_data.get("usd"),
            "change_24h": coin_data.get("usd_24h_change"),
            "source": "CoinGecko",
        })
    return results


# ============================================================
# 4. 印出來：把清單排成對齊的表格
# ============================================================

def _display_width(text):
    """算文字在終端機佔幾格（中文字佔 2 格，英數字佔 1 格）。"""
    return sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1 for ch in text)


def _pad_left(text, width):
    """在左邊補空白，讓文字靠右對齊（有考慮中文字比較寬）。"""
    return " " * max(0, width - _display_width(text)) + text


def _pad_right(text, width):
    """在右邊補空白，讓文字靠左對齊（有考慮中文字比較寬）。"""
    return text + " " * max(0, width - _display_width(text))


def _format_price(price):
    """價格格式：1 美元以上顯示 2 位小數，小於 1 美元顯示 6 位，避免變成 $0.00。"""
    if price is None:
        return "無資料"
    if price >= 1:
        return f"${price:,.2f}"
    return f"${price:,.6f}"


def _format_change(change):
    """漲跌幅格式：一律標出 + 或 - 號，例如 +2.31%。"""
    if change is None:
        return "無資料"
    return f"{change:+.2f}%"


def print_prices(prices):
    """把 fetch_prices() 回傳的清單印成表格。"""
    print()
    print(_pad_right("幣種", 8) + _pad_left("價格 (USD)", 16) + _pad_left("24h 漲跌", 12))
    print("-" * 36)
    for item in prices:
        print(
            _pad_right(item["symbol"], 8)
            + _pad_left(_format_price(item["price_usd"]), 16)
            + _pad_left(_format_change(item["change_24h"]), 12)
        )
    print("-" * 36)
    print("資料來源：CoinGecko")
    print()


# ============================================================
# 5. 程式入口：直接執行這個檔案時才會跑
# ============================================================

def main():
    try:
        prices = fetch_prices()
    except PriceFetchError as e:
        # 失敗時印出中文說明，然後正常結束，不會跳出一大串英文錯誤
        print(f"抓取幣價失敗：{e}")
        return
    print_prices(prices)


if __name__ == "__main__":
    main()
