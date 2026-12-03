"""
抓取一年的每日價格，算出長期數字（資料來源：CoinGecko 免費 API，不用金鑰）

執行方式：python fetch_history.py
需要套件：pip install requests

免費版最多只能拿 365 天，所以這裡看的「長期」是一年內：
1. 90 天、180 天、365 天的漲跌幅
2. 200 日均價（過去 200 天收盤價的平均），以及現價比它高或低幾 %
3. 200 日均價本身跟 30 天前比是往上還是往下（看長期方向有沒有在轉）

數字都由程式算，不讓 AI 估。
"""

import time

from fetch_prices import COINS, _get_json

# ============================================================
# 1. 設定區
# ============================================================

# CoinGecko「歷史價格」網址：{coin_id} 換成幣的 id
HISTORY_URL = "https://api.coingecko.com/api/v3/coins/{coin_id}/market_chart"

# 要拿幾天（免費版最多 365 天，超過會被拒絕）
DAYS = 365

# 要算哪幾個期間的漲跌幅（天）
PERIODS = [90, 180, 365]

# 均線天數，以及要跟幾天前的均線比
MA_DAYS = 200
MA_COMPARE_DAYS = 30

# 每個幣之間等幾秒，避免請求太頻繁被 CoinGecko 擋（免費版有次數限制）
PAUSE_SECONDS = 2

# 還是被擋（狀態碼 429）時，等幾秒再試一次。
# 實測：前面抓價格、市佔率已經用掉 2 次，接著連抓 4 個幣，第 4 個常被擋
RETRY_WAIT_SECONDS = 60


# ============================================================
# 2. 自訂錯誤
# ============================================================

class HistoryError(Exception):
    """抓歷史價格失敗時丟出的錯誤。抓不到不影響推播，只是少了長期部分。"""


# ============================================================
# 3. 計算
# ============================================================

def _pct(new, old):
    """漲跌幅（%）；舊值沒有或是 0 就回傳 None。"""
    if not old:
        return None
    return (new / old - 1) * 100


def summarize_closes(closes):
    """
    從每日價格（舊到新，最後一筆是現在）算出長期數字。
    資料天數不夠算某一項時，那一項就是 None。
    """
    price = closes[-1]
    changes = {}
    for days in PERIODS:
        changes[days] = _pct(price, closes[-1 - days]) if len(closes) > days else None

    ma = ma_before = None
    if len(closes) >= MA_DAYS:
        ma = sum(closes[-MA_DAYS:]) / MA_DAYS
    if len(closes) >= MA_DAYS + MA_COMPARE_DAYS:
        older = closes[-MA_DAYS - MA_COMPARE_DAYS:-MA_COMPARE_DAYS]
        ma_before = sum(older) / MA_DAYS

    return {
        "price": price,
        "changes": changes,
        "ma": ma,
        "vs_ma": _pct(price, ma),
        "ma_change": _pct(ma, ma_before) if ma is not None else None,
    }


# ============================================================
# 4. 抓資料：某個幣抓不到就跳過；全部都抓不到才算失敗
# ============================================================

def _fetch_closes(coin_id):
    """回傳這個幣一年的每日價格（舊到新）。"""
    data = _get_json(
        HISTORY_URL.format(coin_id=coin_id),
        {"vs_currency": "usd", "days": DAYS, "interval": "daily"},
        HistoryError,
    )
    try:
        closes = [float(row[1]) for row in data["prices"] if row[1] is not None]
    except (KeyError, TypeError, IndexError, ValueError):
        raise HistoryError("回傳的資料格式跟預期不同")
    if len(closes) < 2:
        raise HistoryError("回傳的價格太少")
    return closes


def _fetch_with_retry(coin_id, retry_wait):
    """抓一個幣；被擋（429）就等一下再試一次，其他錯誤直接放棄。"""
    try:
        return _fetch_closes(coin_id)
    except HistoryError as e:
        if "429" not in str(e):
            raise
    print(f"【注意】CoinGecko 說請求太頻繁，等 {retry_wait} 秒再試一次…")
    time.sleep(retry_wait)
    return _fetch_closes(coin_id)


def fetch_history(coins=COINS, pause=PAUSE_SECONDS, retry_wait=RETRY_WAIT_SECONDS):
    """
    回傳例如 {"BTC": {"price": ..., "changes": {90: -20.1, 180: ..., 365: ...},
                      "ma": 71200, "vs_ma": -23.4, "ma_change": -4.2}, ...}
    抓不到的幣不會在裡面。
    """
    result = {}
    errors = []
    for index, (symbol, coin_id) in enumerate(coins.items()):
        if index > 0:
            time.sleep(pause)
        try:
            result[symbol] = summarize_closes(_fetch_with_retry(coin_id, retry_wait))
        except HistoryError as e:
            errors.append((symbol, str(e)))

    for symbol, message in errors:
        print(f"【注意】{symbol} 一年價格：{message}")
    if not result:
        raise HistoryError(f"{errors[0][0]}：{errors[0][1]}")
    return result


# ============================================================
# 5. 整理成文字：給 AI 看，也給人看
# ============================================================

def _text(value, unit="%"):
    return "無資料" if value is None else f"{value:+.1f}{unit}"


def format_history(history):
    """把 fetch_history() 的結果寫成要交給 AI 的文字。"""
    lines = [f"長期數字（CoinGecko 每日價格，最多一年；{MA_DAYS} 日均價是過去 {MA_DAYS} 天價格的平均）："]
    for symbol, item in history.items():
        changes = "、".join(f"{days} 天 {_text(item['changes'][days])}" for days in PERIODS)
        if item["ma"] is None:
            ma_text = f"{MA_DAYS} 日均價無資料"
        else:
            ma_text = (
                f"現價比 {MA_DAYS} 日均價 {_text(item['vs_ma'])}；"
                f"{MA_DAYS} 日均價跟 {MA_COMPARE_DAYS} 天前比 {_text(item['ma_change'])}"
            )
        lines.append(f"{symbol}：{changes}；{ma_text}")
    return "\n".join(lines)


def main():
    try:
        history = fetch_history()
    except HistoryError as e:
        print(f"抓取一年價格失敗：{e}")
        return
    print()
    print(format_history(history))
    print()


if __name__ == "__main__":
    main()
