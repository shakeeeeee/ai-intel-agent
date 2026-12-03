"""
抓取「資金費率」和「未平倉量」（資料來源：OKX 公開 API，不用金鑰）

執行方式：python fetch_derivatives.py
需要套件：pip install requests

資金費率：永續合約（可以開槓桿、沒有到期日的期貨）裡，做多和做空的人每隔幾小時互相付的一筆小錢。
    正數 → 做多的人付給做空的人，代表押漲的人比較多；負數則相反。
未平倉量：目前還沒結束的合約總共有多少錢（以美元計）。
    注意：幣價下跌時，就算沒人平倉，用美元算的未平倉量也會跟著變少。
"""

from datetime import timedelta

import requests

# ============================================================
# 1. 設定區
# ============================================================

# 要追蹤的幣種（OKX 用的代號，跟 fetch_prices.py 的幣種一樣）
COINS = ["BTC", "ETH", "BNB", "SUI"]

OKX = "https://www.okx.com"

# 資金費率歷史：一次最多 100 筆，每 8 小時一筆，大約 33 天
FUNDING_URL = OKX + "/api/v5/public/funding-rate-history"

# 未平倉量統計：每天一筆，大約 180 天
OPEN_INTEREST_URL = OKX + "/api/v5/rubik/stat/contracts/open-interest-volume"

# 資金費率算平均的期間（天）
FUNDING_AVG_DAYS = [7, 30]

# 未平倉量要跟幾天前比
OI_COMPARE_DAYS = [1, 7, 30]

# 最多等幾秒，超過就放棄，避免程式卡住
TIMEOUT_SECONDS = 15


# ============================================================
# 2. 自訂錯誤：抓資料失敗時用這個，裡面放看得懂的中文訊息
# ============================================================

class DerivativesError(Exception):
    """抓資金費率或未平倉量失敗時丟出的錯誤，訊息是給人看的中文。"""


# ============================================================
# 3. 共用小工具：向 OKX 要資料，失敗就翻成中文錯誤
# ============================================================

def _okx_get(url, params):
    """向 OKX 送出請求，成功就回傳 data 那一段（清單）。"""
    try:
        response = requests.get(url, params=params, timeout=TIMEOUT_SECONDS)
    except requests.exceptions.Timeout:
        raise DerivativesError(f"連線逾時（超過 {TIMEOUT_SECONDS} 秒沒回應）")
    except requests.exceptions.ConnectionError:
        raise DerivativesError("無法連線到 OKX，請檢查網路是否正常")
    except requests.exceptions.RequestException as e:
        raise DerivativesError(f"發送請求時發生問題：{e}")

    # 檢查狀態碼：200 代表成功
    if response.status_code == 429:
        raise DerivativesError("請求太頻繁了（狀態碼 429），請等一分鐘再試")
    if response.status_code in (403, 451):
        raise DerivativesError(f"OKX 拒絕這個地區連線（狀態碼 {response.status_code}）")
    if response.status_code != 200:
        raise DerivativesError(f"OKX 回傳錯誤（狀態碼 {response.status_code}）")

    try:
        body = response.json()
    except ValueError:
        raise DerivativesError("OKX 回傳的資料格式看不懂，可能是對方暫時有問題")

    # OKX 自己還有一個 code，"0" 才是成功
    if not isinstance(body, dict) or body.get("code") != "0":
        msg = body.get("msg") if isinstance(body, dict) else ""
        raise DerivativesError(f"OKX 回傳錯誤：{msg or '原因不明'}")

    data = body.get("data")
    if not isinstance(data, list) or not data:
        raise DerivativesError("OKX 沒有回傳資料")
    return data


# ============================================================
# 4. 資金費率：最近一次、近 7 天平均、近 30 天平均
# ============================================================

def _fetch_funding(coin):
    """
    回傳例如：
    {"latest": 0.0000086, "interval_hours": 8, "avg": {7: 0.00004, 30: 0.00005}}
    費率是「每次收取」的比例，0.0001 = 0.01%。
    """
    data = _okx_get(FUNDING_URL, {"instId": f"{coin}-USDT-SWAP", "limit": 100})

    # 整理成 (時間毫秒, 費率)，看不懂的那筆就跳過；第一筆是最新的
    rows = []
    for item in data:
        try:
            rows.append((int(item["fundingTime"]), float(item["fundingRate"])))
        except (KeyError, TypeError, ValueError):
            continue
    if not rows:
        raise DerivativesError("資金費率資料格式跟預期不同")
    rows.sort(reverse=True)

    latest_time, latest_rate = rows[0]

    # 每幾小時收一次：看最新兩筆差幾小時
    interval_hours = None
    if len(rows) >= 2:
        interval_hours = round((rows[0][0] - rows[1][0]) / 3_600_000)

    # 算平均：只算「最近 N 天內」的那幾筆；資料不夠 N 天就寫無資料，不硬算
    oldest_time = rows[-1][0]
    averages = {}
    for days in FUNDING_AVG_DAYS:
        start = latest_time - days * 86_400_000
        if oldest_time > start:
            averages[days] = None
            continue
        rates = [rate for t, rate in rows if t > start]
        averages[days] = sum(rates) / len(rates)

    return {"latest": latest_rate, "interval_hours": interval_hours, "avg": averages}


# ============================================================
# 5. 未平倉量：最新一天，跟 1／7／30 天前比
# ============================================================

def _fetch_open_interest(coin):
    """
    回傳例如：
    {"latest": 2923853506.16, "changes": {1: -1.45, 7: -8.2, 30: -20.1}}
    changes 是漲跌 %，某天沒資料就是 None。
    """
    data = _okx_get(OPEN_INTEREST_URL, {"ccy": coin, "period": "1D"})

    # 每筆長這樣：["時間毫秒", "未平倉量（美元）", "成交量（美元）"]
    by_time = {}
    for item in data:
        try:
            by_time[int(item[0])] = float(item[1])
        except (IndexError, TypeError, ValueError):
            continue
    if not by_time:
        raise DerivativesError("未平倉量資料格式跟預期不同")

    latest_time = max(by_time)
    latest = by_time[latest_time]

    changes = {}
    for days in OI_COMPARE_DAYS:
        before_time = latest_time - int(timedelta(days=days).total_seconds() * 1000)
        before = by_time.get(before_time)
        if before is None or before == 0:
            changes[days] = None
        else:
            changes[days] = (latest - before) / before * 100
    return {"latest": latest, "changes": changes}


# ============================================================
# 6. 一次抓全部：某個幣、某一項抓不到就填 None；全部都抓不到才算失敗
# ============================================================

def fetch_derivatives(coins=COINS):
    """
    回傳清單，例如：
    [{"symbol": "BTC", "funding": {...} 或 None, "open_interest": {...} 或 None}, ...]
    """
    results = []
    errors = []
    for coin in coins:
        item = {"symbol": coin, "funding": None, "open_interest": None}
        try:
            item["funding"] = _fetch_funding(coin)
        except DerivativesError as e:
            errors.append(f"{coin} 資金費率：{e}")
        try:
            item["open_interest"] = _fetch_open_interest(coin)
        except DerivativesError as e:
            errors.append(f"{coin} 未平倉量：{e}")
        results.append(item)

    # 有部分沒抓到：印出來讓人知道，但其他的照用
    for message in errors:
        print(f"【注意】{message}")

    # 每一項都沒抓到，才算整個失敗
    if len(errors) == len(coins) * 2:
        raise DerivativesError(errors[0])
    return results


# ============================================================
# 7. 整理成文字：給 AI 看，也給人看
# ============================================================

def _rate_text(rate):
    """費率格式：0.0000086 → +0.0009%"""
    if rate is None:
        return "無資料"
    # 太小的數字（例如 -0.0000072%）四捨五入會變成 -0.0000%，直接寫「約 0%」比較好懂
    if round(rate * 100, 4) == 0:
        return "約 0%"
    return f"{rate * 100:+.4f}%"


def _pct_text(pct):
    """漲跌格式：-1.4523 → -1.45%"""
    if pct is None:
        return "無資料"
    return f"{pct:+.2f}%"


def format_derivatives(results):
    """把 fetch_derivatives() 的結果寫成幾行字。"""
    lines = ["永續合約資金費率（資料來源：OKX，USDT 永續合約；正數代表做多的人付錢給做空的人）："]
    for item in results:
        f = item["funding"]
        if f is None:
            lines.append(f"{item['symbol']}：無資料")
            continue
        interval = f"每 {f['interval_hours']} 小時收一次" if f["interval_hours"] else "收取間隔不明"
        averages = "，".join(
            f"近 {days} 天平均 {_rate_text(f['avg'][days])}" for days in FUNDING_AVG_DAYS
        )
        lines.append(f"{item['symbol']}（{interval}）：最近一次 {_rate_text(f['latest'])}，{averages}")

    lines.append("")
    lines.append("合約未平倉量（資料來源：OKX，該幣在 OKX 的合約，以美元計；幣價下跌時也會跟著變少）：")
    for item in results:
        oi = item["open_interest"]
        if oi is None:
            lines.append(f"{item['symbol']}：無資料")
            continue
        changes = "，".join(
            f"比 {days} 天前 {_pct_text(oi['changes'][days])}" for days in OI_COMPARE_DAYS
        )
        lines.append(f"{item['symbol']}：{oi['latest'] / 1e8:,.2f} 億美元，{changes}")
    return "\n".join(lines)


# ============================================================
# 8. 程式入口：直接執行這個檔案時才會跑
# ============================================================

def main():
    try:
        results = fetch_derivatives()
    except DerivativesError as e:
        print(f"抓取資金費率和未平倉量失敗：{e}")
        return
    print()
    print(format_derivatives(results))
    print()


if __name__ == "__main__":
    main()
