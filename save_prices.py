"""
把幣價存進 SQLite 資料庫（功能 2）

執行方式：python save_prices.py
需要套件：pip install requests（sqlite3 是 Python 內建的，不用另外安裝）

每執行一次，就把這次抓到的價格「新增」一批進資料庫，舊資料不會被覆蓋。
"""

import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

# 沿用功能 1 寫好的抓價格和印表格，不重寫一次
from fetch_prices import PriceFetchError, fetch_prices, print_prices

# ============================================================
# 1. 設定區
# ============================================================

# 資料庫檔案的位置：跟這個程式放在同一個資料夾，檔名 prices.db
# （不管你從哪個資料夾執行，都會存到同一個地方）
DB_PATH = Path(__file__).parent / "prices.db"

# 台灣時間（比國際標準時間快 8 小時）
TAIWAN_TIME = timezone(timedelta(hours=8))


# ============================================================
# 2. 自訂錯誤：存資料庫失敗時用這個，裡面放看得懂的中文訊息
# ============================================================

class PriceSaveError(Exception):
    """存價格失敗時丟出的錯誤，訊息是給人看的中文。"""


# ============================================================
# 3. 建立資料表：第一次執行時建立，之後已經有了就跳過
# ============================================================

def create_table(conn):
    """如果資料庫裡還沒有 prices 這張表，就建立一張。"""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS prices (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,  -- 流水號，自動編號
            fetched_at  TEXT    NOT NULL,                   -- 抓到價格的時間（台灣時間）
            symbol      TEXT    NOT NULL,                   -- 幣種，例如 BTC
            price_usd   REAL    NOT NULL,                   -- 美元價格
            change_24h  REAL,                               -- 24 小時漲跌幅（%），可能沒有
            source      TEXT    NOT NULL                    -- 資料來源，例如 CoinGecko
        )
        """
    )


# ============================================================
# 4. 存資料：把一批價格寫進資料庫
# ============================================================

def save_prices(prices, db_path=DB_PATH):
    """
    把 fetch_prices() 回傳的清單存進資料庫。
    回傳兩個數字：(這次存了幾筆, 資料庫目前總共幾筆)

    同一批的幣都用同一個時間，之後比較「每天的價格」比較方便。
    """
    # 這一批的時間，例如 2026-12-03 09:00:00
    fetched_at = datetime.now(TAIWAN_TIME).strftime("%Y-%m-%d %H:%M:%S")

    # 挑出有價格的幣；沒有價格的就略過，並告訴使用者
    rows = []
    for item in prices:
        if item["price_usd"] is None:
            print(f"略過 {item['symbol']}：沒有價格資料")
            continue
        rows.append((
            fetched_at,
            item["symbol"],
            item["price_usd"],
            item["change_24h"],
            item["source"],
        ))

    conn = None
    try:
        # 打開資料庫（檔案不存在就自動建立一個新的）
        conn = sqlite3.connect(db_path)

        # 「with conn」的意思：裡面的動作全部成功才真的存進去；
        # 中途出錯就全部取消，不會只存一半
        with conn:
            create_table(conn)
            conn.executemany(
                "INSERT INTO prices (fetched_at, symbol, price_usd, change_24h, source) "
                "VALUES (?, ?, ?, ?, ?)",
                rows,
            )

        # 算一下資料庫現在總共有幾筆，方便確認有沒有存進去
        total = conn.execute("SELECT COUNT(*) FROM prices").fetchone()[0]

    except sqlite3.Error as e:
        # 例如：檔案被別的程式鎖住、沒有寫入權限、硬碟滿了
        raise PriceSaveError(f"存進資料庫時發生問題（{e}），這一批一筆都沒有存進去。")
    finally:
        # 不管成功或失敗，最後都把資料庫關起來
        if conn is not None:
            conn.close()

    return len(rows), total


# ============================================================
# 5. 程式入口：抓價格 → 存資料庫 → 印出結果
# ============================================================

def main():
    # 第一步：抓價格。失敗就印出原因並結束，資料庫完全不會被動到
    try:
        prices = fetch_prices()
    except PriceFetchError as e:
        print(f"抓取幣價失敗：{e}")
        print("這次沒有存任何資料。")
        return

    # 第二步：存進資料庫
    try:
        saved, total = save_prices(prices)
    except PriceSaveError as e:
        print(f"儲存失敗：{e}")
        return

    # 第三步：印出這次的價格，以及存了幾筆
    print_prices(prices)
    print(f"已存入 {saved} 筆，資料庫目前共有 {total} 筆。")
    print(f"資料庫位置：{DB_PATH}")


if __name__ == "__main__":
    main()
