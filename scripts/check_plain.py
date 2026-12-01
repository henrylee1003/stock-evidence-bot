# Usage: python scripts/check_plain.py <run folder> [--simple]      check 7_plain.json
#        python scripts/check_plain.py <run folder> --text <file>   check a chat reply saved as text
# Description: Gate for everything a reader sees. Checks 7_plain.json (full:
#              written by ta-plain-writer; --simple: written by the host) or a
#              plain-text reply (--text, every stock reply): valid shape,
#              every number also appears in the data file (US: or in the
#              fundamentals analyst's output), no streak counted by the model,
#              the direction of a percentage matches the data, no news content,
#              source link or cause of a price move, and none of the wording banned
#              by the "Report rules" in AGENTS.md is used (advice, ratings, value
#              labels, which-side-is-stronger verdicts, price-level triggers,
#              forecasts, not-enough-evidence or cause-unknown wording,
#              placeholders, raw errors, hard phrases, local paths, a cyclical
#              warning in a US report). new_terms are checked too. --simple also
#              rejects Marks content. The full report also has length limits so
#              it stays readable on a phone. render_report_html.py calls check()
#              itself and refuses to write HTML when it fails.
# Input: Folder with 7_plain.json, stock.json (TW) or stock_us.json (US)
#        and, for a US stock, 1_fundamentals.md.
# Output: "OK" (exit 0), or "FAIL" plus one problem per line (exit 1).
# Dependencies: Python 3.9+ standard library only

import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from check_sides import side_problems  # noqa: E402

SECTION_IDS = ["market", "fundamentals", "sentiment", "bull", "bear",
               "research_manager", "trader", "risk_aggressive", "risk_conservative",
               "risk_neutral", "marks"]
SIMPLE_IDS = ["market", "fundamentals", "sentiment", "bull", "bear", "scenarios"]
SCRIPT_MADE = {"value": "the 5-year position is added by the script; remove this section",
               "evidence": "no section may say which side is stronger; remove it",
               "portfolio_manager": "the repeated summary was removed; keep only `marks`",
               "news": "stock analysis uses no media news; remove this section"}
DATA_JSON = ["stock.json", "stock_us.json"]
# The fixed reminder, only when it is a whole line.
DISCLAIMER = re.compile(r"(?m)^[^\S\n]*【提醒】這是整理好的(?:證據|資料)，不是投資建議。要不要買賣由你自己決定。[^\S\n]*$")
# Fixed lines of a chat reply that are not checked as text.
REPLY_LINES = [
    re.compile(r"白話詳細報告(?:（角色辯論和 Marks 檢查）)?：https://[!-~]+"),
    re.compile(r"網頁沒發布成功，報告檔在：out/reports/[^\\:*?\"<>|\s，。；]+\.html"),
    re.compile(r"這次沒有做出網頁報告。"),
]
FAILED_PARTS = {"三大法人", "融資融券", "本益比 5 年位置", "月營收", "每季獲利", "除權息", "最新財報", "52 週高低",
                "技術面", "基本面", "籌碼面", "多方", "空方", "研究經理", "情境", "情境分析師", "暫時派", "永久派",
                "分辨派", "Marks 檢查", "白話編輯", "技術分析師", "基本面分析師", "籌碼分析師", "多方研究員",
                "空方研究員", "看好的一方", "看壞的一方"}
FAILED_LINE = re.compile(r"這次少了：([^（）\n]+)（資料抓取失敗）")

# Full report only: keep it readable on a phone (characters, spaces not counted).
# Sized so that the full report of a Taiwan stock stays within 8 phone screens
# (375 x 812) before the glossary, with every role keeping its own card.
MAX_SECTION_CHARS = 120
MAX_TOTAL_CHARS = 850       # all role cards together, the Marks card not counted
MAX_MARKS_CHARS = 260
MAX_CARDS_PER_FIGURE = 3

# The rules below enforce the "Report rules" section of AGENTS.md (the one place
# where they are written for people and models). Each entry: (label, regex).
RULES = [
    ("buy/sell advice", re.compile(
        r"(建議|應該|應當|可以|可考慮|不妨|適合|值得|趁機|趁|最好|務必|不要|別急著|別再|該)\s*"
        r"(買進|賣出|買入|持有|續抱|買|賣|抱)")),
    ("buy/sell advice", re.compile(r"(買進|賣出|買入|持有)\s*(評等|建議|訊號|時機)|[買賣]點|[買賣]訊|分批")),
    ("buy/sell advice", re.compile(r"加碼|減碼|進場|出場|停損|停利|目標價|逢低|逢高|抄底|上車|續抱|出清|獲利了結|觀望|布局|佈局")),
    ("buy/sell advice", re.compile(
        r"(快|快點|趕快|趕緊|立刻|馬上|推薦|建議(你|您|先|大家|各位)?)\s*[「『]?(買|賣|買进|加|減)|買它|賣掉它|推薦|"
        r"強力買進|持有(這檔|這支|這張|這家|該檔|該股|本檔|它)|(繼續|長期|安心|放心|抱著)持有|持有(即可|就好|不動|觀察)")),
    ("rating or signal", re.compile(r"偏多|偏空|看多|看空(?!的)|評等|超買|超賣|多頭排列|空頭排列|黃金交叉|死亡交叉|止跌|偏貪婪|偏恐懼")),
    # 中性 only where it is used as a rating or a reading of a signal.
    ("rating or signal", re.compile(
        r"(評等|看法|展望|立場|態度|維持|轉為|轉趨|偏|呈現?|屬於?)\s*中性|"
        r"中性\s*(評等|看待|偏多|偏空|區間?|水準|位置|立場|觀點|看法|訊號|格局|以對)|"
        r"(技術面|籌碼面|基本面|RSI|MACD|指標|情緒|訊號)[^。，；\n]{0,8}中性")),
    ("value label", re.compile(r"偏貴|便宜|昂貴|很貴|太貴|不貴|低估|高估|划算|物超所值")),
    ("which side is stronger", re.compile(
        r"證據(比)?較(強|弱|多|少|扎實|有力)|[占佔]上風|(多方|空方|看好的一方|看壞的一方)[^。\n]{0,12}(較強|比較強|勝出|略勝|較有力)")),
    ("price level as a trigger", re.compile(
        r"(跌破|站上|站回|站穩|突破|守住|守不住|收復)[^。，；\n]{0,8}(MA\s*\d+|\d+\s*日均線|\d+\s*日平均|月線|季線|半年線|年線|均線|前高|前低|52\s*週)")),
    ("price level as a trigger", re.compile(
        r"(支撐|壓力)\s*(位|區|價|線|帶)|(均線|MA\s*\d+|關卡|高點|低點)[^。；\n]{0,10}(支撐|壓力)|(支撐|壓力)[^。；\n]{0,6}(\d|均線|MA)|"
        r"有支撐|有撐|獲得支撐|形成支撐|支撐力道|下檔支撐|上檔壓力|遇壓")),
    ("forecast wording", re.compile(
        r"常常會往回|往往會回|通常會回|遲早會|一定會(漲|跌)|即將(反彈|回升|下跌)|"
        r"預計會(漲|跌)|(預計|預期|預估|有望|可望|有機會|將會|勢必)[^。，；\n]{0,4}(漲到|跌到|上漲|下跌|反彈|回升|走高|走低|回檔)|"
        r"會漲到|會跌到|還會(再)?(漲|跌)|(股價|價格)(會|就會|將會?)(漲|跌|上漲|下跌)|看漲|看跌|後市(看好|看壞|可期)|"
        r"(股價|價格|走勢)[^。，；\n]{0,8}(將|可望|有望)[^。，；\n]{0,6}(漲|跌|反彈|回升|走高|走低)")),
    ("a fall presented as a good sign", re.compile(r"(下跌|大跌|減少|下降)(反而)?(是|算)好事|跌深|利空出盡|反彈機會|跌多了|籌碼(變)?乾淨|洗盤|甩轎")),
    ("not-enough-evidence wording", re.compile(
        r"資料不足|證據不足|無足夠證據|未證實|未經證實|還沒證實|沒有證實|未查證|未驗證|無法確認|無法驗證|無法判斷|"
        r"樣本(太)?小|樣本(太少|不足)|沒有已開啟|無法開啟|打不開|只看到(摘要|標題)|抓取失敗|沒抓到|沒有取得|未取得|"
        r"資料[^。，；\n]{0,6}看不出|資料(裡面?|中|上)?並?沒有|資料缺口|沒有跑成功|執行失敗|查不到|沒有資料")),
    # Why a price moved is never stated; saying that the cause is unknown or
    # unconfirmed is not allowed either.
    ("cause-unknown wording", re.compile(
        r"原因[^。，；\n]{0,6}(不明|未明|不清楚|不確定|未知|待查|待釐清|眾說紛紜)|"
        r"原因[^。，；\n]{0,4}(還|尚|仍|並|都)?(沒有?|未|不)\s*(被|獲|得到)?\s*(確認|證實|說明|公布|交代)|"
        r"(沒有?|未|並未)\s*(提出|說明|給出|交代|提到|解釋|指出)[^。；\n]{0,16}(原因|為什麼|下跌|上漲|大跌|大漲)|"
        r"(不知道|不清楚|說不出|找不到)[^。，；\n]{0,6}(原因|為什麼)|"
        r"(沒有?|未)(被)?[^。，；\n]{0,10}(確認|證實)的[^。，；\n]{0,6}原因")),
    ("placeholder", re.compile(
        r"\{\{|\}\}|(?<![A-Za-z])(TODO|TBD|FIXME|None|null|NaN|undefined|N/A)(?![A-Za-z])|<[^<>\n]{0,20}待補[^<>\n]{0,20}>|XXX")),
    ("raw error text", re.compile(
        r"Traceback|[A-Za-z]+(Error|Exception)(?![A-Za-z])|(?<![A-Za-z])(errno|stderr|stack trace)(?![A-Za-z])|"
        r"HTTP\s*[45]\d\d|status code|Errno|timed out|JSONDecode", re.I)),
    ("hard phrase", re.compile(r"百分之|墊高|結構性|尾部風險|基期|侵蝕|百分位")),
    ("holdings or P&L", re.compile(r"你的成本|你的持股|你持有|你買在|持股成本|損益|未實現|庫存")),
    ("dealer flows presented as the main point", re.compile(
        r"自營商[^。\n]{0,30}(最大|最主要|主要的|最強|最重)|(最大|最主要)[^。\n]{0,20}自營商")),
    ("local path or internal name", re.compile(
        r"\b[A-Za-z]:[\\/]|out[/\\](ta|reports)|scripts[/\\]|\.json|\.py\b|\.md\b|stock_us|tw_stock_data|7_plain")),
    # Moving-average and MACD values live in the data table; text says only above / below.
    ("MA / MACD value repeated from the data table (say only above or below, e.g. 低於四條均線)", re.compile(
        r"(MA\s*\d{1,3}(?!\d)|\d+\s*日均線|月線|季線|半年線|年線|MACD|訊號線|柱狀體)\s*"
        r"(的|是|為|在|約|=|:|：|（|\()?\s*[-−－+]?\d")),
    ("52-week position percentage (give only the 20-day return)", re.compile(
        r"(52\s*週|高點|低點)[^。\n]{0,40}?\d+(\.\d+)?\s*%\s*的?\s*位置")),
    # Stock analysis uses no media news: nothing is retold from the press.
    ("news content (stock analysis uses no media news; remove it)", re.compile(
        r"新聞|報導|(?<!多)媒體|外電|消息(指出|人士|來源|傳出)|市場傳出|傳聞")),
]
# 買進 / 買入 / 賣出 on their own read as advice; with a named actor they are a fact
# (外資買進, 公司賣出產品). Goods that were sold (已賣出, 沒賣出, 賣出去) are a fact too.
TRADE_WORD = re.compile(r"買進|買入|(?<!已)(?<!沒)(?<!未)(?<!都)(?<!全數)(?<!全部)(?<!沒有)(?<!已經)賣出(?!去)")
ACTOR = re.compile(r"(外資|投信|自營商?|法人|公司|董事會?|大股東|經理人|主力|散戶|基金|機構|客戶|廠商|"
                   r"投資人|有人|他們|券商|政府|央行|集團|[A-Za-z]{2,})[^。，；\n]{0,8}$")
US_CYCLE = re.compile(r"循環股|景氣循環|產業循環|循環性|週期性|盪鞦韆")
PRICE_CAUSE = re.compile(r"(下跌|上漲|大跌|大漲|重挫|急跌|急漲|漲|跌)\s*的?\s*(原因|主因|起因)|"
                         r"(原因|主因|起因)\s*(是|為|在於|：|:)|"
                         r"(股價|收盤|指數)[^。；\n]{0,14}(漲|跌)[^。；\n]{0,8}(是因為|因為|由於|起因於)")
# A price used as a trigger (scenarios must use checkable events, never price
# levels). Verbs of technical analysis count anywhere; plain verbs only inside
# an if-sentence. Sentences about earnings or revenue in 元 are not prices.
PRICE_VERB = re.compile(r"(跌破|站上|站回|站穩|突破|守住|守不住|收復)[^。，；\n]{0,12}?\d[\d,.]*\s*(元|美元|塊)")
PRICE_IF = re.compile(r"(如果|若|假如|一旦|只要|除非|等到|要是|萬一)[^。\n]{0,40}?"
                      r"(漲到|跌到|收在|回到|高於|低於|漲破|跌至|升至)[^。，；\n]{0,12}?\d[\d,.]*\s*(元|美元|塊)")
NOT_A_PRICE = re.compile(r"EPS|每股|每一股|營收|億|毛利|獲利|賺|股利|配息")
MARKS_RULE = ("Marks content in the simple report", re.compile(r"Marks|鐘擺|第二層思考|永久虧損"))

LABEL_NUMBERS = {14.0, 20.0, 30.0, 50.0, 52.0, 60.0, 70.0, 100.0, 120.0}  # RSI14, MA20, 52 週, 100% ...
DATE = re.compile(r"\d{4}-\d{1,2}-\d{1,2}|\d{1,2}\s*月\s*\d{1,2}\s*日|\b\d{1,2}/\d{1,2}\b|"
                  r"(?:19|20)\d{2}\s*(?:年|財年|Q[1-4])|Q[1-4]|第\s*\d\s*季")
URL = re.compile(r"https?://[!-~]+")
NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")
PCT = re.compile(r"([+\-−－]?)\s*(\d[\d,]*(?:\.\d+)?)\s*%")
# 「降到 18.3%」 names a level, not a change, so 到 / 至 are not accepted here.
UP = re.compile(r"(漲|升|增|多|成長)[了約近達為是\s]*$")
DOWN = re.compile(r"(跌|降|減|少|掉|衰退)[了約近達為是\s]*$")
SMALL_OK = 12  # small counts (2 輪, 3 個, 12 個角色) need no source
IF_WORD = re.compile(r"如果|假如|假設|若(?!干)|要是|一旦|只要|萬一|除非|當[^。，]{1,14}時")
CONDITION = re.compile(IF_WORD.pattern + "|是否|會不會|有沒有")
STREAK = re.compile(r"連(續)?\s*(\d+|[兩二三四五六七八九十]+|好?幾)\s*(個\s*月|個?\s*季)(?!合計|加總)|"
                    r"一季比一季|一個月比一個月")
PCT_FIELD = re.compile(r"pct|percent|yield")
# 漲跌 -8% / 增減 -3% carry no direction, so their sign stays.
DOUBLE_MINUS = re.compile(r"((?<![漲增升多])[跌降減少]|衰退)(了|約)?\s*[-−－](?=\d)")

# One way to write numbers and quarters in reader-facing text (see tidy()).
BARE_BIG = re.compile(r"(?<![\d,.A-Za-z])(\d{4,})(\.\d+)?(?![\d,]|\.\d)")
YEAR_UNIT = re.compile(r"\s*(元|美元|塊|張|股|億|萬|點|%|倍|人|家|件)")
QUARTER_ZH = re.compile(r"(?:((?:19|20)\d{2})\s*年\s*)?第\s*([1-4一二三四])\s*季度?")
ZH_DIGIT = {"一": "1", "二": "2", "三": "3", "四": "4"}


def tidy(text, code=""):
    """Reader-facing text in one consistent form: thousands separators on numbers
    of 1,000 or more (232409 -> 232,409, 1255.0 -> 1,255) and quarters as Q3 /
    2026 Q3 (第三季 -> Q3). Years, dates, URLs and the stock code are left alone."""
    protected = []

    def keep(m):
        protected.append(m.group(0))
        return f"\x00{len(protected) - 1}\x00"
    text = URL.sub(keep, str(text))
    text = re.sub(r"\d{4}\s*[-/]\s*\d{1,2}\s*[-/]\s*\d{1,2}|[（(]\s*\d{4,6}\s*[)）]", keep, text)  # dates, stock codes

    def quarter(m):
        q = "Q" + ZH_DIGIT.get(m.group(2), m.group(2))
        before = m.string[m.start() - 1] if m.start() else ""
        after = m.string[m.end()] if m.end() < len(m.string) else ""
        out = (f"{m.group(1)} " if m.group(1) else "") + q
        if before and re.match(r"[一-鿿A-Za-z0-9]", before):
            out = " " + out
        if after and re.match(r"[一-鿿A-Za-z0-9]", after):
            out += " "
        return out
    text = QUARTER_ZH.sub(quarter, text)

    def number(m):
        whole, frac = m.group(1), m.group(2) or ""
        rest = m.string[m.end():]
        if not frac and whole == str(code):
            return m.group(0)
        if not frac and len(whole) == 4 and 1900 <= int(whole) <= 2100 and not YEAR_UNIT.match(rest):
            return m.group(0)      # a year
        if frac and set(frac[1:]) == {"0"}:
            frac = ""
        return f"{int(whole):,}{frac}"
    text = BARE_BIG.sub(number, text)
    text = DOUBLE_MINUS.sub(lambda m: f"{m.group(1)}{m.group(2) or ''} ", text)   # 跌了 -8% -> 跌了 8%
    return re.sub(r"\x00(\d+)\x00", lambda m: protected[int(m.group(1))], text)


ZERO_WIDTH = re.compile("[\u200b-\u200f\u2060\ufeff]")


def readable(text):
    """The text as a reader sees it, without the fixed reminder line and links."""
    return URL.sub(" ", DISCLAIMER.sub(" ", ZERO_WIDTH.sub("", str(text))))


def numbers(text):
    """Return the numbers in text as floats (commas removed, sign ignored)."""
    out = []
    for m in NUM.findall(text):
        try:
            out.append(float(m.replace(",", "")))
        except ValueError:
            pass
    return out


def figures(text):
    """Numbers that are data (not dates, not small counts, not label numbers)."""
    text = readable(text)
    return {n for n in numbers(DATE.sub(" ", text))
            if not (n <= SMALL_OK and n == int(n)) and n not in LABEL_NUMBERS}


def json_values(node, vals, signed=None):
    """Collect numbers from JSON values only (keys like 'ma120' are ignored)."""
    if isinstance(node, dict):
        for k, v in node.items():
            if k != "fetched_at":      # a clock time is not data
                json_values(v, vals, signed)
    elif isinstance(node, list):
        for v in node:
            json_values(v, vals, signed)
    elif isinstance(node, bool):
        return
    elif isinstance(node, (int, float)):
        vals.add(abs(float(node)))
        if signed is not None:
            signed.add(float(node))
    elif isinstance(node, str):
        vals.update(numbers(node))


def read_text(folder, name):
    path = os.path.join(folder, name)
    if not os.path.exists(path):
        return ""
    with open(path, encoding="utf-8", errors="replace") as fh:
        return fh.read()


def load_sources(folder):
    """(known numbers, signed numbers from the data file, parsed data file).
    Numbers come from scripts and Longbridge tools only: the data file and, for a
    US stock, the fundamentals analyst (who reads the saved statements)."""
    trusted, signed, data = set(), set(), None
    for name in DATA_JSON:
        path = os.path.join(folder, name)
        if not os.path.exists(path):
            continue
        try:
            with open(path, encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, ValueError):
            continue
        json_values(data, trusted, signed)
    if not isinstance(data, dict):
        return set(), signed, None
    if (data.get("stock") or {}).get("market") == "us":
        report = read_text(folder, "1_fundamentals.md")
        trusted.update(numbers(report))
        # Quarterly percentages of a US stock exist only there; percents() reads this.
        data["fundamentals_pct"] = [float(m.group(2).replace(",", "")) for m in PCT.finditer(report)]
    return trusted, signed, data


def wording_problems(label, text, simple=False):
    """Banned wording in one piece of text (also used for glossary entries)."""
    text = readable(text)
    problems = []
    for name, pattern in RULES + ([MARKS_RULE] if simple else []):
        for m in pattern.finditer(text):
            problems.append(f"{label}: {name} 「{m.group(0)}」")
    for m in TRADE_WORD.finditer(text):
        if not ACTOR.search(text[max(0, m.start() - 14):m.start()]):
            problems.append(f"{label}: buy/sell advice 「{m.group(0)}」 (say who bought or sold, or leave it out)")
    for sentence in re.split(r"[。\n]", text):
        if NOT_A_PRICE.search(sentence):
            continue
        for pattern in (PRICE_VERB, PRICE_IF):
            for m in pattern.finditer(sentence):
                problems.append(f"{label}: price level as a trigger 「{m.group(0)}」")
    return problems


def context_problems(label, text, data):
    """US reports carry no cyclical warning; no report states why a price moved
    or carries a link (there are no news sources)."""
    problems = [f"{label}: link 「{m.group(0)}」; reports carry no source links, remove it"
                for m in URL.finditer(str(text))]
    text = readable(text)
    if (data.get("stock") or {}).get("market") == "us":
        for m in US_CYCLE.finditer(text):
            problems.append(f"{label}: cyclical wording in a US report 「{m.group(0)}」")
    for m in PRICE_CAUSE.finditer(text):
        problems.append(f"{label}: a cause of a price move is stated 「{m.group(0)}」; "
                        "say only what happened")
    return problems


def number_problems(label, text, known, signed, data):
    text = readable(text)
    problems = []
    # Direction of a percentage must match the data when the data has one sign only.
    for m in PCT.finditer(text):
        value = float(m.group(2).replace(",", ""))
        before = text[max(0, m.start() - 8):m.start()]
        claim = "-" if m.group(1) in ("-", "−", "－") else "+" if m.group(1) == "+" else None
        if claim is None:
            claim = "+" if UP.search(before) else "-" if DOWN.search(before) else None
        if claim and value:
            if claim == "+" and -value in signed and value not in signed:
                problems.append(f"{label}: {m.group(2)}% is written as a rise but the data says -{m.group(2)}")
            if claim == "-" and value in signed and -value not in signed:
                problems.append(f"{label}: {m.group(2)}% is written as a fall but the data says +{m.group(2)}")
    # Dates are not data values; a scenario may name a future date.
    for n in numbers(DATE.sub(" ", text)):
        if n <= SMALL_OK and n == int(n):
            continue
        if n not in known and n not in LABEL_NUMBERS:
            shown = int(n) if n == int(n) else n
            problems.append(f"{label}: number {shown} is not in the data file; copy a number from it or leave it out")
    # A scenario threshold must be a number of this stock, not an invented round one.
    allowed = percents(data)
    for sentence in re.split(r"[。\n]", text):
        if IF_WORD.search(sentence):
            for m in PCT.finditer(sentence):
                value = float(m.group(2).replace(",", ""))
                if value and value not in allowed:
                    problems.append(f"{label}: invented threshold {m.group(2)}%; use a number from the data file "
                                    "or say 比這次多 / 比這次少")
    return problems


def percents(node, key=""):
    """Every percentage in the data file (fields that hold one by name)."""
    if isinstance(node, dict):
        return set().union(*(percents(v, k) for k, v in node.items()))
    if isinstance(node, list):
        return set().union(*(percents(v, key) for v in node))
    if isinstance(node, (int, float)) and not isinstance(node, bool) and PCT_FIELD.search(key):
        return {abs(float(node))}
    return set()


def streak_problems(label, text):
    """A counted streak is a number the model made up. A future condition is fine."""
    return [f"{label}: 「{m.group(0)}」 is a count of your own; say the fact without a streak"
            for sentence in re.split(r"[。\n]", readable(text)) if not CONDITION.search(sentence)
            for m in STREAK.finditer(sentence)]


def leak_problems(label, text):
    """Placeholders, raw errors and internal names in any reader-facing text
    (render_report_html.py runs this on the whole finished page)."""
    return [f"{label}: {name} 「{m.group(0)}」" for name, pattern in RULES
            if name in ("placeholder", "raw error text", "local path or internal name")
            for m in pattern.finditer(str(text))]


def length(text):
    return len(re.sub(r"\s", "", str(text)))


def check(folder, simple=False):
    section_ids = SIMPLE_IDS if simple else SECTION_IDS
    try:
        with open(os.path.join(folder, "7_plain.json"), encoding="utf-8") as fh:
            plain = json.load(fh)
    except (OSError, ValueError) as e:
        return [f"cannot read 7_plain.json: {e}"]
    if not isinstance(plain, dict):
        return ["7_plain.json must be an object"]
    known, signed, data = load_sources(folder)
    if data is None:
        return ["no stock.json or stock_us.json in the run folder"]
    problems = []
    stock = data.get("stock", {})
    if stock.get("kind") != "stock":
        problems.append("this is not a company stock (ETF): no report, reply with the script's lines only")

    if not isinstance(plain.get("headline"), str) or not plain["headline"].strip():
        problems.append("headline is missing or empty")
    raw, new_terms = plain.get("sections", []), plain.get("new_terms", [])
    if not isinstance(raw, list) or not all(
            isinstance(s, dict) and isinstance(s.get("id"), str) and isinstance(s.get("text", ""), str) for s in raw):
        return problems + ["sections must be a list of {\"id\": text, \"text\": text}"]
    if not isinstance(new_terms, list):
        return problems + ["new_terms must be a list"]
    sections = {s["id"]: s.get("text", "") for s in raw}
    if len(sections) != len(raw):
        problems.append("the same section id appears twice")
    # A section without enough evidence is left out on purpose.
    if not any(str(sections.get(sid, "")).strip() for sid in section_ids):
        problems.append("no section has content")
    for sid in sections:
        if sid in SCRIPT_MADE:
            problems.append(f"section '{sid}': {SCRIPT_MADE[sid]}")
        elif sid not in section_ids:
            problems.append(f"unknown section '{sid}'")
    if stock.get("market") == "us" and str(sections.get("sentiment", "")).strip():
        problems.append("section 'sentiment': not used for US stocks; remove it")

    texts = [("headline", plain.get("headline", ""))] + [
        (f"section '{sid}'", sections.get(sid, "")) for sid in section_ids]
    for label, text in texts:
        problems += wording_problems(label, text, simple)
        problems += context_problems(label, text, data)
        problems += number_problems(label, text, known, signed, data)
        problems += side_problems(label, text, data)
        problems += streak_problems(label, text)
    if not simple:
        problems += density_problems(sections, section_ids)
    for t in new_terms:
        if not (isinstance(t, dict) and isinstance(t.get("term"), str) and t["term"]
                and isinstance(t.get("lede"), str) and t["lede"] and isinstance(t.get("how", []), list)):
            problems.append(f"bad new_terms entry: {t}")
            continue
        label = f"new_terms '{t['term']}'"
        for piece in [t["term"], t["lede"]] + [str(h) for h in t.get("how", [])]:
            problems += wording_problems(label, piece, simple)
            problems += context_problems(label, piece, data)
        # An explanation is general: it must not carry this report's numbers.
        if re.search(r"\d", " ".join([str(t["lede"])] + [str(h) for h in t.get("how", [])])):
            problems.append(f"{label}: explain the term in words only, with no numbers")
    return problems


def density_problems(sections, section_ids):
    """Full report only: short cards, no fact repeated card after card, and the
    Marks card does not repeat the 5-year block at the top."""
    problems = []
    seen = {}
    for sid in section_ids:
        text = str(sections.get(sid, ""))
        if not text.strip():
            continue
        limit = MAX_MARKS_CHARS if sid == "marks" else MAX_SECTION_CHARS
        if length(text) > limit:
            problems.append(f"section '{sid}': {length(text)} characters, the limit is {limit}; "
                            "delete repeated facts and numbers, keep the role's main point")
        for n in figures(text):
            seen.setdefault(n, []).append(sid)
    sizes = {sid: length(sections.get(sid, "")) for sid in section_ids if sid != "marks"}
    if sum(sizes.values()) > MAX_TOTAL_CHARS:
        longest = sorted(sizes, key=sizes.get, reverse=True)[:3]
        problems.append(f"the role cards together have {sum(sizes.values())} characters, the limit is {MAX_TOTAL_CHARS}; "
                        f"shorten the longest ones first ({', '.join(longest)}), every role keeps its card")
    for n, sids in sorted(seen.items()):
        if len(sids) > MAX_CARDS_PER_FIGURE:
            shown = int(n) if n == int(n) else n
            problems.append(f"number {shown} appears in {len(sids)} sections ({', '.join(sids)}); keep it in at most "
                            f"{MAX_CARDS_PER_FIGURE} and refer to the fact in words elsewhere")
    marks = str(sections.get("marks", ""))
    if re.search(r"價格\s*vs\.?\s*價值", marks):
        problems.append("section 'marks': the 價格 vs 價值 line repeats the 5-year block at the top; "
                        "the script adds a pointer itself, remove that line")
    return problems


def fixed_line(line):
    m = FAILED_LINE.fullmatch(line)
    if m:
        return all(part in FAILED_PARTS for part in m.group(1).split("、"))
    return any(p.fullmatch(line) for p in REPLY_LINES)


def check_text(folder, path):
    """Check a plain-text chat reply against the same rules."""
    if not os.path.exists(path):
        path = os.path.join(folder, path)
    try:
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
    except (OSError, ValueError) as e:
        return [f"cannot read text: {e}"]
    known, signed, data = load_sources(folder)
    if data is None:
        return ["no stock.json or stock_us.json in the run folder"]
    # Only whole fixed lines skip the checks.
    text = "\n".join(line for line in text.splitlines() if not fixed_line(line.strip()))
    problems = (wording_problems("reply", text) + context_problems("reply", text, data)
                + number_problems("reply", text, known, signed, data) + streak_problems("reply", text))
    first = next((line for line in text.splitlines() if line.strip()), "")
    if not first.startswith("【"):
        problems.append("reply: the first characters must be 【")
    problems += side_problems("reply", text, data)
    if "鐘擺" in text:
        problems.append("reply: say 市場情緒 in chat, not 鐘擺")
    code = (data.get("stock") or {}).get("id", "")
    for line in text.splitlines():
        fixed = tidy(line, code)
        if fixed != line:
            problems.append(f"reply: write numbers with thousands separators and quarters as Q1-Q4: 「{fixed.strip()}」")
    return problems


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    args = sys.argv[1:]
    if not args:
        raise SystemExit("usage: check_plain.py <run folder> [--simple] | <run folder> --text <file>")
    if "--text" in args:
        i = args.index("--text")
        if i + 1 >= len(args):
            raise SystemExit("--text needs a file")
        problems = check_text(args[0], args[i + 1])
    else:
        problems = check(args[0], "--simple" in args[1:])
    if problems:
        print("FAIL")
        print("\n".join(dict.fromkeys(problems)))
        sys.exit(1)
    print("OK")


if __name__ == "__main__":
    main()
