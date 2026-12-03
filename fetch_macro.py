"""
抓取美國總經資料：聯準會政策利率、美債殖利率（資料來源：FRED，需要免費金鑰）

執行方式：python fetch_macro.py
需要套件：pip install requests python-dotenv
需要金鑰：.env 裡寫一行 FRED_API_KEY=你的金鑰（GitHub 上放在 Secrets）

政策利率：聯準會決定的「基本借錢成本」，大約每 6 週開會決定要不要調整。
美債殖利率：借錢給美國政府能拿到的利息。殖利率越高，把錢放在安全的地方越划算。
10 年減 2 年（利差）：負數叫「殖利率倒掛」，常被當成景氣轉弱的警訊。
殖利率會晚 1～2 個工作天才公布，所以日期會比今天早。
"""

import os
from datetime import date, timedelta
from pathlib import Path

import requests
from dotenv import load_dotenv

# ============================================================
# 1. 設定區
# ============================================================

# 這個程式所在的資料夾（.env 放在這裡）
PROJECT_DIR = Path(__file__).parent

# FRED 正式給程式用的網址（網址裡會帶金鑰，所以錯誤訊息絕對不能印出網址）
FRED_URL = "https://api.stlouisfed.org/fred/series/observations"

# FRED 的資料代號
POLICY_UPPER = "DFEDTARU"  # 政策利率目標區間：上限
POLICY_LOWER = "DFEDTARL"  # 政策利率目標區間：下限
YIELDS = {
    "2 年期": "DGS2",
    "10 年期": "DGS10",
}

# 政策利率往回看幾天，找出「上次調整」（大約 2 年）
POLICY_LOOKBACK_DAYS = 730

# 殖利率往回看幾天（要能跟 1 個月前比，多抓一點）
YIELD_LOOKBACK_DAYS = 60

# 殖利率要跟幾天前比：(天數, 說法)
YIELD_COMPARE = [(7, "1 週前"), (30, "1 個月前")]

# 最多等幾秒，超過就放棄，避免程式卡住
TIMEOUT_SECONDS = 20


# ============================================================
# 2. 自訂錯誤：抓資料失敗時用這個，裡面放看得懂的中文訊息
# ============================================================

class MacroError(Exception):
    """抓總經資料失敗時丟出的錯誤，訊息是給人看的中文。"""


# ============================================================
# 3. 共用小工具：向 FRED 要一個代號的資料
# ============================================================

def _get_api_key():
    """從 .env（在你電腦上）或 GitHub Secrets（在雲端）讀出金鑰。"""
    load_dotenv(PROJECT_DIR / ".env")
    key = os.getenv("FRED_API_KEY")
    if not key:
        raise MacroError("找不到 FRED_API_KEY，請在 .env 或 GitHub 的 Secrets 加上這把金鑰")
    return key


def _get_series(series_id, api_key, start):
    """
    抓一個代號從 start 那天到今天的資料，回傳由舊到新的清單：
    [(date(2026, 12, 1), 5.06), ...]
    FRED 沒資料的日子（例如假日）會寫成 "."，這種的直接跳過。
    """
    params = {
        "series_id": series_id,
        "api_key": api_key,
        "file_type": "json",
        "observation_start": start.isoformat(),
    }

    # 注意：requests 的英文錯誤訊息裡可能含網址（網址裡有金鑰），所以只說是哪一類錯誤
    try:
        response = requests.get(FRED_URL, params=params, timeout=TIMEOUT_SECONDS)
    except requests.exceptions.Timeout:
        raise MacroError(f"連線逾時（超過 {TIMEOUT_SECONDS} 秒沒回應）")
    except requests.exceptions.ConnectionError:
        raise MacroError("無法連線到 FRED，請檢查網路是否正常")
    except requests.exceptions.RequestException as e:
        raise MacroError(f"發送請求時發生問題（{type(e).__name__}）")

    # 檢查狀態碼：200 代表成功
    if response.status_code in (400, 401, 403):
        raise MacroError(
            f"FRED 不接受這次請求（狀態碼 {response.status_code}），"
            "最常見的原因是金鑰貼錯，請檢查 FRED_API_KEY"
        )
    if response.status_code == 429:
        raise MacroError("請求太頻繁了（狀態碼 429），請等一分鐘再試")
    if response.status_code != 200:
        raise MacroError(f"FRED 回傳錯誤（狀態碼 {response.status_code}），請稍後再試")

    try:
        observations = response.json()["observations"]
    except (ValueError, KeyError, TypeError):
        raise MacroError("FRED 回傳的資料格式看不懂，可能是對方暫時有問題")

    rows = []
    for item in observations:
        try:
            rows.append((date.fromisoformat(item["date"]), float(item["value"])))
        except (KeyError, TypeError, ValueError):
            continue  # "." 或看不懂的那筆就跳過
    if not rows:
        raise MacroError(f"FRED 的 {series_id} 沒有資料")
    rows.sort()
    return rows


def _value_on_or_before(rows, target):
    """找 target 那天的數字；那天沒資料（例如週末）就往前找最近的一天。找不到回傳 None。"""
    found = None
    for day, value in rows:
        if day > target:
            break
        found = value
    return found


# ============================================================
# 4. 政策利率：目前的目標區間，以及上次調整
# ============================================================

def _fetch_policy_rate(api_key):
    """
    回傳例如：
    {"date": date(2026, 12, 3), "lower": 3.75, "upper": 4.0,
     "last_change": {"date": date(2026, 10, 30), "from_lower": 4.0, "from_upper": 4.25}}
    往回 2 年都沒有調整的話，last_change 是 None。
    """
    start = date.today() - timedelta(days=POLICY_LOOKBACK_DAYS)
    uppers = _get_series(POLICY_UPPER, api_key, start)
    lowers = dict(_get_series(POLICY_LOWER, api_key, start))

    latest_day, upper = uppers[-1]
    lower = lowers.get(latest_day)

    # 由新往舊找：第一個「上限跟前一天不一樣」的日子，就是上次調整
    last_change = None
    for i in range(len(uppers) - 1, 0, -1):
        day, value = uppers[i]
        prev_day, prev_value = uppers[i - 1]
        if value != prev_value:
            last_change = {
                "date": day,
                "from_upper": prev_value,
                "from_lower": lowers.get(prev_day),
            }
            break

    return {"date": latest_day, "lower": lower, "upper": upper, "last_change": last_change}


# ============================================================
# 5. 美債殖利率：最新、跟 1 週前和 1 個月前比
# ============================================================

def _fetch_yields(api_key):
    """
    回傳兩個東西：
    1. 每個期限的資料，例如 {"10 年期": {"date": ..., "value": 5.06, "changes": {7: 0.13, 30: 0.3}}}
       （changes 是「百分點」，0.13 = 13 個基點；抓不到的期限是 None）
    2. 錯誤訊息清單
    """
    start = date.today() - timedelta(days=YIELD_LOOKBACK_DAYS)
    results = {}
    errors = []
    for name, series_id in YIELDS.items():
        try:
            rows = _get_series(series_id, api_key, start)
        except MacroError as e:
            results[name] = None
            errors.append(f"{name}殖利率：{e}")
            continue

        latest_day, value = rows[-1]
        changes = {}
        for days, _ in YIELD_COMPARE:
            before = _value_on_or_before(rows, latest_day - timedelta(days=days))
            changes[days] = None if before is None else value - before
        results[name] = {"date": latest_day, "value": value, "changes": changes}
    return results, errors


# ============================================================
# 6. 一次抓全部：某一項抓不到就填 None；全部都抓不到才算失敗
# ============================================================

def fetch_macro():
    """回傳 {"policy": {...} 或 None, "yields": {...}}"""
    api_key = _get_api_key()
    errors = []

    policy = None
    try:
        policy = _fetch_policy_rate(api_key)
    except MacroError as e:
        errors.append(f"政策利率：{e}")

    yields, yield_errors = _fetch_yields(api_key)
    errors.extend(yield_errors)

    # 有部分沒抓到：印出來讓人知道，但其他的照用
    for message in errors:
        print(f"【注意】{message}")

    if policy is None and all(v is None for v in yields.values()):
        raise MacroError(errors[0])
    return {"policy": policy, "yields": yields}


# ============================================================
# 7. 整理成文字：給 AI 看，也給人看
# ============================================================

def _bp_text(change):
    """百分點 → 基點，例如 0.13 → +13 個基點"""
    if change is None:
        return "無資料"
    return f"{round(change * 100):+d} 個基點"


def _range_text(lower, upper):
    """例如 3.75%～4.00%；下限缺資料就只寫上限"""
    if lower is None:
        return f"上限 {upper:.2f}%"
    return f"{lower:.2f}%～{upper:.2f}%"


def format_macro(macro):
    """把 fetch_macro() 的結果寫成幾行字。"""
    lines = ["美國總經（資料來源：FRED；1 個基點 = 0.01 個百分點）："]

    policy = macro["policy"]
    if policy is None:
        lines.append("聯準會政策利率：無資料")
    else:
        text = f"聯準會政策利率目標區間：{_range_text(policy['lower'], policy['upper'])}（{policy['date']}）"
        change = policy["last_change"]
        if change is None:
            text += f"；近 {POLICY_LOOKBACK_DAYS // 365} 年沒有調整"
        else:
            diff = policy["upper"] - change["from_upper"]
            direction = "升息" if diff > 0 else "降息"
            text += (
                f"；上次調整是 {change['date']} {direction} {abs(round(diff * 100))} 個基點"
                f"（原本 {_range_text(change['from_lower'], change['from_upper'])}）"
            )
        lines.append(text)

    for name, data in macro["yields"].items():
        if data is None:
            lines.append(f"{name}美債殖利率：無資料")
            continue
        compare = "，".join(
            f"比 {label} {_bp_text(data['changes'][days])}" for days, label in YIELD_COMPARE
        )
        lines.append(f"{name}美債殖利率：{data['value']:.2f}%（{data['date']}），{compare}")

    # 10 年減 2 年的利差：兩個都有、而且是同一天的數字才算
    two, ten = macro["yields"].get("2 年期"), macro["yields"].get("10 年期")
    if two and ten and two["date"] == ten["date"]:
        spread = ten["value"] - two["value"]
        status = "倒掛" if spread < 0 else "沒有倒掛"
        lines.append(f"10 年減 2 年利差：{spread:+.2f} 個百分點（{status}）")
    return "\n".join(lines)


# ============================================================
# 8. 程式入口：直接執行這個檔案時才會跑
# ============================================================

def main():
    try:
        macro = fetch_macro()
    except MacroError as e:
        print(f"抓取總經資料失敗：{e}")
        return
    print()
    print(format_macro(macro))
    print()


if __name__ == "__main__":
    main()
