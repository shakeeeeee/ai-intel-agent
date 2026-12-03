"""
抓取「穩定幣總供給」（資料來源：DefiLlama 免費 API，不用金鑰）

執行方式：python fetch_stablecoins.py
需要套件：pip install requests

穩定幣是 USDT、USDC 這類「1 顆 = 1 美元」的幣。
總量變多，通常代表有更多美元換成穩定幣、放進加密市場；變少代表錢在流出。
這裡只算「掛鉤美元」的穩定幣（佔了幾乎全部）。
"""

from datetime import datetime, timedelta, timezone

import requests

# ============================================================
# 1. 設定區
# ============================================================

# DefiLlama 穩定幣「每天總量」的網址：一次給從 2017 年到今天的每一天
STABLECOIN_URL = "https://stablecoins.llama.fi/stablecoincharts/all"

# 要跟幾天前比
COMPARE_DAYS = [1, 7, 30, 180]

# 資料比較大（約 1.4 MB），等久一點
TIMEOUT_SECONDS = 20


# ============================================================
# 2. 自訂錯誤：抓資料失敗時用這個，裡面放看得懂的中文訊息
# ============================================================

class StablecoinError(Exception):
    """抓穩定幣資料失敗時丟出的錯誤，訊息是給人看的中文。"""


# ============================================================
# 3. 抓資料：拿到「日期 → 當天美元穩定幣總量」的對照表
# ============================================================

def _get_history():
    """回傳字典，例如 {date(2026, 12, 3): 280147761989.05, ...}"""
    # 送出請求，並把各種「連不上」的狀況翻成中文錯誤
    try:
        response = requests.get(STABLECOIN_URL, timeout=TIMEOUT_SECONDS)
    except requests.exceptions.Timeout:
        raise StablecoinError(f"連線逾時（超過 {TIMEOUT_SECONDS} 秒沒回應），請稍後再試。")
    except requests.exceptions.ConnectionError:
        raise StablecoinError("無法連線到 DefiLlama，請檢查網路是否正常。")
    except requests.exceptions.RequestException as e:
        raise StablecoinError(f"發送請求時發生問題：{e}")

    # 檢查狀態碼：200 代表成功，其他都算失敗
    if response.status_code == 429:
        raise StablecoinError("請求太頻繁了（狀態碼 429），請等一分鐘再試。")
    if response.status_code != 200:
        raise StablecoinError(f"DefiLlama 回傳錯誤（狀態碼 {response.status_code}），請稍後再試。")

    # 把回傳的文字轉成 Python 的資料
    try:
        data = response.json()
    except ValueError:
        raise StablecoinError("DefiLlama 回傳的資料格式看不懂，可能是對方暫時有問題。")
    if not isinstance(data, list):
        raise StablecoinError("DefiLlama 回傳的資料格式跟預期不同，可能是對方暫時有問題。")

    # 每一筆長這樣：{"date": "1764720000", "totalCirculatingUSD": {"peggedUSD": 2801...}}
    # date 是「從 1970 年起算的秒數」，換成日期；看不懂的那筆就跳過
    history = {}
    for item in data:
        try:
            day = datetime.fromtimestamp(int(item["date"]), timezone.utc).date()
            total = float(item["totalCirculatingUSD"]["peggedUSD"])
        except (KeyError, TypeError, ValueError):
            continue
        history[day] = total

    if not history:
        raise StablecoinError("DefiLlama 回傳的資料裡找不到穩定幣總量。")
    return history


def fetch_stablecoins():
    """
    回傳今天的總量，以及跟 1／7／30／180 天前比的變化，例如：
    {"date": date(2026, 12, 3), "total": 2801億,
     "changes": {7: {"before": 2813億, "diff": -12億, "pct": -0.43}, ...}}
    某天剛好沒資料，那一格就是 None。
    """
    history = _get_history()

    # 最新的一天（DefiLlama 當天的數字會隨時間更新，所以今天這筆是「目前為止」）
    latest_day = max(history)
    total = history[latest_day]

    changes = {}
    for days in COMPARE_DAYS:
        before = history.get(latest_day - timedelta(days=days))
        if before is None or before == 0:
            changes[days] = None
            continue
        changes[days] = {
            "before": before,
            "diff": total - before,
            "pct": (total - before) / before * 100,
        }
    return {"date": latest_day, "total": total, "changes": changes}


# ============================================================
# 4. 整理成文字：給 AI 看，也給人看
# ============================================================

def _yi(amount):
    """把美元換成「億美元」，例如 280147761989 → 2,801.5 億美元"""
    return f"{amount / 1e8:,.1f} 億美元"


def _change_text(days, change):
    """例如：比 30 天前 減少 133.3 億美元（-4.52%）"""
    if change is None:
        return f"{days} 天前：無資料"
    direction = "增加" if change["diff"] >= 0 else "減少"
    return f"比 {days} 天前{direction} {_yi(abs(change['diff']))}（{change['pct']:+.2f}%）"


def format_stablecoins(sc):
    """把 fetch_stablecoins() 的結果寫成幾行字。"""
    lines = [
        f"美元穩定幣總供給（資料來源：DefiLlama，{sc['date']}）：{_yi(sc['total'])}",
    ]
    for days in COMPARE_DAYS:
        lines.append(_change_text(days, sc["changes"][days]))
    return "\n".join(lines)


# ============================================================
# 5. 程式入口：直接執行這個檔案時才會跑
# ============================================================

def main():
    try:
        sc = fetch_stablecoins()
    except StablecoinError as e:
        print(f"抓取穩定幣總供給失敗：{e}")
        return
    print()
    print(format_stablecoins(sc))
    print()


if __name__ == "__main__":
    main()
