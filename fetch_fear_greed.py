"""
抓取「恐慌與貪婪指數」（資料來源：alternative.me 免費 API，不用金鑰）

執行方式：python fetch_fear_greed.py
需要套件：pip install requests

指數是 0 到 100 的分數，代表幣圈整體情緒：
0~24 極度恐懼、25~46 恐懼、47~54 中性、55~75 貪婪、76~100 極度貪婪（分界以 alternative.me 為準）
一天更新一次。
"""

from datetime import datetime

import requests

# ============================================================
# 1. 設定區
# ============================================================

# alternative.me 恐慌與貪婪指數的網址
FNG_URL = "https://api.alternative.me/fng/"

# 一次抓幾天：今天 + 過去 180 天（半年），所以是 181 天
DAYS = 181

# 最多等幾秒，超過就放棄，避免程式卡住
TIMEOUT_SECONDS = 10

# 英文分類 → 中文
LABELS = {
    "Extreme Fear": "極度恐懼",
    "Fear": "恐懼",
    "Neutral": "中性",
    "Greed": "貪婪",
    "Extreme Greed": "極度貪婪",
}

# 依照 alternative.me 的規定，顯示數據時要在旁邊標註來源
SOURCE_NOTE = "恐慌與貪婪指數來源：alternative.me"


# ============================================================
# 2. 自訂錯誤：抓指數失敗時用這個，裡面放看得懂的中文訊息
# ============================================================

class FearGreedError(Exception):
    """抓恐慌指數失敗時丟出的錯誤，訊息是給人看的中文。"""


# ============================================================
# 3. 抓資料：向 alternative.me 要過去 181 天的指數
# ============================================================

def _get_history():
    """抓過去 181 天的原始資料，回傳清單，第一筆是今天，越後面越舊。"""
    try:
        response = requests.get(FNG_URL, params={"limit": DAYS}, timeout=TIMEOUT_SECONDS)
    except requests.exceptions.Timeout:
        raise FearGreedError(f"連線逾時（超過 {TIMEOUT_SECONDS} 秒沒回應），請稍後再試。")
    except requests.exceptions.ConnectionError:
        raise FearGreedError("無法連線到 alternative.me，請檢查網路是否正常。")
    except requests.exceptions.RequestException as e:
        raise FearGreedError(f"發送請求時發生問題：{e}")

    # 檢查狀態碼：200 代表成功，其他都算失敗
    if response.status_code == 429:
        raise FearGreedError("請求太頻繁了（狀態碼 429），請等一分鐘再試。")
    if response.status_code != 200:
        raise FearGreedError(f"alternative.me 回傳錯誤（狀態碼 {response.status_code}），請稍後再試。")

    # 把回傳的文字轉成 Python 字典，並確認裡面真的有資料
    try:
        body = response.json()
        rows = body["data"]
        history = [
            {
                "value": int(row["value"]),
                "label": LABELS.get(row["value_classification"], row["value_classification"]),
                "time": int(row["timestamp"]),
            }
            for row in rows
        ]
    except (ValueError, KeyError, TypeError):
        raise FearGreedError("alternative.me 回傳的資料格式看不懂，可能是對方暫時有問題。")

    if not history:
        raise FearGreedError("alternative.me 沒有回傳任何指數資料。")

    # 保險起見，照時間排好：新的在前面
    history.sort(key=lambda row: row["time"], reverse=True)
    return history


def _value_days_ago(history, days):
    """拿 N 天前的分數；資料不夠久就回傳 None。"""
    return history[days]["value"] if len(history) > days else None


def _stats(history, days):
    """算最近 N 天（含今天）的平均、最低、最高。資料不足 N 天時，就用現有的天數算。"""
    values = [row["value"] for row in history[:days]]
    return {
        "avg": round(sum(values) / len(values), 1),
        "min": min(values),
        "max": max(values),
    }


def fetch_fear_greed():
    """
    抓恐慌與貪婪指數，並整理出今天、過去和平均的數字。回傳例如：
    {"value": 13, "label": "極度恐懼", "date": "2026-12-03", "streak": 6,
     "yesterday": 12, "ago_7": 11, "ago_30": 26, "ago_180": 12,
     "last_7": {...}, "last_30": {...}, "last_180": {...}}
    """
    history = _get_history()
    today = history[0]

    # 連續幾天都是同一個分類（例如連續 6 天極度恐懼）
    streak = 0
    for row in history:
        if row["label"] != today["label"]:
            break
        streak += 1

    return {
        "value": today["value"],
        "label": today["label"],
        "date": datetime.fromtimestamp(today["time"]).strftime("%Y-%m-%d"),
        "streak": streak,
        "yesterday": _value_days_ago(history, 1),
        "ago_7": _value_days_ago(history, 7),
        "ago_30": _value_days_ago(history, 30),
        "ago_180": _value_days_ago(history, 180),
        "last_7": _stats(history, 7),
        "last_30": _stats(history, 30),
        "last_180": _stats(history, 180),
    }


# ============================================================
# 4. 整理成文字：給 AI 看，也給人看
# ============================================================

def format_fear_greed(fg):
    """把 fetch_fear_greed() 的結果寫成幾行字。"""

    def show(value):
        return "無資料" if value is None else str(value)

    return "\n".join([
        f"恐慌與貪婪指數：今天 {fg['value']}（{fg['label']}），已連續 {fg['streak']} 天{fg['label']}",
        f"昨天 {show(fg['yesterday'])}，7 天前 {show(fg['ago_7'])}，"
        f"30 天前 {show(fg['ago_30'])}，180 天前 {show(fg['ago_180'])}",
        f"近 7 天平均 {fg['last_7']['avg']}，近 30 天平均 {fg['last_30']['avg']}，"
        f"近 180 天平均 {fg['last_180']['avg']}",
        f"近 30 天最低 {fg['last_30']['min']}、最高 {fg['last_30']['max']}；"
        f"近 180 天最低 {fg['last_180']['min']}、最高 {fg['last_180']['max']}",
    ])


# ============================================================
# 5. 程式入口：直接執行這個檔案時才會跑
# ============================================================

def main():
    try:
        fg = fetch_fear_greed()
    except FearGreedError as e:
        print(f"抓取恐慌與貪婪指數失敗：{e}")
        return
    print()
    print(f"資料日期：{fg['date']}")
    print(format_fear_greed(fg))
    print(SOURCE_NOTE)
    print()


if __name__ == "__main__":
    main()
