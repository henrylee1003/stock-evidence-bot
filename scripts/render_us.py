# Usage: python scripts/render_us.py <us_quote.json> [us_sox.json] [--scheduled] [--out=FILE]
# Description: Turn the raw Longbridge quote JSON (saved verbatim by the model)
#              into the fixed numeric block of the US daily report. Adds the SOX
#              line from a web-sourced JSON if given. Numbers are only ever
#              written by this script.
#              --scheduled: the run is the 05:30 Taipei job; if the latest US
#              session is not "yesterday" (Taipei date - 1), report a closed market.
# Input:  us_quote.json - Longbridge `quote` output for .DJI.US .SPX.US .IXIC.US .VIX.US
#         us_sox.json   - {"close": float, "pct": float, "source": str,
#                          "date": "YYYY-MM-DD", "url": str}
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
SYMBOLS = [(".DJI.US", "道瓊"), (".SPX.US", "S&P 500"), (".IXIC.US", "Nasdaq"), (".VIX.US", "VIX")]


def arrow(x):
    return "▲" if x > 0 else ("▼" if x < 0 else "—")


def header(d):
    return f"【美股 {d.month}/{d.day}（{WEEKDAY[d.weekday()]}）】"


def parse_quotes(quotes):
    """Return {symbol: (last, prev, timestamp)} or raise ValueError."""
    by_sym = {q["symbol"]: q for q in quotes}
    out = {}
    for sym, _ in SYMBOLS:
        if sym not in by_sym:
            raise ValueError(f"missing {sym} in Longbridge quote")
        q = by_sym[sym]
        out[sym] = (float(q["last_done"]), float(q["prev_close"]),
                    datetime.fromisoformat(q["timestamp"]))
        if not (out[sym][0] > 0 and out[sym][1] > 0):
            raise ValueError(f"bad price for {sym}")
    return out


def build(quotes, sox=None, scheduled=False, now=None):
    """Return (status, text, session_date). status: ok | closed | pending | error."""
    now = now or datetime.now(TPE)
    try:
        q = parse_quotes(quotes)
    except (ValueError, KeyError, TypeError) as e:
        return "error", f"美股報告失敗：{e}", None

    # VIX is also computed overnight, so only the three stock indices define the session.
    stamps = [q[s][2] for s in (".DJI.US", ".SPX.US", ".IXIC.US")]
    session = max(ts.date() for ts in stamps)  # exchange-local (New York) date
    if any(ts.date() != session for ts in stamps):
        return "error", "美股報告失敗：各指數報價日期不一致", None
    if q[".VIX.US"][2].date() < session:
        return "error", "美股報告失敗：VIX 報價日期比指數舊", None
    # Index quotes stop updating at the close (13:00 on early-close days); earlier means still open.
    # VIX is calculated for 15 more minutes, so the report waits until then.
    here = now.astimezone(stamps[0].tzinfo)
    vix_final = close_time(session)[:2] + ":16"
    if (any(ts.strftime("%H:%M") < close_time(session) for ts in stamps)
            or (here.date() == session and here.strftime("%H:%M") < vix_final)):
        after = "02:20" if is_early_close(session) else "05:20"
        return "pending", f"{header(session)}\n美股還沒收盤，收盤後（台北 {after} 後）再問。", session
    if scheduled and session != (now.date() - timedelta(days=1)):
        return "closed", f"{header(now.date() - timedelta(days=1))}\n美股休市，無報告。", None

    lines = [header(session)]
    for sym, name in SYMBOLS:
        last, prev, ts = q[sym]
        if sym == ".VIX.US" and ts.date() != session:
            # A newer VIX is a pre-market value of a later day, not this session's close.
            lines.append("VIX 查無當日資料")
            continue
        chg = last - prev
        pct = chg / prev * 100
        lines.append(f"{name} {last:,.2f} {arrow(chg)}{abs(chg):,.2f}（{pct:+.2f}%）")
        if sym == ".IXIC.US" and sox:  # keep SOX next to Nasdaq
            lines.append(f"費半 {sox['close']:,.2f}（{sox['pct']:+.2f}%）〔網路查詢：{sox['source']}〕")
    if sox is None:
        lines.insert(4, "費半 查無當日資料")
    return "ok", "\n".join(lines), session


def load(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    quotes = load(args[0])
    sox = load(args[1]) if len(args) > 1 else None
    sys.stdout.reconfigure(encoding="utf-8")
    emit(build(quotes, sox, "--scheduled" in sys.argv)[1])


if __name__ == "__main__":
    main()
