# Usage: python scripts/tw_stock_data.py <stock id or name> [--run]   e.g. 2303 / 聯電
#        --run: create a new run folder out/ta/<id>_<YYYYMMDD-HHMMSS>, write
#               stock.json into it and print a short summary (run folder,
#               closing date, fixed report sentences). Nothing is created when
#               the stock does not exist or no data could be fetched.
# Description: Collect objective data for one Taiwan stock from FinMind: price +
#              technicals, institutional flows, margin, valuation, monthly
#              revenue, quarterly EPS. Every daily number is aligned to ONE
#              closing date (`as_of`): the latest date on which all daily data
#              exists. The script also decides the rules that must not depend on
#              the model: 5-year position wording, cyclical block, ETF path,
#              distorted indicators, and the fixed report sentences in `text`.
#              The id/name lookup uses TWSE/TPEx official lists.
# Input: A TWSE/TPEx stock id or its Chinese short name.
# Output: JSON on stdout (or stock.json in the run folder with --run). A field
#         that cannot be computed honestly is null. `failed` lists only real
#         fetch failures; something that does not apply is simply absent.
# Dependencies: Python 3.9+ standard library only

import csv
import io
import json
import os
import sys
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone

TPE = timezone(timedelta(hours=8))
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FINMIND = "https://api.finmindtrade.com/api/v4/data"

FIVE_YEARS_DAYS = 1826
HISTORY_SLACK_DAYS = 45       # a "5-year" history may start this many days late
LARGE_DIVIDEND_GAP = 0.05     # ex-dividend reference gap that distorts indicators
DAILY_LIMIT_GAP = 0.105       # a larger one-day move means split / capital reduction
RSI_MEMORY = 60               # trading days after which an old gap no longer matters
MACD_MEMORY = 130
SHARE_CHANGE_RATIO = 1.2      # implied share count max/min above this = capital changed
SWING_DRAWDOWN = 0.5          # earnings "truly fell sharply": peak to later trough
SECTION_LABELS = {"institutional": "三大法人", "margin": "融資融券",
                  "valuation": "本益比 5 年位置", "revenue": "月營收", "eps": "每季獲利",
                  "dividend": "除權息"}
DISCLAIMER = "【提醒】這是整理好的證據，不是投資建議。要不要買賣由你自己決定。"
LOW_PE_SENTENCE = "本益比小，是因為公司這陣子賺得多。"   # a past fact; no forecast, no cycle wording


class Failure(Exception):
    """A user-facing stop: reason code plus one plain sentence."""

    def __init__(self, reason, say):
        super().__init__(reason)
        self.reason, self.say = reason, say


# ---------- fetching ----------

def finmind(dataset, start, data_id=None):
    params = {"dataset": dataset, "start_date": start.isoformat()}
    if data_id:
        params["data_id"] = data_id
    req = urllib.request.Request(FINMIND + "?" + urllib.parse.urlencode(params),
                                 headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        res = json.loads(r.read())
    if res.get("status") != 200:
        raise RuntimeError(f"FinMind {dataset}: {res.get('msg')}")
    return res["data"]


def official_get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read()


def resolve(query):
    """Map a stock id or name to id/name/market using TWSE and TPEx official
    lists, so no FinMind quota is spent on the lookup."""
    query = query.strip()
    lists_read = 0
    try:
        # TWSE listed stocks (CSV: date, code, name, ...)
        raw = official_get("https://www.twse.com.tw/rwd/zh/afterTrading/STOCK_DAY_ALL?response=json")
        rows = [row for row in csv.reader(io.StringIO(raw.decode("utf-8-sig"))) if len(row) > 8]
        if len(rows) > 100:   # a block page or an empty reply is not a list
            lists_read += 1
        for row in rows:
            if query in (row[1].strip(), row[2].strip()):
                return {"id": row[1].strip(), "name": row[2].strip(), "market": "twse"}
    except Exception as e:
        print(f"lookup twse: {e}", file=sys.stderr)
    try:
        # TPEx OTC stocks
        rows = json.loads(official_get("https://www.tpex.org.tw/openapi/v1/tpex_mainboard_daily_close_quotes"))
        if len(rows) > 100:
            lists_read += 1
        for r in rows:
            if query in (r["SecuritiesCompanyCode"].strip(), r["CompanyName"].strip()):
                return {"id": r["SecuritiesCompanyCode"].strip(), "name": r["CompanyName"].strip(),
                        "market": "tpex"}
    except Exception as e:
        print(f"lookup tpex: {e}", file=sys.stderr)
    if lists_read < 2:
        raise Failure("lookup_failed", "現在連不上證交所的股票清單，請稍後再試一次。")
    raise Failure("not_found", f"沒有「{query}」這支台股，請確認代號或名稱。")


def collect(sid, today):
    """Fetch the raw datasets. Returns (raw, failed): raw[name] is a list of rows
    (possibly empty = does not apply); failed lists the datasets that errored."""
    plan = [
        ("valuation", "TaiwanStockPER", FIVE_YEARS_DAYS + 40),
        ("revenue", "TaiwanStockMonthRevenue", 600),
        ("eps", "TaiwanStockFinancialStatements", 6 * 365 + 120),
        ("price", "TaiwanStockPrice", 420),
        ("dividend", "TaiwanStockDividendResult", 420),
        ("institutional", "TaiwanStockInstitutionalInvestorsBuySell", 45),
        ("margin", "TaiwanStockMarginPurchaseShortSale", 30),
    ]
    raw, failed = {}, []
    for name, dataset, days in plan:
        # A fund has no PER, revenue or statements: skip its chip-flow requests.
        if name in ("institutional", "margin") and is_fund(raw, failed):
            continue
        try:
            raw[name] = finmind(dataset, today - timedelta(days=days), sid)
        except Exception as e:  # keep other sections if one source fails
            print(f"fetch {name}: {e}", file=sys.stderr)
            failed.append(name)
    return raw, failed


def is_fund(raw, failed):
    """ETF-like: the three company datasets all answered, and all are empty."""
    keys = ("valuation", "revenue", "eps")
    return all(k in raw and not raw[k] for k in keys) and not any(k in failed for k in keys)


# ---------- indicator helpers (also imported by us_technicals.py) ----------

def ema(values, n):
    k, out = 2 / (n + 1), [values[0]]
    for v in values[1:]:
        out.append(v * k + out[-1] * (1 - k))
    return out


def rsi(closes, n=14):
    gains = [max(b - a, 0) for a, b in zip(closes, closes[1:])]
    losses = [max(a - b, 0) for a, b in zip(closes, closes[1:])]
    ag, al = sum(gains[:n]) / n, sum(losses[:n]) / n
    for g, l in zip(gains[n:], losses[n:]):  # Wilder smoothing
        ag, al = (ag * (n - 1) + g) / n, (al * (n - 1) + l) / n
    return 100.0 if al == 0 else 100 - 100 / (1 + ag / al)


def pct_rank(values, current):
    """Share (%) of history at or below the current value."""
    return round(sum(v <= current for v in values) / len(values) * 100) if values else None


def to_date(text):
    return date.fromisoformat(str(text)[:10])


def year_back(day):
    """Same calendar date one year earlier (Feb 29 -> Feb 28), as an ISO string.
    The 52-week window runs from this date to `day`, both included, the way
    normal market software counts it."""
    d = to_date(day)
    try:
        return d.replace(year=d.year - 1).isoformat()
    except ValueError:
        return d.replace(year=d.year - 1, day=28).isoformat()


def indicators(closes, volumes, breaks=(), split_breaks=()):
    """MA / RSI / MACD / 20-day numbers from oldest-first closes. A value is None
    when the history is too short, or when a price break (index of the first day
    on the new price basis) falls inside the data that value needs."""
    n = len(closes)
    last_break = max(breaks) if breaks else -1
    last_split = max(split_breaks) if split_breaks else -1

    def clean(span, brk=last_break):
        # True when the last `span` values are all on the same price basis.
        return n >= span and brk <= n - span

    def faded(memory):
        # True when there is no break, or it is older than the indicator's memory.
        return last_break < 0 or last_break <= n - memory

    out = {}
    for m in (5, 20, 60, 120):
        out[f"ma{m}"] = round(sum(closes[-m:]) / m, 2) if clean(m) else None
    out["rsi14"] = round(rsi(closes), 1) if n >= 15 and faded(RSI_MEMORY) else None
    if n >= 35 and faded(MACD_MEMORY):
        macd_line = [a - b for a, b in zip(ema(closes, 12), ema(closes, 26))]
        signal = ema(macd_line, 9)
        out.update(macd=round(macd_line[-1], 3), macd_signal=round(signal[-1], 3),
                   macd_hist=round(macd_line[-1] - signal[-1], 3))
    else:
        out.update(macd=None, macd_signal=None, macd_hist=None)
    out["avg_volume_20d"] = round(sum(volumes[-20:]) / 20) if clean(20, last_split) else None
    out["return_20d_pct"] = round((closes[-1] / closes[-21] - 1) * 100, 2) if clean(21) else None
    return out


# ---------- sections ----------

def common_closing_date(raw, now):
    """The latest date on which every daily dataset that applies has data."""
    def dates(name, ok=lambda r: True):
        return {r["date"] for r in raw.get(name) or [] if ok(r)}

    common = dates("price", lambda r: r["close"] > 0)
    # Before the close, a row dated today would be an unfinished session.
    if now.hour * 60 + now.minute < 13 * 60 + 35:
        common.discard(now.date().isoformat())
    if not common:
        return None
    latest = max(common)

    def applies(ds):
        # A dataset that stopped long ago (e.g. no margin trading) does not apply.
        return ds and (to_date(latest) - to_date(max(ds))).days <= 7

    for name in ("margin", "valuation"):          # need a row on the exact date
        ds = dates(name)
        if applies(ds):
            common &= ds
    inst = dates("institutional")                 # a missing day means no trades
    if applies(inst):
        common = {d for d in common if d <= max(inst)}
    return max(common) if common else latest


def price_section(raw, as_of, dividend_failed=False):
    rows = [r for r in raw["price"] if r["close"] > 0 and r["date"] <= as_of]
    closes = [r["close"] for r in rows]
    volumes = [r["Trading_Volume"] / 1000 for r in rows]   # shares -> lots (張)
    last, n = rows[-1], len(rows)
    index = {r["date"]: i for i, r in enumerate(rows)}

    # Price breaks: large ex-dividends (exchange reference price) and one-day
    # moves beyond the daily limit (split / capital reduction).
    dividends = {d["date"]: d for d in raw.get("dividend") or []
                 if d.get("before_price") and d.get("reference_price")}
    breaks, split_breaks = [], []
    for day, d in dividends.items():
        if day in index and abs(d["reference_price"] / d["before_price"] - 1) >= LARGE_DIVIDEND_GAP:
            breaks.append(index[day])
            if "權" in str(d.get("stock_or_cache_dividend", "")):   # share count changed
                split_breaks.append(index[day])
    for i in range(1, n):
        if abs(closes[i] / closes[i - 1] - 1) > DAILY_LIMIT_GAP and rows[i]["date"] not in dividends:
            breaks.append(i)
            split_breaks.append(i)

    if dividend_failed:
        # Without the ex-dividend list: FinMind gives spread 0 on an ex-dividend day, so
        # close - spread differs from the previous close. Any such day counts as a break.
        breaks += [i for i in range(1, n)
                   if abs(rows[i]["close"] - rows[i]["spread"] - closes[i - 1]) > closes[i - 1] * 0.001]

    # One-day change against the exchange reference price.
    change, prev = last["spread"], closes[-2] if n > 1 else None
    if last["date"] in dividends:
        change = round(last["close"] - dividends[last["date"]]["reference_price"], 2)
    elif change == 0 and prev is not None and prev != last["close"]:
        change = None    # reference price unknown on this day
    ref = last["close"] - change if change is not None else None
    ind = indicators(closes, volumes, breaks, split_breaks)

    # 52 weeks of real traded prices, from the same calendar date one year back
    # (included); needs the full window without a split.
    start = year_back(as_of)
    year = [r for r in rows if r["date"] >= start]
    full_year = rows[0]["date"] <= start and not any(rows[i]["date"] >= start for i in split_breaks)
    return {
        "date": last["date"],
        "close": last["close"],
        "change": change,
        "pct": round(change / ref * 100, 2) if ref else None,
        "volume_lots": round(volumes[-1]),
        "avg_volume_20d_lots": ind["avg_volume_20d"],
        "ma5": ind["ma5"], "ma20": ind["ma20"], "ma60": ind["ma60"], "ma120": ind["ma120"],
        "rsi14": ind["rsi14"],
        "macd": ind["macd"], "macd_signal": ind["macd_signal"], "macd_hist": ind["macd_hist"],
        "high_52w": max(r["max"] for r in year) if full_year else None,
        "low_52w": min(r["min"] for r in year) if full_year else None,
        "return_20d_pct": ind["return_20d_pct"],
        "trading_days": n,
    }


def institutional_section(raw, as_of):
    group = {"Foreign_Investor": "foreign", "Foreign_Dealer_Self": "foreign",
             "Investment_Trust": "trust", "Dealer_self": "dealer", "Dealer_Hedging": "dealer"}
    rows = raw["institutional"]
    first = min(r["date"] for r in rows)
    # Trading days come from the price rows; a day without rows had no trades.
    days = sorted(r["date"] for r in raw["price"] if r["close"] > 0 and first <= r["date"] <= as_of)
    by_day = {d: {"foreign": 0, "trust": 0, "dealer": 0} for d in days}
    for r in rows:
        key = group.get(r["name"])
        if key and r["date"] in by_day:
            by_day[r["date"]][key] += (r["buy"] - r["sell"]) / 1000  # shares -> lots (張)
    if not days:
        return None

    def total(n):
        if len(days) < n:
            return None
        return {k: round(sum(by_day[d][k] for d in days[-n:])) for k in ("foreign", "trust", "dealer")}
    return {
        "date": days[-1],
        "unit": "張",
        "last_5_days": [{"date": d, **{k: round(v) for k, v in by_day[d].items()}} for d in days[-5:]],
        "sum_5d": total(5),
        "sum_20d": total(20),
    }


def margin_section(raw, as_of):
    rows = [r for r in raw["margin"] if r["date"] <= as_of]
    if not rows or rows[-1]["date"] != as_of:
        return None
    last = rows[-1]
    first = rows[-6] if len(rows) >= 6 else None
    return {
        "date": last["date"], "unit": "張",
        "margin_balance": last["MarginPurchaseTodayBalance"],
        "margin_change_5d": last["MarginPurchaseTodayBalance"] - first["MarginPurchaseTodayBalance"] if first else None,
        "short_balance": last["ShortSaleTodayBalance"],
        "short_change_5d": last["ShortSaleTodayBalance"] - first["ShortSaleTodayBalance"] if first else None,
    }


def valuation_section(raw, as_of):
    start = (to_date(as_of) - timedelta(days=FIVE_YEARS_DAYS)).isoformat()
    rows = [r for r in raw["valuation"] if start < r["date"] <= as_of]
    if not rows or rows[-1]["date"] != as_of:
        return None
    last = rows[-1]
    # A "5-year" position needs (nearly) 5 years of history.
    full = (to_date(rows[0]["date"]) - to_date(start)).days <= HISTORY_SLACK_DAYS
    pers = [r["PER"] for r in rows if r["PER"] > 0]   # PER <= 0 means a loss period
    pbrs = [r["PBR"] for r in rows if r["PBR"] > 0]
    per = last["PER"] if last["PER"] > 0 else None    # a loss has no PER; never show 0
    pbr = last["PBR"] if last["PBR"] > 0 else None
    per_pct = pct_rank(pers, per) if per and full else None
    pbr_pct = pct_rank(pbrs, pbr) if pbr and full else None
    # Position vs the stock's own 5-year history; PBR when there is no PER (loss).
    if per:
        basis, pct = "PER", per_pct
    elif pbr:
        basis, pct = "PBR", pbr_pct
    else:
        basis, pct = None, None
    return {"date": last["date"], "history_start": rows[0]["date"], "history_full_5y": full,
            "PER": per, "PBR": pbr, "dividend_yield": last["dividend_yield"],
            "PER_percentile_5y": per_pct, "PBR_percentile_5y": pbr_pct,
            "PER_range_5y": [min(pers), max(pers)] if pers and full else None,
            "PBR_range_5y": [min(pbrs), max(pbrs)] if pbrs and full else None,
            "unit": "日子", "points": len(rows), "profit_points": len(pers),
            "loss_points": len(rows) - len(pers),
            "value_position": {"basis": basis, "percentile_5y": pct}}


def revenue_section(raw):
    by_month = {(r["revenue_year"], r["revenue_month"]): r["revenue"] for r in raw["revenue"]}
    out = []
    for (y, m) in sorted(by_month)[-6:]:
        rev = by_month[(y, m)]
        prev_m = by_month.get((y, m - 1) if m > 1 else (y - 1, 12))
        prev_y = by_month.get((y - 1, m))
        out.append({"month": f"{y}-{m:02d}", "revenue_100m": round(rev / 1e8, 2),
                    "mom_pct": round((rev / prev_m - 1) * 100, 1) if prev_m else None,
                    "yoy_pct": round((rev / prev_y - 1) * 100, 1) if prev_y else None})
    return {"latest_month": out[-1]["month"], "unit": "億元", "months": out}


def quarter_label(quarter_end):
    d = to_date(quarter_end)
    return f"{d.year} Q{(d.month - 1) // 3 + 1}"


def next_quarter(d):
    """Quarter-end date that follows quarter-end d."""
    y, m = (d.year, d.month + 3) if d.month < 12 else (d.year + 1, 3)
    return date(y, m, 31 if m in (3, 12) else 30)


def in_a_row(points):
    return all(next_quarter(to_date(a[0])) == to_date(b[0]) for a, b in zip(points, points[1:]))


def eps_section(raw, close):
    rows = raw["eps"]
    eps = sorted((r["date"], r["value"]) for r in rows if r["type"] == "EPS")
    if not eps:
        return None
    out = {"latest_quarter_end": eps[-1][0], "latest_quarter": quarter_label(eps[-1][0]),
           "quarters": [{"quarter_end": d, "eps": v} for d, v in eps[-8:]],
           "ttm_eps": None, "ttm_eps_percentile_5y": None, "ttm_eps_range_5y": None,
           "ttm_points": 0, "earnings_swing_large": False,
           "per_if_eps_at_5y_low": None, "per_if_eps_at_5y_high": None}

    # Trailing-4-quarter (TTM) EPS, only where the 4 quarters are consecutive.
    ttm = [(eps[i][0], round(sum(v for _, v in eps[i - 3:i + 1]), 2))
           for i in range(3, len(eps)) if in_a_row(eps[i - 3:i + 1])]
    if not ttm or ttm[-1][0] != eps[-1][0]:
        return out
    out["ttm_eps"] = ttm[-1][1]
    # 5 years = 20 consecutive TTM points ending at the latest quarter.
    last20 = ttm[-20:]
    out["ttm_points"] = len(last20)
    if len(last20) < 20 or not in_a_row(last20):
        return out
    vals = [v for _, v in last20]
    lo, hi = min(vals), max(vals)
    out["ttm_eps_percentile_5y"] = pct_rank(vals, vals[-1])
    out["ttm_eps_range_5y"] = [lo, hi]
    if close and lo > 0:
        out["per_if_eps_at_5y_low"] = round(close / lo, 1)
    if close and hi > 0:
        out["per_if_eps_at_5y_high"] = round(close / hi, 1)

    # Largest fall from an earlier peak to a later trough inside the 5 years.
    best, peak = None, last20[0]
    for point in last20[1:]:
        if point[1] > peak[1]:
            peak = point
        elif peak[1] > 0:
            fall = (peak[1] - point[1]) / peak[1]
            if best is None or fall > best["fall"]:
                best = {"fall": fall, "peak": peak, "trough": point}
    # Share capital: net income / EPS gives the share count each quarter.
    income = {r["date"]: r["value"] for r in rows if r["type"] == "EquityAttributableToOwnersOfParent"}
    shares = [income[d] / v for d, v in eps
              if d >= last20[0][0] and d in income and abs(v) >= 0.2 and income[d] / v > 0]
    share_change = len(shares) >= 2 and max(shares) / min(shares) > SHARE_CHANGE_RATIO
    out["share_capital_changed"] = share_change
    if best and best["fall"] >= SWING_DRAWDOWN and not share_change:
        out["earnings_swing_large"] = True
        out["swing"] = {"peak_quarter": quarter_label(best["peak"][0]), "peak_ttm_eps": best["peak"][1],
                        "trough_quarter": quarter_label(best["trough"][0]), "trough_ttm_eps": best["trough"][1],
                        "fall_pct": round(best["fall"] * 100)}
    return out


# ---------- fixed report sentences (shared with us_stock_data.py) ----------

def num(v, signed=False):
    """Format a number the same way everywhere (thousands separators, no padding)."""
    if isinstance(v, float) and v == int(v) and abs(v) >= 1000:
        v = int(v)
    return f"{v:+,}" if signed else f"{v:,}"


def md(day):
    d = to_date(day)
    return f"{d.month}/{d.day}"


def value_lines(valuation):
    """The 5-year position, in fixed words. No label of any kind."""
    if not valuation:
        return []
    v, lines = valuation, []
    unit = v.get("unit", "日子")
    basis = (v.get("value_position") or {}).get("basis")
    tail = "排名高低，只是跟自己過去比，不能單獨說明價格合不合理。"
    if basis == "PER":
        per, pct, rng = v["PER"], v.get("PER_percentile_5y"), v.get("PER_range_5y")
        lines.append(f"本益比 {num(per)}：照公司現在賺錢的速度，大約要 {num(per)} 年，才賺得回你買這股票花的錢。"
                     "前提是公司之後一直賺這麼多。")
        if pct is not None and rng:
            if v.get("loss_points"):
                lines.append(f"在過去 5 年排 {pct}%：過去 5 年公司有賺錢的 {num(v['profit_points'])} 個{unit}裡，"
                             f"有 {pct}% 的{unit}本益比比現在小或一樣（100% 就是最大）。最小 {num(rng[0])}、最大 {num(rng[1])}。"
                             f"公司虧錢的{unit}沒有本益比，沒有算進去。")
            else:
                lines.append(f"在過去 5 年排 {pct}%：過去 5 年有 {pct}% 的{unit}，本益比比現在小或一樣"
                             f"（100% 就是 5 年最大）。5 年裡最小 {num(rng[0])}、最大 {num(rng[1])}。")
            if (v.get("low_rank_with_higher_earnings") or {}).get("applies"):
                lines.append(LOW_PE_SENTENCE)      # US only, decided by us_valuation.py
            lines.append(tail)
    elif basis == "PBR":
        pbr, pct, rng = v["PBR"], v.get("PBR_percentile_5y"), v.get("PBR_range_5y")
        lines.append("這家公司最近一年合計是虧錢的，所以沒有本益比。")
        lines.append(f"改看股價淨值比 {num(pbr)}：股價是每股淨值（公司的資產還完債後，平均每一股剩多少）的 {num(pbr)} 倍。")
        if pct is not None and rng:
            lines.append(f"在過去 5 年排 {pct}%：過去 5 年有 {pct}% 的{unit}，股價淨值比比現在小或一樣"
                         f"（100% 就是 5 年最大）。5 年裡最小 {num(rng[0])}、最大 {num(rng[1])}。")
            lines.append(tail)
    return lines


def cyclical_lines(eps):
    """Cyclical block (TW only). Only what happened in the past; no forecast."""
    if not eps or not eps.get("earnings_swing_large"):
        return []
    pct, ttm = eps["ttm_eps_percentile_5y"], eps["ttm_eps"]
    lo, hi = eps["ttm_eps_range_5y"]
    if 30 < pct < 70:
        return []
    earned = f"賺了 {num(ttm)} 元" if ttm > 0 else f"虧了 {num(abs(ttm))} 元"
    sw = eps["swing"]
    low = sw["trough_ttm_eps"]
    trough = f" {num(low)} 元" if low >= 0 else f"虧 {num(abs(low))} 元"
    lines = [
        f"注意（循環股）：最近 4 季，每一股總共{earned}，在過去 5 年排 {pct}%（100% 就是 5 年裡賺最多的時候）。",
        f"這家公司過去 5 年賺的錢有高有低，像盪鞦韆：近 4 季合計每一股賺的錢，曾經從 {sw['peak_quarter']} 的 "
        f"{num(sw['peak_ttm_eps'])} 元，掉到 {sw['trough_quarter']} 的{trough}。",
    ]
    if pct >= 70:
        if lo > 0 and eps.get("per_if_eps_at_5y_low"):
            lines.append(f"本益比是用「現在賺的錢」算的。同樣的股價，換成 5 年裡賺最少時的 {num(lo)} 元來算，"
                         f"本益比會是 {num(eps['per_if_eps_at_5y_low'])}。")
        else:
            lines.append(f"這 5 年裡最差的時候，近 4 季合計每一股是虧 {num(abs(lo))} 元；虧錢的時候算不出本益比。")
    elif eps.get("per_if_eps_at_5y_high"):
        lines.append(f"本益比是用「現在賺的錢」算的。同樣的股價，換成 5 年裡賺最多時的 {num(hi)} 元來算，"
                     f"本益比會是 {num(eps['per_if_eps_at_5y_high'])}。")
    return lines


def rsi_words(value):
    """What the RSI number says, in plain words. A description, not a label."""
    if value >= 70:
        return "最近 14 天漲的力道比跌的大很多"
    if value > 55:
        return "最近 14 天漲的力道比跌的大"
    if value >= 45:
        return "最近 14 天漲和跌的力道差不多"
    if value > 30:
        return "最近 14 天跌的力道比漲的大"
    return "最近 14 天跌的力道比漲的大很多"


def moved(value, up, down, unit):
    """「買超 1,234 張」 / 「賣超 1,234 張」: the direction as a word, the size unsigned."""
    if value == 0:
        return f"{up}和{down}一樣多"
    return f"{up if value > 0 else down} {num(abs(value))}{unit}"


def pendulum_line(price, margin=None, inst=None):
    """Market-mood numbers with plain words beside them. No 貪婪 / 恐懼 label."""
    parts = []
    if price.get("rsi14") is not None:
        parts.append(f"RSI14 是 {num(price['rsi14'])}（{rsi_words(price['rsi14'])}）")
    if price.get("return_20d_pct") is not None:
        parts.append("近 20 個交易日股價" + moved(price["return_20d_pct"], "漲", "跌", "%"))
    if margin and margin.get("margin_change_5d") is not None:
        parts.append("融資餘額（借錢買股票、還沒還的張數）5 日"
                     + moved(margin["margin_change_5d"], "增加", "減少", " 張"))
    if inst and inst.get("sum_20d"):
        parts.append("外資 20 日" + moved(inst["sum_20d"]["foreign"], "買超", "賣超", " 張"))
        parts.append("投信 20 日" + moved(inst["sum_20d"]["trust"], "買超", "賣超", " 張"))
    return "；".join(parts) + "。" if parts else None


def side_line(price):
    """Which side of its averages the close is on, and MACD of its signal line."""
    parts = []
    for words, test in (("高於", lambda a, b: a > b), ("低於", lambda a, b: a < b), ("等於", lambda a, b: a == b)):
        spans = [f"MA{m}" for m in (5, 20, 60, 120)
                 if price.get(f"ma{m}") is not None and test(price["close"], price[f"ma{m}"])]
        if spans:
            parts.append(words + " " + "、".join(spans))
    lines = ["收盤" + "，".join(parts) + "。"] if parts else []
    macd, signal = price.get("macd"), price.get("macd_signal")
    if macd is not None and signal is not None and macd != signal:
        lines.append(f"MACD 在訊號線{'上面' if macd > signal else '下面'}。")
    return "".join(lines) or None


def trend_lines(price, currency="元"):
    """Price and trend facts only (used for ETFs)."""
    lines = []
    head = f"收盤 {num(price['close'])} {currency}"
    if price.get("change") is not None and price.get("pct") is not None:
        head += f"，比前一個交易日 {num(price['change'], True)} {currency}（{num(price['pct'], True)}%）"
    lines.append(head + "。")
    if price.get("return_20d_pct") is not None:
        lines.append(f"近 20 個交易日 {num(price['return_20d_pct'], True)}%。")
    spans = [m for m in (5, 20, 60, 120) if price.get(f"ma{m}") is not None]
    above = [f"{m} 日" for m in spans if price["close"] > price[f"ma{m}"]]
    below = [f"{m} 日" for m in spans if price["close"] < price[f"ma{m}"]]
    parts = []
    if above:
        parts.append("高於 " + "、".join(above) + "平均價")
    if below:
        parts.append("低於 " + "、".join(below) + "平均價")
    if parts:
        lines.append("收盤價" + "，".join(parts) + "。")
    if price.get("high_52w") is not None and price.get("low_52w") is not None:
        lines.append(f"過去 52 週成交過的最高價 {num(price['high_52w'])} {currency}、最低價 {num(price['low_52w'])} {currency}。")
    return lines


def missing_line(failed):
    labels = [SECTION_LABELS[k] for k in failed if k in SECTION_LABELS]
    return f"這次少了：{'、'.join(labels)}（資料抓取失敗）" if labels else None


# ---------- assemble ----------

def build(info, raw, failed, now):
    """Turn raw datasets into the report data. `now` is a Taipei-time datetime."""
    out = {"status": "ok", "fetched_at": now.isoformat(timespec="minutes"),
           "stock": dict(info), "as_of": None, "failed": []}
    fund = is_fund(raw, failed)
    # Taiwan ETF codes start with 00; other securities without company data
    # (preferred shares, REITs ...) are handled the same way but not called ETF.
    out["stock"]["kind"] = ("etf" if info["id"].startswith("00") else "other") if fund else "stock"

    as_of = common_closing_date(raw, now) if raw.get("price") else None
    if not as_of:
        raise Failure("data_failed", "資料來源現在抓不到這支股票的股價，請稍後再試一次。")
    out["as_of"] = as_of
    out["price"] = price_section(raw, as_of, "dividend" in failed)
    if "dividend" in failed:
        out["failed"].append("dividend")
    builders = {} if fund else {
        "institutional": lambda: institutional_section(raw, as_of),
        "margin": lambda: margin_section(raw, as_of),
        "valuation": lambda: valuation_section(raw, as_of),
        "revenue": lambda: revenue_section(raw),
        "eps": lambda: eps_section(raw, out["price"]["close"]),
    }
    for name, fn in builders.items():
        if name in failed:
            out["failed"].append(name)
        elif raw.get(name):                # an empty dataset simply does not apply
            try:
                section = fn()
            except Exception as e:
                print(f"build {name}: {e}", file=sys.stderr)
                out["failed"].append(name)
                continue
            if section:
                out[name] = section
    if out["failed"]:
        out["status"] = "partial"

    eps, price = out.get("eps"), out["price"]
    time_parts = [f"股價到 {md(as_of)} 收盤"]
    if eps:
        time_parts.append(f"財報到 {eps['latest_quarter']}")
    text = {"data_time": "，".join(time_parts),
            "value": [] if fund else value_lines(out.get("valuation")),
            "cyclical": [] if fund else cyclical_lines(eps),
            "trend": side_line(price),
            "pendulum": pendulum_line(price, out.get("margin"), out.get("institutional")),
            "missing": missing_line(out["failed"])}
    if fund:
        what = "ETF" if out["stock"]["kind"] == "etf" else "這類商品（不是一般公司的股票）"
        text["etf"] = ([f"【{info['name']} {info['id']}】",
                        f"目前還不支援 {what} 的分析，這裡只列價格和走勢。",
                        f"資料時間：{text['data_time']}"]
                       + trend_lines(price) + [DISCLAIMER.replace("證據", "資料")]
                       + ([text["missing"]] if text["missing"] else []))
    out["text"] = text
    return out


def new_run_folder(code, now):
    base = os.path.join(ROOT, "out", "ta", f"{code}_{now.strftime('%Y%m%d-%H%M%S')}")
    folder, n = base, 2
    while True:
        try:
            os.makedirs(folder, exist_ok=False)
            return folder
        except FileExistsError:      # another run started in the same second
            folder, n = f"{base}-{n}", n + 1


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if len(args) != 1:
        raise SystemExit("usage: tw_stock_data.py <stock id or name> [--run]")
    now = datetime.now(TPE)
    try:
        info = resolve(args[0])
        raw, failed = collect(info["id"], now.date())
        if not any(raw.values()) and failed:
            raise Failure("data_failed", "資料來源現在抓不到，請稍後再試一次。")
        out = build(info, raw, failed, now)
    except Failure as f:
        # Print to stdout so the caller always gets one JSON object.
        print(json.dumps({"status": "error", "reason": f.reason, "say": f.say}, ensure_ascii=False))
        sys.exit(1)
    if "--run" not in sys.argv[1:]:
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return
    folder = new_run_folder(info["id"], now)
    with open(os.path.join(folder, "stock.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=2)
    print(json.dumps({
        "status": out["status"], "run": os.path.relpath(folder, ROOT).replace(os.sep, "/"),
        "stock": out["stock"], "as_of": out["as_of"],
        "text": out["text"],
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
