"""
抓取加密貨幣價格（資料來源：CoinGecko 免費 API，不用金鑰）

執行方式：python fetch_prices.py
需要套件：pip install requests

會抓兩樣東西：
1. 每個幣的價格、24 小時／7 天／30 天漲跌、離歷史高點多遠
2. BTC 市佔率（BTC 佔整個加密貨幣市場總市值的幾 %）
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

# CoinGecko「幣種市場」網址：一次拿到價格、各期間漲跌、歷史高點
MARKETS_URL = "https://api.coingecko.com/api/v3/coins/markets"

# CoinGecko「全市場」網址：拿 BTC 市佔率
GLOBAL_URL = "https://api.coingecko.com/api/v3/global"

# 最多等幾秒，超過就放棄，避免程式卡住
TIMEOUT_SECONDS = 10


# ============================================================
# 2. 自訂錯誤：抓資料失敗時用這個，裡面放看得懂的中文訊息
# ============================================================

class PriceFetchError(Exception):
    """抓價格失敗時丟出的錯誤，訊息是給人看的中文。"""


class DominanceFetchError(Exception):
    """抓 BTC 市佔率失敗時丟出的錯誤。抓不到不影響推播，所以跟價格的錯誤分開。"""


# ============================================================
# 3. 共用小工具：向 CoinGecko 要資料，失敗就翻成中文錯誤
# ============================================================

def _get_json(url, params, error_class):
    """
    向 CoinGecko 送出請求，成功就回傳資料（Python 的清單或字典）。
    失敗時丟出 error_class 這種錯誤，訊息是中文。
    """
    # 送出請求，並把各種「連不上」的狀況翻成中文錯誤
    try:
        response = requests.get(url, params=params, timeout=TIMEOUT_SECONDS)
    except requests.exceptions.Timeout:
        raise error_class(f"連線逾時（超過 {TIMEOUT_SECONDS} 秒沒回應），請稍後再試。")
    except requests.exceptions.ConnectionError:
        raise error_class("無法連線到 CoinGecko，請檢查網路是否正常。")
    except requests.exceptions.RequestException as e:
        raise error_class(f"發送請求時發生問題：{e}")

    # 檢查狀態碼：200 代表成功，其他都算失敗
    if response.status_code == 429:
        raise error_class("請求太頻繁了（狀態碼 429）。免費版有次數限制，請等一分鐘再試。")
    if response.status_code != 200:
        raise error_class(f"CoinGecko 回傳錯誤（狀態碼 {response.status_code}），請稍後再試。")

    # 把回傳的文字轉成 Python 的資料
    try:
        return response.json()
    except ValueError:
        raise error_class("CoinGecko 回傳的資料格式看不懂，可能是對方暫時有問題。")


# ============================================================
# 4. 抓價格：每個幣的價格、漲跌、離歷史高點多遠
# ============================================================

def fetch_prices(coins=COINS):
    """
    向 CoinGecko 抓幣價，回傳統一格式的清單，例如：
    [{"symbol": "BTC", "price_usd": 97000.0, "change_24h": 2.31,
      "change_7d": -4.2, "change_30d": 8.1,
      "ath_usd": 126000.0, "from_ath": -23.0, "ath_date": "2025-10-06",
      "source": "CoinGecko"}, ...]

    存資料庫只會用到 symbol、price_usd、change_24h、source，
    其他欄位是給 AI 分析用的，不存進資料庫。
    """
    # 要送給 API 的參數：用美元計價、哪些幣、要附上 24 小時／7 天／30 天漲跌
    params = {
        "vs_currency": "usd",
        "ids": ",".join(coins.values()),
        "price_change_percentage": "24h,7d,30d",
    }
    data = _get_json(MARKETS_URL, params, PriceFetchError)

    # 正常會拿到一個清單；不是清單就代表格式不對
    if not isinstance(data, list):
        raise PriceFetchError("CoinGecko 回傳的資料格式跟預期不同，可能是對方暫時有問題。")

    # 把清單改成「用 id 查」的方式，方便下面一個一個找
    by_id = {item.get("id"): item for item in data if isinstance(item, dict)}

    # 整理成統一格式；某個幣或某個欄位沒資料就填 None，不讓整個程式失敗
    results = []
    for symbol, coin_id in coins.items():
        coin = by_id.get(coin_id, {})
        ath_date = coin.get("ath_date")
        results.append({
            "symbol": symbol,
            "price_usd": coin.get("current_price"),
            "change_24h": coin.get("price_change_percentage_24h_in_currency"),
            "change_7d": coin.get("price_change_percentage_7d_in_currency"),
            "change_30d": coin.get("price_change_percentage_30d_in_currency"),
            "ath_usd": coin.get("ath"),
            "from_ath": coin.get("ath_change_percentage"),
            # 原本長這樣 2025-10-06T12:34:56.789Z，只留日期
            "ath_date": ath_date[:10] if isinstance(ath_date, str) else None,
            "source": "CoinGecko",
        })
    return results


# ============================================================
# 5. 抓 BTC 市佔率
# ============================================================

def fetch_btc_dominance():
    """
    回傳 BTC 市佔率（%），例如 57.3。
    免費版只給「現在」的數字，沒有歷史，所以沒辦法跟昨天比。
    """
    data = _get_json(GLOBAL_URL, None, DominanceFetchError)
    try:
        return float(data["data"]["market_cap_percentage"]["btc"])
    except (KeyError, TypeError, ValueError):
        raise DominanceFetchError("CoinGecko 回傳的市佔率資料格式跟預期不同。")


# ============================================================
# 6. 整理成文字：給 AI 看的延伸數據
# ============================================================

def _format_change(change):
    """漲跌幅格式：一律標出 + 或 - 號，例如 +2.31%。"""
    if change is None:
        return "無資料"
    return f"{change:+.2f}%"


def format_market_extras(prices, btc_dominance=None):
    """
    把 7 天／30 天漲跌、離歷史高點、BTC 市佔率寫成幾行字，交給 AI。
    btc_dominance 是 None（沒抓到）時，就不寫市佔率那一行。
    """
    lines = ["各幣較長期間的表現（資料來源：CoinGecko）："]
    for item in prices:
        if item["from_ath"] is None:
            ath_text = "離歷史高點：無資料"
        else:
            high = f"歷史高點 {_format_price(item['ath_usd'])}（{item['ath_date'] or '日期不明'}）"
            if item["from_ath"] < 0:
                # 例如 -59.37 → 「比歷史高點低 59.37%」
                ath_text = f"比{high}低 {abs(item['from_ath']):.2f}%"
            else:
                ath_text = f"正在{high}附近或更高"
        lines.append(
            f"{item['symbol']}：7 天 {_format_change(item['change_7d'])}，"
            f"30 天 {_format_change(item['change_30d'])}，{ath_text}"
        )
    if btc_dominance is not None:
        lines.append(f"BTC 市佔率：{btc_dominance:.2f}%（只有今天的數字，沒有歷史可比較）")
    return "\n".join(lines)


# ============================================================
# 7. 印出來：把清單排成對齊的表格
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


def print_prices(prices):
    """把 fetch_prices() 回傳的清單印成表格。"""
    line_width = 8 + 14 + 11 * 4
    print()
    print(
        _pad_right("幣種", 8)
        + _pad_left("價格 (USD)", 14)
        + _pad_left("24h", 11)
        + _pad_left("7 天", 11)
        + _pad_left("30 天", 11)
        + _pad_left("離高點", 11)
    )
    print("-" * line_width)
    for item in prices:
        print(
            _pad_right(item["symbol"], 8)
            + _pad_left(_format_price(item["price_usd"]), 14)
            + _pad_left(_format_change(item["change_24h"]), 11)
            + _pad_left(_format_change(item.get("change_7d")), 11)
            + _pad_left(_format_change(item.get("change_30d")), 11)
            + _pad_left(_format_change(item.get("from_ath")), 11)
        )
    print("-" * line_width)
    print("資料來源：CoinGecko")
    print()


# ============================================================
# 8. 程式入口：直接執行這個檔案時才會跑
# ============================================================

def main():
    try:
        prices = fetch_prices()
    except PriceFetchError as e:
        # 失敗時印出中文說明，然後正常結束，不會跳出一大串英文錯誤
        print(f"抓取幣價失敗：{e}")
        return
    print_prices(prices)

    # 市佔率抓不到只印提醒，不影響上面的價格
    try:
        dominance = fetch_btc_dominance()
    except DominanceFetchError as e:
        print(f"BTC 市佔率暫時抓不到：{e}")
        dominance = None

    print(format_market_extras(prices, dominance))
    print()


if __name__ == "__main__":
    main()
