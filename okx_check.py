"""
【暫時的測試檔】確認 GitHub 的雲端電腦連不連得到 OKX
測完就會刪掉，不是正式功能。

執行方式：python okx_check.py
需要套件：pip install requests

只讀公開資料，不用金鑰、不推播、不花錢。
OKX 全部都通 → 結束碼 0（GitHub 顯示綠色勾勾）
OKX 有任何一個不通 → 結束碼 1（GitHub 顯示紅色叉叉）
另外順便測備案來源 Hyperliquid，它的結果只印出來，不影響勾勾或叉叉。
"""

import sys

import requests

# 正式功能會用到的 4 個幣
COINS = ["BTC", "ETH", "BNB", "SUI"]

OKX = "https://www.okx.com"

# 要測的 OKX 網址：(說明, 網址路徑, 參數)
# 跟正式功能會用的完全一樣：資金費率歷史、未平倉量統計
CHECKS = []
for coin in COINS:
    CHECKS.append((
        f"{coin} 資金費率",
        "/api/v5/public/funding-rate-history",
        {"instId": f"{coin}-USDT-SWAP", "limit": 100},
    ))
    CHECKS.append((
        f"{coin} 未平倉量",
        "/api/v5/rubik/stat/contracts/open-interest-volume",
        {"ccy": coin, "period": "1D"},
    ))

TIMEOUT_SECONDS = 15


def check_okx(label, path, params):
    """測一個 OKX 網址，回傳 (通不通, 說明文字)。"""
    try:
        response = requests.get(OKX + path, params=params, timeout=TIMEOUT_SECONDS)
    except requests.exceptions.Timeout:
        return False, f"逾時（超過 {TIMEOUT_SECONDS} 秒沒回應）"
    except requests.exceptions.RequestException as e:
        return False, f"連不上（{type(e).__name__}）"

    if response.status_code != 200:
        # 451 或 403 通常代表「這個地區被擋」
        return False, f"狀態碼 {response.status_code}，回應開頭：{response.text[:120]!r}"

    try:
        body = response.json()
    except ValueError:
        return False, f"狀態碼 200，但內容不是正常資料：{response.text[:120]!r}"

    # OKX 自己還有一個 code，"0" 才是成功
    if body.get("code") != "0":
        return False, f"OKX 回傳錯誤 code={body.get('code')}，訊息：{body.get('msg')}"

    count = len(body.get("data") or [])
    if count == 0:
        return False, "連得到，但沒有資料（0 筆）"
    return True, f"拿到 {count} 筆"


def check_hyperliquid():
    """測備案來源 Hyperliquid（一次就能拿到所有幣的資金費率和未平倉量）。"""
    try:
        response = requests.post(
            "https://api.hyperliquid.xyz/info",
            json={"type": "metaAndAssetCtxs"},
            timeout=TIMEOUT_SECONDS,
        )
    except requests.exceptions.RequestException as e:
        return f"不通：連不上（{type(e).__name__}）"
    if response.status_code != 200:
        return f"不通：狀態碼 {response.status_code}"
    try:
        meta, contexts = response.json()
        names = [asset["name"] for asset in meta["universe"]]
    except (ValueError, KeyError, TypeError):
        return "不通：內容格式看不懂"
    found = [coin for coin in COINS if coin in names]
    return f"通：有 {len(names)} 個幣，其中找得到 {', '.join(found) or '（都沒有）'}"


def main():
    print("=== OKX 連線測試 ===")
    all_ok = True
    for label, path, params in CHECKS:
        ok, detail = check_okx(label, path, params)
        all_ok = all_ok and ok
        print(f"{'通  ' if ok else '不通'}  {label}：{detail}")

    print()
    print("=== 備案：Hyperliquid 連線測試（不影響結果）===")
    print(check_hyperliquid())

    print()
    if all_ok:
        print("【結果】OKX 全部都通，可以用 OKX 做資金費率和未平倉量。")
    else:
        print("【結果】OKX 有不通的項目，看上面哪幾行寫「不通」。")
        sys.exit(1)


if __name__ == "__main__":
    main()
