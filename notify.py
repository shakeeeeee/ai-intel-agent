"""
把 AI 寫的幣價摘要推播到 Telegram（功能 4）

執行方式：
    1. 先執行 python save_prices.py，把最新價格存進資料庫
    2. 再執行 python notify.py
需要套件：pip install requests openai python-dotenv
需要在 .env 加上：
    TELEGRAM_BOT_TOKEN=機器人金鑰（向 Telegram 的 @BotFather 申請）
    TELEGRAM_CHAT_ID=聊天室編號（不知道的話，先不填，執行本程式會幫你查）
"""

import os

import requests
from dotenv import load_dotenv

# 沿用功能 3 寫好的：讀最新價格、請 AI 寫摘要
from summarize import PROJECT_DIR, SummaryError, load_latest_prices, summarize

# ============================================================
# 1. 設定區
# ============================================================

# Telegram 機器人的網址格式：{token} 換成機器人金鑰，{method} 換成要做的動作
TELEGRAM_API = "https://api.telegram.org/bot{token}/{method}"

# 最多等幾秒，超過就放棄，避免程式卡住
TIMEOUT_SECONDS = 10


# ============================================================
# 2. 自訂錯誤：推播失敗時用這個，裡面放看得懂的中文訊息
# ============================================================

class NotifyError(Exception):
    """推播失敗時丟出的錯誤，訊息是給人看的中文。"""


# ============================================================
# 3. 跟 Telegram 溝通：送出請求，並把各種失敗翻成中文
# ============================================================

def call_telegram(token, method, payload=None):
    """
    呼叫 Telegram 機器人的某個動作（例如傳訊息），成功就回傳 Telegram 給的結果。

    注意：網址裡有機器人金鑰，所以錯誤訊息裡絕不印出網址，避免金鑰外流。
    """
    url = TELEGRAM_API.format(token=token, method=method)

    try:
        response = requests.post(url, json=payload or {}, timeout=TIMEOUT_SECONDS)
    except requests.exceptions.Timeout:
        raise NotifyError(f"連線到 Telegram 逾時（超過 {TIMEOUT_SECONDS} 秒沒回應），請稍後再試。")
    except requests.exceptions.ConnectionError:
        raise NotifyError("無法連線到 Telegram，請檢查網路是否正常。")
    except requests.exceptions.RequestException:
        raise NotifyError("連線到 Telegram 時發生問題，請稍後再試。")

    # Telegram 回傳的內容裡，description 是它說明錯誤原因的文字（英文）
    try:
        data = response.json()
    except ValueError:
        data = {}
    reason = data.get("description", "")

    # 檢查狀態碼：200 代表成功，其他都算失敗
    status = response.status_code
    if status in (401, 404):
        raise NotifyError("機器人金鑰不正確，請檢查 .env 裡的 TELEGRAM_BOT_TOKEN 有沒有貼錯。")
    if status == 400 and "chat not found" in reason:
        raise NotifyError(
            "找不到聊天室。請確認 TELEGRAM_CHAT_ID 正確，而且你有先傳過訊息給機器人。"
        )
    if status == 403:
        raise NotifyError("機器人沒辦法傳訊息給你（狀態碼 403），可能是你封鎖了它，請到 Telegram 解除封鎖。")
    if status == 429:
        wait = data.get("parameters", {}).get("retry_after", "幾")
        raise NotifyError(f"傳送太頻繁了（狀態碼 429），請等 {wait} 秒後再試。")
    if status >= 500:
        raise NotifyError(f"Telegram 服務暫時出問題（狀態碼 {status}），請稍後再試。")
    if status != 200 or not data.get("ok"):
        raise NotifyError(f"Telegram 回傳錯誤（狀態碼 {status}）：{reason or '沒有說明'}")

    return data.get("result")


# ============================================================
# 4. 幫你查聊天室編號（第一次設定時用）
# ============================================================

def find_chat_ids(token):
    """
    看看最近有誰傳訊息給機器人，把那些聊天室的編號和名字找出來。
    回傳清單，例如 [(123456789, "小明")]
    """
    updates = call_telegram(token, "getUpdates")
    found = {}
    for update in updates or []:
        chat = (update.get("message") or {}).get("chat")
        if chat:
            name = chat.get("first_name") or chat.get("title") or chat.get("username") or "（沒有名字）"
            found[chat["id"]] = name
    return list(found.items())


# ============================================================
# 5. 組訊息、傳訊息
# ============================================================

def build_message(fetched_at, summary):
    """把摘要排成要傳到手機的訊息。"""
    return (
        f"【幣價重點摘要】{fetched_at}\n"
        f"\n"
        f"{summary}\n"
        f"\n"
        f"由 AI 整理，僅為數據分析，不構成投資建議。"
    )


def send_message(token, chat_id, text):
    """透過機器人，把一段文字傳到指定的聊天室。"""
    call_telegram(token, "sendMessage", {"chat_id": chat_id, "text": text})


# ============================================================
# 6. 程式入口：檢查設定 → 讀價格、寫摘要 → 推播
# ============================================================

def main():
    # 從 .env 讀出設定（金鑰只放在 .env，不寫在程式裡）
    load_dotenv(PROJECT_DIR / ".env")
    token = os.getenv("TELEGRAM_BOT_TOKEN")
    chat_id = os.getenv("TELEGRAM_CHAT_ID")

    # 第一步：檢查機器人金鑰。先檢查 Telegram 設定，沒設好就不呼叫 AI，免得白花錢
    if not token:
        print("找不到機器人金鑰。請在 Telegram 找 @BotFather 傳 /newbot 建立機器人，")
        print("再把它給的金鑰寫進 .env：TELEGRAM_BOT_TOKEN=機器人金鑰")
        return

    # 第二步：還沒有聊天室編號的話，幫你查出來，然後先結束
    if not chat_id:
        try:
            chats = find_chat_ids(token)
        except NotifyError as e:
            print(f"查詢聊天室編號失敗：{e}")
            return
        if not chats:
            print("還找不到聊天室編號。請先打開你的機器人，傳一句話給它（例如 hi），再執行一次。")
            return
        print("找到以下聊天室，請把你自己的那個編號寫進 .env：")
        for found_id, name in chats:
            print(f"  TELEGRAM_CHAT_ID={found_id}    （{name}）")
        return

    # 第三步：讀最新價格、請 AI 寫摘要
    try:
        fetched_at, prices = load_latest_prices()
        summary = summarize(fetched_at, prices)
    except SummaryError as e:
        print(f"產生摘要失敗：{e}")
        print("這次沒有推播。")
        return

    # 第四步：推播到 Telegram
    message = build_message(fetched_at, summary)
    try:
        send_message(token, chat_id, message)
    except NotifyError as e:
        print(f"推播失敗：{e}")
        print("以下是這次的摘要，沒有傳出去：")
        print(message)
        return

    print("已推播到 Telegram，內容如下：")
    print()
    print(message)


if __name__ == "__main__":
    main()
