# Usage: python scripts/render_us.py <us_quote.json> [us_web.json] [--scheduled] [--out=FILE]
# Description: Turn the raw Longbridge quote JSON (saved verbatim by the model)
#              into the fixed numeric block of the US daily report. Adds the SOX
#              line from us_web.json and checks Dow / S&P 500 / Nasdaq against the
#              second copy in it: a difference stops the report, a missing copy is
#              said in the report. Numbers are only ever written by this script.
#              --scheduled: the run is the 05:30 Taipei job; if the latest US
#              session is not "yesterday" (Taipei date - 1), report a closed market.
# Input:  us_quote.json - Longbridge `quote` output for .DJI.US .SPX.US .IXIC.US .VIX.US
#         us_web.json   - output of us_web.py
# Output: Report header + numeric lines on stdout (UTF-8), or a notice with no numbers.
# Dependencies: Python 3.9+ standard library only

import json
import os
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from tw_data import emit  # noqa: E402
from us_calendar import close_time, is_early_close  # noqa: E402

TPE = timezone(timedelta(hours=8))
WEEKDAY = "一二三四五六日"
SAME = 0.02            # points: the two providers agree to about 0.001
TOLERANCE = 0.0001     # 0.01%: up to this a difference is "not checked", above it a failure
SYMBOLS = [(".DJI.US", "道瓊"), (".SPX.US", "S&P 500"), (".IXIC.US", "Nasdaq"), (".VIX.US", "VIX")]


def arrow(x):
    return "▲" if x > 0 else ("▼" if x < 0 else "—")


def header(d):
    return f"【美股 {d.month}/{d.day}（{WEEKDAY[d.weekday()]}）】"


def parse_quotes(quotes):
    """Return {symbol: (last, prev, timestamp)} or raise ValueError."""
    by_sym = {q["symbol"]: q for q in quotes if isinstance(q, dict)}
    out = {}
    for sym, _ in SYMBOLS:
        if sym == ".VIX.US":        # a missing or broken VIX only blanks its own line
            try:
                v = by_sym[sym]
                row = (float(v["last_done"]), float(v["prev_close"]), datetime.fromisoformat(v["timestamp"]))
                out[sym] = row if all(0 < x < 1000 for x in row[:2]) else None
            except (KeyError, TypeError, ValueError, OverflowError):
                out[sym] = None
            continue
        if sym not in by_sym:
            raise ValueError(f"missing {sym} in Longbridge quote")
        q = by_sym[sym]
        out[sym] = (float(q["last_done"]), float(q["prev_close"]),
                    datetime.fromisoformat(q["timestamp"]))
        if not all(0 < x < 1e9 for x in out[sym][:2]):
            raise ValueError(f"bad number for {sym} in Longbridge quote")
    return out


def index_state(quotes, web):
    """(clearly different, not confirmed, slightly different); the last is part of the second."""
    q, index = parse_quotes(quotes), (web or {}).get("index", {})
    bad, unchecked, small = [], [], []
    for sym in (".DJI.US", ".SPX.US", ".IXIC.US"):
        if sym not in index:
            unchecked.append(sym)
            continue
        pairs = ((q[sym][0], index[sym]["close"]), (q[sym][1], index[sym]["prev"]))
        if any(abs(a / b - 1) > TOLERANCE for a, b in pairs):
            bad.append(sym)
        elif any(abs(a - b) > SAME for a, b in pairs):
            unchecked.append(sym)
            small.append(sym)
    return bad, unchecked, small


def vix_is_close(stamp, session):
    """VIX closes 15 minutes after stocks and also ticks overnight, so only a stamp from then to 17:00."""
    return stamp.date() == session and close_time(session)[:2] + ":15" <= stamp.strftime("%H:%M") < "17:00"


def build(quotes, web=None, scheduled=False, now=None):
    """Return (status, text, session_date). status: ok | closed | pending | mismatch | error."""
    now = now or datetime.now(TPE)
    try:
        q = parse_quotes(quotes)
    except (ValueError, KeyError, TypeError, AttributeError, OverflowError):
        return "error", "美股報告失敗：Longbridge 報價讀不懂", None

    # VIX is also computed overnight, so only the three stock indices define the session.
    stamps = [q[s][2] for s in (".DJI.US", ".SPX.US", ".IXIC.US")]
    session = max(ts.date() for ts in stamps)  # exchange-local (New York) date
    if any(ts.date() != session for ts in stamps):
        return "error", "美股報告失敗：各指數報價日期不一致", None
    # Index quotes stop updating at the close (13:00 on early-close days); earlier means still open.
    # VIX is calculated for 15 more minutes, so the report waits until then.
    here = now.astimezone(stamps[0].tzinfo)
    vix_final = close_time(session)[:2] + ":16"
    if (any(ts.strftime("%H:%M") < close_time(session) for ts in stamps)
            or (here.date() == session and here.strftime("%H:%M") < vix_final)):
        after = "02:20" if is_early_close(session) else "05:20"
        return "pending", f"{header(session)}\n美股還沒收盤，收盤後（台北 {after} 後）再問。", session
    if all(q[s][0] == q[s][1] for s in (".DJI.US", ".SPX.US", ".IXIC.US")):
        return "error", "美股報告失敗：報價已換到下一個交易日", None
    if scheduled and session != (now.date() - timedelta(days=1)):
        return "closed", f"{header(now.date() - timedelta(days=1))}\n美股休市，無報告。", None

    # A leftover file from another day is never used: it counts as no web data.
    if web and web["date"] != session.isoformat():
        web = None
    names = dict(SYMBOLS)
    bad, unchecked, _ = index_state(quotes, web)
    if bad:
        return "mismatch", f"美股報告失敗：{'、'.join(names[x] for x in bad)} 和鉅亨網的數字對不上", session
    sox = (web or {}).get("sox")
    lines = [header(session)]
    for sym, name in SYMBOLS:
        if sym == ".VIX.US" and not (q[sym] and vix_is_close(q[sym][2], session)):
            lines.append("VIX 查無當日資料")
            continue
        last, prev, _ = q[sym]
        chg = last - prev
        pct = chg / prev * 100
        lines.append(f"{name} {last:,.2f} {arrow(chg)}{abs(chg):,.2f}（{pct:+.2f}%）")
        if sym == ".IXIC.US":  # keep SOX next to Nasdaq
            lines.append(f"費半 {sox['close']:,.2f}（{sox['pct']:+.2f}%）〔網路查詢：{sox['source']}〕" if sox
                         else "費半 查無當日資料")
    if unchecked:
        lines.append(f"※ 未核對：{'、'.join(names[x] for x in unchecked)}")
    return "ok", "\n".join(lines), session


def number(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and 0 < x < 1e9


def load_web(path):
    """The us_web.json record with its unusable parts dropped, or None."""
    try:
        raw = load(path)
        web = {"date": str(raw["date"]), "sox": None, "index": {}, "news": []}
        s = raw.get("sox")
        if isinstance(s, dict) and number(s.get("close")) and isinstance(s.get("pct"), (int, float)) \
                and abs(s["pct"]) < 100 and s.get("source") == "鉅亨網":
            web["sox"] = s
        for sym, v in (raw.get("index") or {}).items():
            if isinstance(v, dict) and number(v.get("close")) and number(v.get("prev")):
                web["index"][sym] = v
        web["news"] = [tuple(x) for x in raw.get("news") or [] if isinstance(x, list) and len(x) == 2]
        return web
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
        return None


def load(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    try:
        quotes = load(args[0])
    except (OSError, ValueError):
        quotes = None
    web = load_web(args[1]) if len(args) > 1 else None
    sys.stdout.reconfigure(encoding="utf-8")
    emit(build(quotes, web, "--scheduled" in sys.argv)[1])


if __name__ == "__main__":
    main()
