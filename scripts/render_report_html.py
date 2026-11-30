# Usage: python scripts/render_report_html.py <run folder> <output.html | auto> [--simple]
#        e.g. python scripts/render_report_html.py out/ta/2303_20261121-150000 auto --simple
#        "auto" saves to out/reports/<code>_<name>/<closing date>_<kind>.html
# Description: Build the beginner-friendly HTML report for a full TradingAgents
#              run (with a Marks section), or with --simple for a simple analysis
#              (no Marks section). It first runs the same checks as
#              check_plain.py and writes nothing when they fail. Numbers, the
#              資料時間 line and the 5-year position card come straight from the
#              data file; the role texts come from 7_plain.json. The report has
#              no news section and no news links. Jargon terms from
#              data/glossary.json (and the writer's new_terms) become tappable /
#              hoverable explanations; a term is tappable only the first time it
#              appears in a card.
#              Rendering the same run again replaces that run's file, so one
#              run leaves one final report.
# Input: Folder with 7_plain.json and stock.json (TW) or stock_us.json (US).
#        Never reads holdings.
# Output: One self-contained HTML file (inline CSS/JS, no external requests);
#         prints the saved path, the 資料時間 line and the title. On a failed
#         check prints "FAIL" plus the problems and exits 1.
# Dependencies: Python 3.9+ standard library only

import html
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import check_plain

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GLOSSARY = os.path.join(ROOT, "data", "glossary.json")
PATH_MARKER = "report_path.txt"

GROUPS = [
    ("分析師團隊：每個人各看一個面向", [
        ("market", "技術分析師（看股價走勢）"),
        ("fundamentals", "基本面分析師（看公司賺不賺錢）"),
        ("sentiment", "籌碼分析師（看誰在買、誰在賣）"),
    ]),
    ("多空辯論：一個找理由看好，一個找理由看壞", [
        ("bull", "多方研究員（看好的一方）"),
        ("bear", "空方研究員（看壞的一方）"),
    ]),
    ("整理雙方的說法，再想接下來可以觀察什麼", [
        ("research_manager", "研究經理（整理雙方各看什麼）"),
        ("trader", "情境分析師（如果發生什麼，代表什麼）"),
    ]),
    ("永久虧損檢查：跌下去，錢還回得來嗎", [
        ("risk_aggressive", "暫時派（為什麼可能只是暫時）"),
        ("risk_conservative", "永久派（最壞會怎樣）"),
        ("risk_neutral", "分辨派（怎麼看出差別）"),
    ]),
    ("Marks 檢查：用《投資最重要的事》的問題再看一次", [
        ("marks", "Marks 檢查"),
    ]),
]
VALUE_HEADING = "現在的價格，在過去 5 年排在哪裡"
SIMPLE_GROUPS = [
    ("從幾個面向看", [
        ("market", "技術面（看股價走勢）"),
        ("fundamentals", "基本面（看公司賺不賺錢）"),
        ("sentiment", "籌碼面（看誰在買、誰在賣）"),
    ]),
    ("看好和看壞的理由", [
        ("bull", "多方（看好的一方）"),
        ("bear", "空方（看壞的一方）"),
    ]),
    ("接下來可以觀察什麼", [
        ("scenarios", "如果發生什麼，代表什麼"),
    ]),
]


def load_json(path, default=None):
    if not os.path.exists(path):
        return default
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


class Terms:
    """Wrap known jargon in tappable spans and remember which terms were used."""

    def __init__(self, glossary, new_terms):
        self.entries = {}
        alias_map = {}
        for e in glossary:
            self.entries[e["id"]] = {"term": e["term"], "en": e.get("en", ""), "lede": e["lede"],
                                     "how": e.get("how", []), "temp": False}
            for a in e.get("aliases", []) + [e["term"]]:
                alias_map.setdefault(a, e["id"])
        for i, t in enumerate(new_terms or []):
            if t.get("term") in alias_map:
                continue  # the fixed glossary wins
            tid = f"tmp{i}"
            self.entries[tid] = {"term": t["term"], "en": "", "lede": t.get("lede", ""),
                                 "how": t.get("how", []), "temp": True}
            alias_map[t["term"]] = tid
        self.alias_map = alias_map
        # Longest alias first so 「三大法人」 wins over 「法人」.
        parts = sorted(alias_map, key=len, reverse=True)
        self.pattern = re.compile("|".join(re.escape(html.escape(p)) for p in parts)) if parts else None
        self.unescaped = {html.escape(a): a for a in alias_map}
        self.used = []
        self.in_card = set()

    def new_card(self):
        """Start a new card: each term is tappable only the first time in a card."""
        self.in_card = set()

    def mark(self, text):
        """Escape text and wrap each known term the first time it appears in the card."""
        esc = html.escape(str(text))
        if not self.pattern:
            return esc

        def repl(m):
            tid = self.alias_map[self.unescaped[m.group(0)]]
            if tid in self.in_card:
                return m.group(0)
            self.in_card.add(tid)
            if tid not in self.used:
                self.used.append(tid)
            tip = html.escape(self.entries[tid]["lede"], quote=True)
            return f'<span class="t" data-g="{tid}" data-tip="{tip}" tabindex="0">{m.group(0)}</span>'
        return self.pattern.sub(repl, esc)

    def payload(self):
        return {tid: self.entries[tid] for tid in self.used}


def fmt(v, signed=False):
    if isinstance(v, (int, float)):
        if isinstance(v, float) and v == int(v) and abs(v) >= 1000:
            v = int(v)
        return f"{v:+,}" if signed else f"{v:,}"
    return html.escape(str(v))


def quarter(quarter_end):
    """2026-09-30 -> 2026 Q3, the same wording as the 資料時間 line."""
    m = re.match(r"(\d{4})-(\d{2})", str(quarter_end))
    return f"{m.group(1)} Q{(int(m.group(2)) - 1) // 3 + 1}" if m else fmt(quarter_end)


def have(*values):
    return all(v is not None for v in values)


def table(terms, headers, rows):
    terms.new_card()
    head = "".join(f"<th>{terms.mark(h)}</th>" for h in headers)
    body = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
    return f'<div class="tw"><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>'


def kv_table(terms, pairs):
    """Label/value rows; a row whose value is None is not shown at all."""
    terms.new_card()
    rows = "".join(f"<tr><th>{terms.mark(k)}</th><td>{v}</td></tr>" for k, v in pairs if v is not None)
    return f'<div class="tw"><table class="kv"><tbody>{rows}</tbody></table></div>' if rows else ""


def block(title, body, small=""):
    if not body:
        return ""
    small = f" <small>{html.escape(small)}</small>" if small else ""
    return f"<h3>{title}{small}</h3>{body}"


def price_rows(p, us):
    volume, avg = (p.get("volume"), p.get("avg_volume_20d")) if us else (p.get("volume_lots"), p.get("avg_volume_20d_lots"))
    unit = "股" if us else "張"
    close = fmt(p["close"])
    if have(p.get("change"), p.get("pct")):
        close += f"（{fmt(p['change'], True)}，{fmt(p['pct'], True)}%）"
    rows = [("收盤價", close),
            ("成交量", f"{fmt(volume)} {unit}" + (f"（20 日均量 {fmt(avg)} {unit}）" if have(avg) else ""))]
    for m in (5, 20, 60, 120):
        if have(p.get(f"ma{m}")):
            rows.append((f"MA{m}", fmt(p[f"ma{m}"])))
    if have(p.get("rsi14")):
        rows.append(("RSI14", fmt(p["rsi14"])))
    if have(p.get("macd"), p.get("macd_signal"), p.get("macd_hist")):
        rows.append(("MACD / 訊號線 / MACD 柱狀體",
                     f"{fmt(p['macd'])} / {fmt(p['macd_signal'])} / {fmt(p['macd_hist'])}"))
    if have(p.get("high_52w"), p.get("low_52w")):
        rows.append(("52 週高點 / 52 週低點", f"{fmt(p['high_52w'])} / {fmt(p['low_52w'])}"))
    if have(p.get("return_20d_pct")):
        rows.append(("20 日報酬", f"{fmt(p['return_20d_pct'], True)}%"))
    return rows


def valuation_rows(v):
    rows = []
    if have(v.get("PER")):
        rows.append(("本益比", fmt(v["PER"])))
        if have(v.get("PER_percentile_5y"), v.get("PER_range_5y")):
            lo, hi = v["PER_range_5y"]
            rows.append(("本益比在過去 5 年排", f"{v['PER_percentile_5y']}%（最小 {fmt(lo)}、最大 {fmt(hi)}）"))
    if have(v.get("PBR")):
        rows.append(("股價淨值比", fmt(v["PBR"])))
        # The PBR position is the one that matters when there is no PER (a loss).
        if not have(v.get("PER")) and have(v.get("PBR_percentile_5y"), v.get("PBR_range_5y")):
            lo, hi = v["PBR_range_5y"]
            rows.append(("股價淨值比在過去 5 年排", f"{v['PBR_percentile_5y']}%（最小 {fmt(lo)}、最大 {fmt(hi)}）"))
    if have(v.get("dividend_yield")):
        rows.append(("殖利率", f"{fmt(v['dividend_yield'])}%"))
    return rows


def data_tables(terms, d):
    """Key data. Only what exists is shown; nothing is printed for a missing value."""
    us = d["stock"].get("market") == "us"
    out = [block("股價與技術指標", kv_table(terms, price_rows(d["price"], us)))]
    inst = d.get("institutional")
    if inst:
        rows = [[fmt(x["date"]), fmt(x["foreign"], True), fmt(x["trust"], True), fmt(x["dealer"], True)]
                for x in inst["last_5_days"]]
        for label, key in (("近 5 日合計", "sum_5d"), ("近 20 日合計", "sum_20d")):
            if inst.get(key):
                rows.append([label] + [fmt(inst[key][k], True) for k in ("foreign", "trust", "dealer")])
        out.append(block("三大法人買賣超（單位：張）", table(terms, ["日期", "外資", "投信", "自營商"], rows)))
    m = d.get("margin")
    if m:
        def balance(now, change):
            return fmt(now) + (f"（5 日 {fmt(change, True)}）" if have(change) else "")
        out.append(block("融資融券（單位：張）", kv_table(terms, [
            ("融資餘額", balance(m["margin_balance"], m.get("margin_change_5d"))),
            ("融券餘額", balance(m["short_balance"], m.get("short_change_5d")))])))
    if d.get("valuation"):
        out.append(block("估值", kv_table(terms, valuation_rows(d["valuation"]))))
    r = d.get("revenue")
    if r:
        def pct(x):
            return f"{fmt(x, True)}%" if have(x) else ""
        rows = [[fmt(x["month"]), fmt(x["revenue_100m"]), pct(x["mom_pct"]), pct(x["yoy_pct"])] for x in r["months"]]
        out.append(block("月營收（單位：億元）", table(terms, ["月份", "月營收", "月增率", "年增率"], rows),
                         f"最新 {r['latest_month']}"))
    e = d.get("eps")
    if e and e.get("quarters"):
        out.append(block("每季 EPS（元）", table(terms, ["季度", "EPS"],
                                               [[quarter(q["quarter_end"]), fmt(q["eps"])] for q in e["quarters"]])))
    earn = d.get("earnings")
    if earn:
        rows = [(i["label"], f"{fmt(i['value'])} {html.escape(i['unit'])}"
                 + (f"（比前一年 {fmt(i['yoy_pct'], True)}%）" if have(i.get("yoy_pct")) else ""))
                for i in earn["items"]]
        out.append(block("最新財報", kv_table(terms, rows), earn["period"]))
    return "\n".join(x for x in out if x)


CSS = """
:root{color-scheme:dark;--bg:#18181a;--fg:#ececea;--mute:#a3a39e;--line:#33333a;--card:#222226;--acc:#8fb3ff;--accbg:#26324a;--warn:#f0b35a}
a{color:var(--acc)}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:16px/1.75 -apple-system,BlinkMacSystemFont,"PingFang TC","Noto Sans TC","Microsoft JhengHei",sans-serif}
main{max-width:760px;margin:0 auto;padding:24px 18px 80px}
h1{font-size:1.5rem;line-height:1.35;margin:0 0 4px}h2{font-size:1.15rem;margin:36px 0 10px;padding-top:14px;border-top:1px solid var(--line)}
h3{font-size:1rem;margin:22px 0 8px}h3 small{font-weight:400;color:var(--mute);font-size:.8rem;margin-left:6px}
.sub{color:var(--mute);font-size:.9rem;margin:0 0 18px}.sub b{color:var(--fg);font-weight:500}
.box{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px 16px;margin:12px 0}
.label{color:var(--mute);font-size:.85rem;display:block}
.role{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:12px 16px;margin:10px 0}
.role h4{margin:0 0 6px;font-size:.98rem}.role p{margin:0 0 8px}
.t{color:var(--acc);border-bottom:1px dashed var(--acc);cursor:help;outline:none}
.t:focus-visible{background:var(--accbg)}
html:not(.js) .t{position:relative}
html:not(.js) .t:hover::after,html:not(.js) .t:focus::after{content:attr(data-tip);position:absolute;left:0;top:100%;z-index:9;width:max-content;max-width:260px;white-space:normal;background:var(--card);color:var(--fg);border:1px solid var(--line);border-radius:8px;padding:8px 10px;font-size:.88rem;line-height:1.5;font-weight:400;text-align:left}
.tw{overflow-x:auto}table{border-collapse:collapse;width:100%;line-height:1.5;font-size:.92rem;font-variant-numeric:tabular-nums}
th,td{border-bottom:1px solid var(--line);padding:6px 8px;text-align:right;white-space:nowrap}
th:first-child,td:first-child{text-align:left}table.kv th{text-align:left;font-weight:500;color:var(--mute);white-space:normal}table.kv td{white-space:normal;overflow-wrap:anywhere}
@media (max-width:420px){th,td{padding:6px 5px}}
ul.src{padding-left:18px;word-break:break-all}
.g{border-bottom:1px solid var(--line);padding:10px 0}.g b{font-size:1rem}.g .en{color:var(--mute);font-size:.85rem;margin-left:6px}
.g p{margin:4px 0}.g ul{margin:4px 0;padding-left:20px}.tmp{font-size:.75rem;color:var(--warn);border:1px solid var(--warn);border-radius:4px;padding:0 4px;margin-left:6px}
#pop{position:fixed;z-index:9;display:none;max-width:340px;background:var(--card);color:var(--fg);border:1px solid var(--line);border-radius:12px;box-shadow:0 8px 28px rgba(0,0,0,.18);padding:12px 14px;font-size:.92rem;line-height:1.6}
#pop h5{margin:0 0 4px;font-size:1rem}#pop .en{color:var(--mute);font-size:.8rem;margin-left:6px}#pop p{margin:0 0 6px}#pop ul{margin:0;padding-left:18px}
#pop .x{position:absolute;top:6px;right:10px;border:0;background:none;color:var(--mute);font-size:1.2rem;cursor:pointer}
@media (max-width:600px){#pop{left:8px!important;right:8px;bottom:8px;top:auto!important;max-width:none}}
footer{color:var(--mute);font-size:.85rem;margin-top:40px}
"""

JS = """
(function(){
document.documentElement.classList.add('js');
var G=JSON.parse(document.getElementById('gl').textContent),pop=document.getElementById('pop'),cur=null,hideT=null;
function esc(s){return String(s).replace(/[&<>"]/g,function(c){return{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]})}
function show(el){var e=G[el.dataset.g];if(!e)return;clearTimeout(hideT);cur=el;
 pop.innerHTML='<button class="x" aria-label="關閉">×</button><h5>'+esc(e.term)+(e.en?'<span class="en">'+esc(e.en)+'</span>':'')+'</h5><p>'+esc(e.lede)+'</p>'+
 (e.how&&e.how.length?'<ul>'+e.how.map(function(h){return'<li>'+esc(h)+'</li>'}).join('')+'</ul>':'')+(e.temp?'<p class="tmp" style="display:inline-block;margin-top:6px">AI 臨時解釋</p>':'');
 pop.style.display='block';
 if(window.innerWidth>600){var r=el.getBoundingClientRect(),w=pop.offsetWidth,h=pop.offsetHeight,x=Math.min(Math.max(8,r.left),window.innerWidth-w-8),y=r.bottom+8;
  if(y+h>window.innerHeight-8)y=Math.max(8,r.top-h-8);pop.style.left=x+'px';pop.style.top=y+'px';}}
function hide(){pop.style.display='none';cur=null}
var hover=window.matchMedia('(hover:hover) and (pointer:fine)').matches;
document.addEventListener('click',function(ev){var t=ev.target.closest('.t');
 if(t){ev.preventDefault();if(cur===t&&!hover)hide();else show(t);return}
 if(ev.target.closest('.x')||!ev.target.closest('#pop'))hide();});
document.addEventListener('keydown',function(ev){if(ev.key==='Escape')hide();
 if(ev.key==='Enter'&&document.activeElement.classList.contains('t'))show(document.activeElement)});
if(hover){document.addEventListener('mouseover',function(ev){var t=ev.target.closest('.t');if(t)show(t);else if(ev.target.closest('#pop'))clearTimeout(hideT)});
 document.addEventListener('mouseout',function(ev){if(ev.target.closest('.t')||ev.target.closest('#pop')){clearTimeout(hideT);hideT=setTimeout(hide,250)}});}
window.addEventListener('scroll',function(){if(window.innerWidth>600)hide()},{passive:true});
})();
"""


class CheckFailed(Exception):
    def __init__(self, problems):
        super().__init__("check failed")
        self.problems = problems


def build(folder, simple=False):
    # The same gate as check_plain.py: no HTML unless the text passes.
    problems = check_plain.check(folder, simple)
    if problems:
        raise CheckFailed(problems)
    plain = load_json(os.path.join(folder, "7_plain.json"))
    data = load_json(os.path.join(folder, "stock.json")) or load_json(os.path.join(folder, "stock_us.json"))
    terms = Terms(load_json(GLOSSARY, []), plain.get("new_terms"))
    stock, text = data["stock"], data.get("text", {})
    us = stock.get("market") == "us"
    name, code, date = stock.get("name") or "", stock["id"], data["as_of"]
    title = " ".join(x for x in (name, code) if x)
    # One way to write numbers and quarters in everything the writer supplied.
    sections = {s["id"]: check_plain.tidy(s.get("text", ""), code) for s in plain.get("sections", [])}
    data_time = text.get("data_time", "")

    parts = []
    value_lines = list(text.get("value") or []) + list(text.get("cyclical") or [])
    if value_lines:
        terms.new_card()
        paras = "".join(f"<p>{terms.mark(p)}</p>" for p in value_lines)
        parts.append(f"<h2>{VALUE_HEADING}</h2>"
                     f'<div class="role"><h4>5 年位置</h4>{paras}</div>')
    for group_title, roles in (SIMPLE_GROUPS if simple else GROUPS):
        cards = []
        for sid, label in roles:
            lines = [p for p in str(sections.get(sid, "")).split("\n") if p.strip()]
            terms.new_card()
            paras = "".join(f"<p>{terms.mark(p)}</p>" for p in lines)
            if sid == "marks" and lines and value_lines:
                # The first Marks question is answered by the block at the top; point to it, do not repeat it.
                paras = f"<p>價格 vs 價值：看最上面的「{VALUE_HEADING}」。</p>" + paras
            if paras:  # no evidence, no card
                cards.append(f'<div class="role"><h4>{html.escape(label)}</h4>{paras}</div>')
        if cards:
            parts.append(f"<h2>{html.escape(group_title)}</h2>")
            parts.extend(cards)

    fetched = str(data.get("fetched_at", ""))[:16].replace("T", " ")
    base_src = (f"股價、本益比、財報：Longbridge（抓取時間 {fetched}）" if us
                else f"股價、法人、融資融券、本益比、營收、財報：FinMind（抓取時間 {fetched}）")
    src_items = [f"<li>{html.escape(base_src)}</li>"]

    terms.new_card()
    headline = terms.mark(check_plain.tidy(plain.get("headline", ""), code))
    kind = "簡單分析" if simple else "完整分析"
    top = f'<div class="box"><span class="label">一句話重點</span><p>{headline}</p></div>'
    foot = "【提醒】這是整理好的證據，不是投資建議。要不要買賣由你自己決定。"
    data_block = data_tables(terms, data)  # marks terms in table labels too
    gl = terms.payload()
    for tid, e in gl.items():   # explanations are reader-facing text too
        bad = [p for piece in [e["term"], e["lede"]] + list(e["how"])
               for p in check_plain.wording_problems(f"glossary '{e['term']}'", piece)]
        if bad:
            raise CheckFailed(bad)
    gl_items = "".join(
        f'<div class="g" id="g-{tid}"><b>{html.escape(e["term"])}</b><span class="en">{html.escape(e["en"])}</span>'
        f'{"<span class=tmp>AI 臨時解釋</span>" if e["temp"] else ""}<p>{html.escape(e["lede"])}</p>'
        + ("<ul>" + "".join(f"<li>{html.escape(h)}</li>" for h in e["how"]) + "</ul>" if e["how"] else "")
        + "</div>" for tid, e in gl.items())
    gl_json = json.dumps(gl, ensure_ascii=False).replace("</", "<\\/")

    page = f"""<!DOCTYPE html>
<html lang="zh-Hant"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(title)} {kind} {html.escape(date)}</title>
<style>{CSS}</style></head><body><main>
<h1>{html.escape(title)}｜{kind}</h1>
<p class="sub"><b>資料時間：{html.escape(data_time)}</b><br>藍色虛線的詞可以點（電腦上滑鼠移過去）看解釋</p>
{top}
{''.join(parts)}
<h2>關鍵數據</h2>
{data_block}
<h2>資料來源</h2>
<ul class="src">{''.join(src_items)}</ul>
<h2>名詞表</h2>
{gl_items or '<p>（這份報告沒有用到名詞表裡的詞）</p>'}
<footer>{foot}</footer>
</main><div id="pop" role="dialog"></div>
<script type="application/json" id="gl">{gl_json}</script>
<script>{JS}</script>
</body></html>
"""
    # Last gate: nothing unfinished or internal may reach the reader, whoever wrote it.
    visible = re.sub(r"<(style|script)\b.*?</\1>", " ", page, flags=re.S)
    visible = html.unescape(re.sub(r"<[^>]+>", " ", visible))
    leaks = check_plain.leak_problems("page", visible)
    if leaks:
        raise CheckFailed(leaks)
    return page, {"code": code, "name": name, "date": date, "kind": kind, "title": title,
                  "data_time": data_time}


def safe_name(value):
    return re.sub(r'[<>:"/\\|?*\s]+', "_", str(value)).strip("_")


def report_path(folder, meta):
    """out/reports/<code>_<name>/<date>_<kind>.html. The same run always writes the
    same file; a different run never overwrites an older report."""
    marker = os.path.join(folder, PATH_MARKER)
    stem = f'{safe_name(meta["date"])}_{meta["kind"]}'
    if os.path.exists(marker):
        with open(marker, encoding="utf-8") as fh:
            previous = fh.read().strip()
        if os.path.basename(previous).startswith(stem):
            return os.path.normpath(os.path.join(ROOT, previous))
    code, name = safe_name(meta["code"]), safe_name(meta["name"])
    out_dir = os.path.join(ROOT, "out", "reports", f"{code}_{name}" if name and name != code else code)
    os.makedirs(out_dir, exist_ok=True)
    path, n = os.path.join(out_dir, stem + ".html"), 2
    while os.path.exists(path):
        path, n = os.path.join(out_dir, f"{stem}_{n}.html"), n + 1
    path = os.path.normpath(path)
    with open(marker, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(os.path.relpath(path, ROOT).replace(os.sep, "/"))
    return path


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) < 3:
        raise SystemExit("usage: render_report_html.py <run folder> <output.html | auto> [--simple]")
    folder = sys.argv[1]
    try:
        page, meta = build(folder, "--simple" in sys.argv[3:])
    except CheckFailed as e:
        print("FAIL")
        print("\n".join(dict.fromkeys(e.problems)))
        sys.exit(1)
    target = report_path(folder, meta) if sys.argv[2] == "auto" else sys.argv[2]
    with open(target, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(page)
    shown = os.path.relpath(target, ROOT).replace(os.sep, "/") if sys.argv[2] == "auto" else target
    print(f"wrote {shown} ({len(page):,} bytes)")
    print(f"資料時間：{meta['data_time']}")
    print(f"標題：{meta['title']} {meta['kind']} {meta['date']}")


if __name__ == "__main__":
    main()
