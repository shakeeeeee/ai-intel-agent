"""
抓取美國現貨 ETF 的資金流入流出（資料來源：SoSoValue，需要免費金鑰）

執行方式：python fetch_etf_flows.py
需要套件：pip install requests python-dotenv
需要金鑰：.env 裡寫一行 SOSO_API_KEY=你的金鑰（GitHub 上放在 Secrets）

美國有很多「現貨 ETF」：投資人在一般券商買它，基金就得去市場上買真的 BTC 或 ETH。
淨流入 = 當天買 ETF 的錢比賣的多；淨流出則相反。
只有美國交易日才有資料，而且要隔天才結算，所以日期會比今天早。
SoSoValue 目前沒有收錄 SUI 和 BNB 的 ETF，所以只抓 BTC 和 ETH。
"""

import os
from pathlib import Path

import requests
from dotenv import load_dotenv

# ============================================================
# 1. 設定區
# ============================================================

# 這個程式所在的資料夾（.env 放在這裡）
PROJECT_DIR = Path(__file__).parent

# SoSoValue「美國現貨 ETF 每日合計」的網址
ETF_URL = "https://openapi.sosovalue.com/openapi/v1/etfs/summary-history"

# 要抓的幣（SoSoValue 有收錄的）
SYMBOLS = ["BTC", "ETH"]

# 一次抓幾筆（SoSoValue 只給最近 1 個月，大約 21 個交易日，抓 40 筆一定夠）
LIMIT = 40

# 「近幾個交易日合計」
RECENT_DAYS = 5

# 最多等幾秒，超過就放棄，避免程式卡住
TIMEOUT_SECONDS = 20


# ============================================================
# 2. 自訂錯誤：抓資料失敗時用這個，裡面放看得懂的中文訊息
# ============================================================

class EtfFlowError(Exception):
    """抓 ETF 資金流失敗時丟出的錯誤，訊息是給人看的中文。"""


# ============================================================
# 3. 共用小工具：讀金鑰、向 SoSoValue 要一個幣的資料
# ============================================================

def _get_api_key():
    """從 .env（在你電腦上）或 GitHub Secrets（在雲端）讀出金鑰。"""
    load_dotenv(PROJECT_DIR / ".env")
    key = os.getenv("SOSO_API_KEY")
    if not key:
        raise EtfFlowError("找不到 SOSO_API_KEY，請在 .env 或 GitHub 的 Secrets 加上這把金鑰")
    return key


def _get_history(symbol, api_key):
    """
    抓一個幣的每日資料，回傳由新到舊的清單，只留下「已經結算」的日子：
    [{"date": "2026-12-02", "net_inflow": 190241618.55, "net_assets": 70681041196.1}, ...]
    """
    params = {"symbol": symbol, "country_code": "US", "limit": LIMIT}
    headers = {"x-soso-api-key": api_key}

    # 注意：英文錯誤訊息可能帶出請求內容，所以只說是哪一類錯誤
    try:
        response = requests.get(ETF_URL, params=params, headers=headers, timeout=TIMEOUT_SECONDS)
    except requests.exceptions.Timeout:
        raise EtfFlowError(f"連線逾時（超過 {TIMEOUT_SECONDS} 秒沒回應）")
    except requests.exceptions.ConnectionError:
        raise EtfFlowError("無法連線到 SoSoValue，請檢查網路是否正常")
    except requests.exceptions.RequestException as e:
        raise EtfFlowError(f"發送請求時發生問題（{type(e).__name__}）")

    # 檢查狀態碼：200 代表成功
    if response.status_code in (401, 403):
        raise EtfFlowError(
            f"SoSoValue 不接受這把金鑰（狀態碼 {response.status_code}），請檢查 SOSO_API_KEY"
        )
    if response.status_code == 429:
        raise EtfFlowError("請求太頻繁或本月額度用完了（狀態碼 429），請稍後再試")
    if response.status_code != 200:
        raise EtfFlowError(f"SoSoValue 回傳錯誤（狀態碼 {response.status_code}），請稍後再試")

    try:
        body = response.json()
    except ValueError:
        raise EtfFlowError("SoSoValue 回傳的資料格式看不懂，可能是對方暫時有問題")

    # SoSoValue 自己還有一個 code，0 才是成功
    if not isinstance(body, dict) or body.get("code") != 0:
        message = body.get("message") if isinstance(body, dict) else ""
        raise EtfFlowError(f"SoSoValue 回傳錯誤：{message or '原因不明'}")
    data = body.get("data")
    if not isinstance(data, list):
        raise EtfFlowError("SoSoValue 回傳的資料格式跟預期不同")

    # 最新一天有時還沒結算，流入是空的（None）：這種的跳過
    rows = []
    for item in data:
        try:
            if item.get("total_net_inflow") is None:
                continue
            rows.append({
                "date": str(item["date"]),
                "net_inflow": float(item["total_net_inflow"]),
                "net_assets": float(item["total_net_assets"]) if item.get("total_net_assets") is not None else None,
            })
        except (AttributeError, KeyError, TypeError, ValueError):
            continue
    if not rows:
        raise EtfFlowError("SoSoValue 沒有已結算的資料")

    # 日期格式是 2026-12-02，直接用文字排序就是由舊到新；反過來變成由新到舊
    rows.sort(key=lambda row: row["date"], reverse=True)
    return rows


# ============================================================
# 4. 算數字：最近一天、近 5 天合計、近 1 個月合計、連續天數
# ============================================================

def _summarize_rows(rows):
    """把一個幣的每日資料整理成要給 AI 的幾個數字。"""
    latest = rows[0]

    # 連續流入或流出幾天：從最新一天往回數，方向一樣就加 1；遇到 0 或方向相反就停
    streak = 0
    direction = 1 if latest["net_inflow"] > 0 else -1 if latest["net_inflow"] < 0 else 0
    if direction != 0:
        for row in rows:
            if (row["net_inflow"] > 0 and direction > 0) or (row["net_inflow"] < 0 and direction < 0):
                streak += 1
            else:
                break

    return {
        "date": latest["date"],
        "latest": latest["net_inflow"],
        "net_assets": latest["net_assets"],
        "recent_sum": sum(row["net_inflow"] for row in rows[:RECENT_DAYS]),
        "recent_days": min(RECENT_DAYS, len(rows)),
        "month_sum": sum(row["net_inflow"] for row in rows),
        "month_days": len(rows),
        "month_start": rows[-1]["date"],
        "streak": streak,
        "direction": direction,
    }


# ============================================================
# 5. 一次抓全部：某個幣抓不到就填 None；全部都抓不到才算失敗
# ============================================================

def fetch_etf_flows(symbols=SYMBOLS):
    """回傳例如 {"BTC": {...} 或 None, "ETH": {...} 或 None}"""
    api_key = _get_api_key()
    results = {}
    errors = []
    for symbol in symbols:
        try:
            results[symbol] = _summarize_rows(_get_history(symbol, api_key))
        except EtfFlowError as e:
            results[symbol] = None
            errors.append(f"{symbol} ETF：{e}")

    # 有部分沒抓到：印出來讓人知道，但其他的照用
    for message in errors:
        print(f"【注意】{message}")

    if all(value is None for value in results.values()):
        raise EtfFlowError(errors[0])
    return results


# ============================================================
# 6. 整理成文字：給 AI 看，也給人看
# ============================================================

def _yi(amount):
    """美元 → 億美元，一律標正負號，例如 190241618 → +1.90 億美元"""
    return f"{amount / 1e8:+,.2f} 億美元"


def format_etf_flows(results):
    """把 fetch_etf_flows() 的結果寫成幾行字。"""
    lines = ["美國現貨 ETF 資金流（資料來源：SoSoValue；正數是淨流入，負數是淨流出；只算美國交易日）："]
    for symbol, s in results.items():
        if s is None:
            lines.append(f"{symbol} 現貨 ETF：無資料")
            continue
        word = "流入" if s["direction"] > 0 else "流出"
        if s["direction"] != 0 and s["streak"] == 1:
            # 只有 1 天的話，「連續 1 天」很怪，改成說「轉為」
            streak_text = f"前一個交易日不是淨{word}，這天轉為淨{word}"
        elif s["direction"] != 0:
            streak_text = f"已連續 {s['streak']} 個交易日淨{word}"
        else:
            streak_text = "當天沒有流入也沒有流出"
        assets_text = "" if s["net_assets"] is None else f"，目前總資產 {s['net_assets'] / 1e8:,.0f} 億美元"
        lines.append(
            f"{symbol} 現貨 ETF：{s['date']} {_yi(s['latest'])}（{streak_text}）；"
            f"近 {s['recent_days']} 個交易日合計 {_yi(s['recent_sum'])}；"
            f"近 1 個月（{s['month_start']} 起 {s['month_days']} 個交易日）合計 {_yi(s['month_sum'])}"
            f"{assets_text}"
        )
    return "\n".join(lines)


# ============================================================
# 7. 程式入口：直接執行這個檔案時才會跑
# ============================================================

def main():
    try:
        results = fetch_etf_flows()
    except EtfFlowError as e:
        print(f"抓取 ETF 資金流失敗：{e}")
        return
    print()
    print(format_etf_flows(results))
    print()


if __name__ == "__main__":
    main()
