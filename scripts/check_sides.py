# Usage: imported by check_plain.py
# Description: Check which side of its moving averages the close is on, and which
#              side of its signal line MACD is on, wherever a text says so. These
#              sentences carry no number, so the number check cannot see them.
#              MACD has one allowed wording (the one in the data file's trend
#              line); averages must be named, so that every claim can be checked.
# Input: a piece of text and the data file (stock.json / stock_us.json)
# Output: a list of problems (empty when every statement matches the data)
# Dependencies: Python 3.9+ standard library only

import re
import unicodedata

SPANS = ("5", "20", "60", "120")
ABOVE, BELOW = "上面|上方|之上|以上", "下面|下方|之下|以下"
# A condition ends the part of a sentence that states facts.
CONDITION = re.compile(r"如果|假如|假設|假使|若(?!干)|要是|一旦|只要|萬一|除非|是否|會不會|有沒有|能不能|能否|"
                       r"(?<!相)當(?![天日時月季年中])(?=[^,，‖]{0,6}(?:收盤|股價|MACD|均線))|等(?=收盤|股價|MACD)|情境")
EXPLAINS = re.compile(r"的話|的意思")
PAST = re.compile(r"昨|先前|之前|前一天|前一個交易日|日前")
NEGATION = re.compile(r"未|還沒|尚沒|沒(?=有?[高低在站])|無法|不再|不曾|不在|不[高低大小]於|並非|不是")
NOT_PRICE = re.compile(r"成交|均量|量能|買超|賣超|淨賣|淨買|融資|融券|報酬|漲幅|跌幅|RSI|最高價|最低價|高點|低點|區間|大盤|指數")
PRICE = re.compile(r"收盤|股價|價格|現價")
DAY = r"(?<!\d)(5|20|60|120)\s*[日天]"
ONE_MA = re.compile(r"MA\s*(5|20|60|120)(?!\d)|" + DAY
                    + r"(?=\s*(?:[、和與及/]\s*\d+\s*[日天]\s*)*(?:的)?(?:移動)?(?:均(?!量)|平均|線))")
NAMED_MA = {"半年線": "120", "月線": "20", "季線": "60"}
ALL_MA = re.compile(r"(四條|4\s*條|所有|全部|各條)(的)?(移動)?(平)?均(價)?線")
VAGUE_MA = re.compile(r"均線|週線|其他[一二三兩\d]條|另外[一二三兩\d]條|其餘|最短的一條")
# 「高於 X」, 「比 X 高」, 「在 X 上面」
RELATION = re.compile(
    rf"(?P<verb>高於|大於|低於|小於)(?P<a>(?:(?!高於|大於|低於|小於).)*)|"
    rf"比(?P<b>[^比]*?)(?:都|還|也|要|更|來得|較)*(?P<adj>高|大|低|小)|"
    rf"(?:在|位於|處於|到)(?P<c>[^在]*?)(?:的|都|還|也)*(?P<place>{ABOVE}|{BELOW})(?P<more>(?:、[^、]*?(?:{ABOVE}|{BELOW}))*)")
MACD_SIDE = re.compile(r"MACD(?:也|還|仍|都|目前|現在)*在訊號線(?P<place>上面|下面)")
HISTOGRAM = re.compile(r"柱狀體(?:\([^)]*\))?(?:目前|現在)?(?:是|為|還是|仍是|仍為|呈|轉)?(?P<sign>正(?!在|好|常)|負)")
# A list mark before a new subject separates two facts.
NEW_FACT = re.compile(r"‖|(?<!\d),|,(?!\d{3}(?!\d))|(?=並且|而且|不過|同時|(?<![並而])且|而(?!且)|但|並(?![且非未]))|、(?=[^、,，]{0,4}(?:收盤|股價|外資|投信|自營商|融資|融券|成交|RSI|MACD|營收|EPS))")


def normal(text):
    """One way to write the things compared here."""
    # A full-width comma always separates; a half-width one may be inside a number.
    t = unicodedata.normalize("NFKC", str(text).replace("，", "‖")).replace("信號線", "訊號線")
    t = re.sub(r"macd", "MACD", t, flags=re.I)
    t = re.sub(r"(?<![\dA-Za-z])(5|20|60|120)\s*MA(?![A-Za-z])", r"MA\1", t)
    for zh, n in (("一百二十日", "120 日"), ("六十日", "60 日"), ("二十日", "20 日"), ("五日", "5 日")):
        t = t.replace(zh, n)
    while True:         # 5/20/60 日均線 -> 5 日、20 日、60 日均線
        new = re.sub(r"(?<!\d)(5|20|60)\s*[/、]\s*(?=(?:20|60|120)\s*日)", r"\1 日、", t)
        new = re.sub(r"(?<!\d)(5|20)\s*[/、]\s*(?=(?:20|60)\s*[/、]\s*(?:60|120)\s*日)", r"\1 日、", new)
        if new == t:
            return t
        t = new


def averages(text):
    """The moving averages named in a piece of text."""
    if ALL_MA.search(text) or re.search(r"MA\s*5\s*(到|至|~|-)\s*MA\s*120", text):
        return set(SPANS)
    found = {m.group(1) or m.group(2) for m in ONE_MA.finditer(text)}
    for name, span in NAMED_MA.items():
        if re.search(rf"(?<![半\d]){name}" if name == "季線" or name == "月線" else name, text):
            found.add(span)
    return found


def is_up(match):
    if match.group("verb"):
        return match.group("verb") in ("高於", "大於")
    if match.group("adj"):
        return match.group("adj") in ("高", "大")
    return re.fullmatch(ABOVE, match.group("place")) is not None


def facts(sentence):
    """The clauses of one sentence that state a fact about this report's day."""
    m = CONDITION.search(sentence)
    clauses = NEW_FACT.split(sentence[:m.start()] if m else sentence)
    skip = set()
    for i, clause in enumerate(clauses):
        if EXPLAINS.search(clause) or PAST.search(clause):
            skip.add(i)
    return [c for i, c in enumerate(clauses) if i not in skip]


def side_problems(label, text, data):
    price = data.get("price") or {}
    close, macd, signal = price.get("close"), price.get("macd"), price.get("macd_signal")
    problems = []

    def report(clause, why):
        problems.append(f"{label}: 「{clause.replace('‖', '，').strip()}」 {why}; copy the words of text.trend in the data file")

    def wrong(clause, said_up, left, right):
        if left is None or right is None or (left > right if said_up else left < right):
            return False
        report(clause, "does not match the data")
        return True

    def price_claim(clause, said_up, target, negated=False):
        spans = averages(target)
        if not spans and VAGUE_MA.search(target):
            report(clause, "does not name the averages (MA5 ...)")
        if spans and negated:
            report(clause, "must be said without a negation")
            return
        for span in sorted(spans, key=int):
            if wrong(clause, said_up, close, price.get("ma" + span)):
                break

    for sentence in re.split(r"[。;；\n]", normal(text)):
        subject = None      # carried over the commas of one sentence
        for clause in facts(sentence):
            h = HISTOGRAM.search(clause)
            if h:
                wrong(clause, h.group("sign") == "正", macd, signal)
            if "訊號線" in clause or ("MACD" in clause and "訊號線" in sentence):
                plain = re.sub(r"\s", "", clause)
                exact = MACD_SIDE.search(plain)
                if exact and NEGATION.search(plain):
                    report(clause, "must be said without a negation")
                elif exact:
                    wrong(clause, exact.group("place") == "上面", macd, signal)
                plain = plain.replace(exact.group(0), "") if exact else plain
                if re.search(r"訊號線|MACD", plain) and re.search(rf"{ABOVE}|{BELOW}|訊號線[上下]|[高低大小]於|[高低]$", plain):
                    report(clause, "must use the fixed MACD wording")
                subject = "macd"
                if not PRICE.search(clause):
                    continue
            elif "MACD" in clause and not PRICE.search(clause):
                subject = "macd"
                continue
            if NOT_PRICE.search(clause) and not PRICE.search(clause) and not averages(clause):
                subject = "other"
            elif PRICE.search(clause) and not NOT_PRICE.search(clause) and "訊號線" not in clause:
                subject = "price"
            previous = 0
            for m in RELATION.finditer(clause):
                own, previous = clause[previous:m.start()], m.end()
                target = m.group("a") or m.group("b") or m.group("c") or ""
                if "訊號線" in target or "MACD" in own:
                    continue
                negated = NEGATION.search(own + m.group(0)) is not None
                if PRICE.search(target) and not PRICE.search(own):     # 四條均線都在股價上面
                    if averages(own) or VAGUE_MA.search(own):
                        price_claim(clause, not is_up(m), own, negated)
                    continue
                if (averages(own) or VAGUE_MA.search(own)) and not PRICE.search(own):
                    continue        # one average against another
                if NOT_PRICE.search(own) and not PRICE.search(own):
                    subject = "other"
                    continue
                noise = NOT_PRICE.search(target)
                if noise:           # 「低於 MA5、外資賣超」 keeps the MA5 part; 「20 日高點」 is no average
                    target = target[:noise.start()]
                if PRICE.search(own):
                    subject = "price"
                # An average is named, so it is about the close, whatever the subject is called.
                named = re.search(r"MA\s*(5|20|60|120)(?!\d)", target)
                if subject == "price" or named or (
                        subject != "other" and (averages(target) or VAGUE_MA.search(target))):
                    price_claim(clause, is_up(m), target, negated)
                else:
                    continue
                for part in re.finditer(rf"、([^、]*?)(?:的|都|還|也)*({ABOVE}|{BELOW})", m.group("more") or ""):
                    price_claim(clause, re.fullmatch(ABOVE, part.group(2)) is not None, part.group(1))
    return list(dict.fromkeys(problems))
