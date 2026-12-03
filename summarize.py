"""
用 AI 寫幣價重點摘要（功能 3）

執行方式：
    1. 先執行 python save_prices.py，把最新價格存進資料庫
    2. 再執行 python summarize.py
需要套件：pip install openai python-dotenv
需要金鑰：在這個資料夾的 .env 檔案寫一行 OPENAI_API_KEY=你的金鑰
"""

import os
import sqlite3
from pathlib import Path

# 這兩個是要另外安裝的套件；沒裝的話，印出中文提醒就好，不要跳出英文錯誤
try:
    import openai
    from dotenv import load_dotenv
except ImportError:
    print("缺少需要的套件，請先執行：pip install openai python-dotenv")
    raise SystemExit(1)

# ============================================================
# 1. 設定區
# ============================================================

# 這個程式所在的資料夾（資料庫和 .env 都放在這裡）
PROJECT_DIR = Path(__file__).parent

# 資料庫位置：跟 save_prices.py 存的是同一個檔案
DB_PATH = PROJECT_DIR / "prices.db"

# 使用的 AI 模型（OpenAI 的 GPT）
MODEL = "gpt-6.2-sol"

# AI 最多能用多少字數額度（token）。包含它「想」的部分，所以留寬一點，
# 避免摘要寫到一半被切斷
MAX_OUTPUT_TOKENS = 4000

# 給 AI 的工作說明：要它做什麼、不要做什麼
SYSTEM_PROMPT = """你是加密貨幣市場的整理助手。
使用者會給你一批幣價資料，請用繁體中文寫 3 到 5 點重點摘要。
規則：
- 只根據提供的數字描述，例如哪個幣漲跌最多、整體是漲還是跌
- 不要猜測原因，不要預測未來走勢
- 不要給任何買賣或投資建議
- 每點一行，以「・」開頭，語氣簡潔，不要加標題或結語"""


# ============================================================
# 2. 自訂錯誤：失敗時用這個，裡面放看得懂的中文訊息
# ============================================================

class SummaryError(Exception):
    """寫摘要失敗時丟出的錯誤，訊息是給人看的中文。"""


# ============================================================
# 3. 讀資料庫：拿出最新一批價格
# ============================================================

def load_latest_prices(db_path=DB_PATH):
    """
    從資料庫讀出「最新一批」價格（時間最新的那一批）。
    回傳兩個東西：(那一批的時間, 價格清單)
    """
    # 先確認檔案存在；不存在就不要打開，否則會自動建立一個空的資料庫
    if not Path(db_path).exists():
        raise SummaryError("找不到資料庫 prices.db，請先執行：python save_prices.py")

    conn = None
    try:
        conn = sqlite3.connect(db_path)
        # 找出最新的時間，再把那個時間的所有幣拿出來
        rows = conn.execute(
            """
            SELECT fetched_at, symbol, price_usd, change_24h
            FROM prices
            WHERE fetched_at = (SELECT MAX(fetched_at) FROM prices)
            ORDER BY id
            """
        ).fetchall()
    except sqlite3.Error as e:
        raise SummaryError(f"讀取資料庫時發生問題（{e}），請先執行：python save_prices.py")
    finally:
        if conn is not None:
            conn.close()

    if not rows:
        raise SummaryError("資料庫裡還沒有價格資料，請先執行：python save_prices.py")

    fetched_at = rows[0][0]
    prices = [
        {"symbol": symbol, "price_usd": price, "change_24h": change}
        for _, symbol, price, change in rows
    ]
    return fetched_at, prices


# ============================================================
# 4. 整理成文字：把價格寫成 AI 看得懂的幾行字
# ============================================================

def build_prompt(fetched_at, prices):
    """把價格清單變成一段文字，交給 AI。"""
    lines = [f"資料時間：{fetched_at}（台灣時間）", ""]
    for item in prices:
        if item["change_24h"] is None:
            change_text = "無資料"
        else:
            change_text = f"{item['change_24h']:+.2f}%"
        lines.append(f"{item['symbol']}：價格 {item['price_usd']} 美元，24 小時漲跌 {change_text}")
    return "\n".join(lines)


# ============================================================
# 5. 請 AI 寫摘要
# ============================================================

def _find_refusal(response):
    """檢查 AI 的回覆裡有沒有「拒絕回答」；有的話回傳拒絕的原因，沒有就回傳 None。"""
    for item in response.output:
        if item.type != "message":
            continue
        for part in item.content:
            if part.type == "refusal":
                return part.refusal
    return None


def summarize(fetched_at, prices):
    """把價格交給 GPT，拿回一段繁體中文摘要。"""
    # 從 .env 讀出金鑰（金鑰只放在 .env，不寫在程式裡）
    load_dotenv(PROJECT_DIR / ".env")
    if not os.getenv("OPENAI_API_KEY"):
        raise SummaryError(
            "找不到 API 金鑰。請在專案資料夾建立 .env 檔案，寫一行：OPENAI_API_KEY=你的金鑰"
        )

    client = openai.OpenAI()

    # 呼叫 AI，並把各種失敗翻成中文
    try:
        response = client.responses.create(
            model=MODEL,
            instructions=SYSTEM_PROMPT,
            input=build_prompt(fetched_at, prices),
            max_output_tokens=MAX_OUTPUT_TOKENS,
        )
    except openai.AuthenticationError:
        raise SummaryError("API 金鑰不正確（狀態碼 401），請檢查 .env 裡的金鑰有沒有貼錯。")
    except openai.PermissionDeniedError:
        raise SummaryError("這把金鑰沒有使用權限（狀態碼 403），請到 OpenAI 官網確認帳號狀態。")
    except openai.RateLimitError:
        raise SummaryError("請求太頻繁或額度用完了（狀態碼 429），請稍後再試，或到官網確認餘額。")
    except openai.APIStatusError as e:
        if e.status_code >= 500:
            raise SummaryError(f"AI 服務暫時出問題（狀態碼 {e.status_code}），請稍後再試。")
        raise SummaryError(f"AI 服務回傳錯誤（狀態碼 {e.status_code}）：{e.message}")
    except openai.APIConnectionError:
        raise SummaryError("無法連線到 AI 服務，請檢查網路是否正常。")

    # AI 拒絕回答
    refusal = _find_refusal(response)
    if refusal:
        raise SummaryError(f"AI 拒絕產生摘要：{refusal}")

    # 字數額度用完、摘要沒寫完
    if response.status == "incomplete":
        raise SummaryError("AI 的摘要沒有寫完（字數額度不夠），請把 MAX_OUTPUT_TOKENS 調大再試。")

    # output_text 會把回覆裡所有文字接起來
    text = response.output_text.strip()
    if not text:
        raise SummaryError("AI 沒有產生摘要（回傳內容是空的），請稍後再試。")
    return text


# ============================================================
# 6. 程式入口：讀資料庫 → 請 AI 寫摘要 → 印出來
# ============================================================

def main():
    try:
        fetched_at, prices = load_latest_prices()
        summary = summarize(fetched_at, prices)
    except SummaryError as e:
        print(f"產生摘要失敗：{e}")
        return

    print()
    print(f"【幣價重點摘要】資料時間：{fetched_at}")
    print("-" * 36)
    print(summary)
    print("-" * 36)
    print(f"由 AI（{MODEL}）整理，僅描述數字，不構成投資建議。")
    print()


if __name__ == "__main__":
    main()
