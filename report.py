"""
把推播訊息排版好（給 Telegram 用）

固定格式的部分（標題列、價格表、頭條連結、資料時間）都由這裡的程式排，不交給 AI：
格式每天一樣，數字也不會被 AI 抄錯。AI 只提供短期和長期判斷、重點、觀察重點和挑哪幾則頭條。

訊息用 Telegram 的 HTML 格式：價格表放在 <pre> 裡（等寬字，才會對齊），頭條做成可以點的連結。
所有文字放進去之前都會先「跳脫」（把 < > & 換成安全的寫法），避免標題裡的符號弄壞格式。
"""

import html
import re

# ============================================================
# 1. 小工具：數字格式
# ============================================================

def _price_text(price):
    """價格：1,000 以上寫整數，1 以上留 2 位小數，小於 1 留 4 位小數。沒資料寫「—」。"""
    if price is None:
        return "—"
    if price >= 1000:
        return f"{price:,.0f}"
    if price >= 1:
        return f"{price:,.2f}"
    return f"{price:.4f}"


def _change_text(change):
    """漲跌：留 1 位小數、標正負號，例如 -11.4%。沒資料寫「—」。"""
    if change is None:
        return "—"
    return f"{change:+.1f}%"


def _short_time(fetched_at):
    """2026-12-03 23:01:25 → 12/03 23:01"""
    try:
        date_part, time_part = fetched_at.split(" ")
        _, month, day = date_part.split("-")
        return f"{month}/{day} {time_part[:5]}"
    except (AttributeError, ValueError):
        return str(fetched_at)


def short_date(value):
    """2026-12-02（文字或日期都可以）→ 12/02"""
    text = str(value)
    if len(text) >= 10 and text[4] == "-" and text[7] == "-":
        return f"{text[5:7]}/{text[8:10]}"
    return text


# ============================================================
# 2. 排版：一段一段組起來
# ============================================================

def _price_table(prices):
    """
    第一行是欄位名稱，之後每個幣一行：代號、現價、24h、7d、30d 漲跌幅，放在 <pre> 裡讓它對齊。
    欄位名稱只用英文和數字：中文字在等寬字裡的寬度不一定剛好兩格，會對不齊。
    """
    rows = [f"{'':<4}{'USD':>8}{'24h':>8}{'7d':>8}{'30d':>8}"]
    for item in prices:
        rows.append(
            f"{item['symbol']:<4}"
            f"{_price_text(item.get('price_usd')):>8}"
            f"{_change_text(item.get('change_24h')):>8}"
            f"{_change_text(item.get('change_7d')):>8}"
            f"{_change_text(item.get('change_30d')):>8}"
        )
    return "<pre>" + html.escape("\n".join(rows)) + "</pre>"


def _long_table(history):
    """
    長期數字表：每個幣一行，90 天、180 天、一年漲跌，以及現價比 200 日均價高或低幾 %。
    history 是 fetch_history() 的結果，抓不到的幣不會出現。
    """
    rows = [f"{'':<4}{'90d':>8}{'180d':>8}{'1y':>8}{'200MA':>8}"]
    for symbol, item in history.items():
        changes = item["changes"]
        rows.append(
            f"{symbol:<4}"
            f"{_change_text(changes.get(90)):>8}"
            f"{_change_text(changes.get(180)):>8}"
            f"{_change_text(changes.get(365)):>8}"
            f"{_change_text(item.get('vs_ma')):>8}"
        )
    return "<pre>" + html.escape("\n".join(rows)) + "</pre>"


def _headline_lines(result, news):
    """
    AI 挑的頭條（編號 + 中文翻譯）→ 用編號找回原本的來源和連結，做成可以點的連結。
    新聞清單裡每則是 (時間, 來源, 原標題, 連結)，編號從 1 開始。
    """
    if not news:
        return []
    headlines = news["headlines"]
    lines = []
    for pick in result.get("headlines", []):
        number = pick["id"]
        if not 1 <= number <= len(headlines):
            continue
        _, source, _, link = headlines[number - 1]
        title = html.escape(pick["zh"])
        if link:
            title = f'<a href="{html.escape(link, quote=True)}">{title}</a>'
        lines.append(f"・{title}（{html.escape(source)}）")
    return lines


def build_report(fetched_at, prices, result, news=None, data_times=None, source_notes=None, history=None):
    """
    組出整則推播訊息（Telegram HTML 格式）。
    fetched_at：價格的時間；prices：fetch_prices() 的清單（沒有 7d、30d 的欄位就顯示「—」）
    result：summarize() 回傳的判斷和重點；news：fetch_news() 的結果（沒抓到就是 None）
    data_times：各項資料的日期，例如 {"ETF": "12/02", "殖利率": "12/01"}
    source_notes：資料來源規定要標的文字，例如恐慌指數的來源
    history：fetch_history() 的一年價格長期數字（沒抓到就是 None，就不顯示長期表）
    """
    trends = [result["trend"]]
    if result.get("long_trend"):
        trends.append(result["long_trend"])
    parts = [
        f"<b>【幣價快報】{html.escape(_short_time(fetched_at))}｜{html.escape('｜'.join(trends))}</b>",
        "",
        "📉 現價（美元）與漲跌幅",
        _price_table(prices),
    ]
    if history:
        parts += ["📈 長期漲跌幅（200MA＝現價比 200 日均價）", _long_table(history)]
    parts += [
        "",
        "🔑 重點",
    ]
    parts += [f"・{html.escape(point)}" for point in result["points"]]

    if result.get("watch"):
        parts += ["", "👀 觀察"]
        parts += [f"・{html.escape(point)}" for point in result["watch"]]

    headline_lines = _headline_lines(result, news)
    if headline_lines:
        parts += ["", "📰 頭條"]
        parts += headline_lines

    # 資料時間：標題列已經有時間，這裡只標「跟今天不同天」的資料（例如 ETF、殖利率會晚 1～2 天）
    today = _short_time(fetched_at).split(" ")[0]
    older = [f"{name} {value}" for name, value in (data_times or {}).items() if value and value != today]
    parts.append("")
    if older:
        parts.append(html.escape(f"＊{'、'.join(older)} 是美國最近交易日的資料"))
    parts.append("AI 整理，僅供數據參考，非投資建議")
    parts += [html.escape(note) for note in source_notes or []]
    return "\n".join(parts)


def plain_text(report_html):
    """把 HTML 格式的訊息變回純文字（拿掉 <b>、<pre>、<a> 這些標籤），給終端機印或備用。"""
    text = re.sub(r"<[^>]+>", "", report_html)
    return html.unescape(text)
