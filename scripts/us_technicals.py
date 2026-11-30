# Usage: python scripts/us_technicals.py <candles.json> <quote.json>
# Description: Compute the same technical indicators as Taiwan stocks (MA, RSI,
#              MACD, 20-day return) from Longbridge daily candles. Rejects the
#              file if it no longer matches the tool's own count and sums, so a
#              copying mistake cannot reach the report. Drops the last candle
#              when the market has not closed yet, so every number is a close.
#              A value that needs more history than exists is null.
#              Normally called through scripts/us_stock_data.py.
# Input: candles.json = {"count": N, "sum": {"high","low","close","volume"},
#        "rows": [[date, high, low, close, volume], ...]} oldest first
#        (forward-adjusted); quote.json = Longbridge quote array for the stock.
# Output: JSON on stdout with status ok, or status error (exit 1).
# Dependencies: Python 3.9+ standard library only

import json
import os
import sys
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from tw_stock_data import indicators, year_back  # same formulas as Taiwan stocks
from us_calendar import close_time

MIN_ROWS = 2
COLUMNS = {"high": 1, "low": 2, "close": 3, "volume": 4}


def validate(data):
    rows = data["rows"]
    if len(rows) != int(data["count"]):
        raise ValueError(f"row count {len(rows)} != tool count {data['count']}")
    if len(rows) < MIN_ROWS:
        raise ValueError(f"only {len(rows)} rows, need {MIN_ROWS}")
    for key, col in COLUMNS.items():
        total = sum(float(r[col]) for r in rows)
        expected = float(data["sum"][key])
        if abs(total - expected) > max(0.01, abs(expected) * 1e-9):
            raise ValueError(f"{key} sum {total} != tool sum {expected}")
    dates = [r[0] for r in rows]
    if dates != sorted(set(dates)):
        raise ValueError("dates are not strictly increasing")
    for r in rows:
        high, low, close = float(r[1]), float(r[2]), float(r[3])
        if not 0 < low <= close <= high:
            raise ValueError(f"bad price row on {r[0]}")


def finished_rows(rows, quote):
    """Drop the last candle when the quote shows that day's session is still open."""
    stamp = str(quote.get("timestamp", ""))
    if rows and stamp[:10] == rows[-1][0] and stamp[11:16] < close_time(date.fromisoformat(stamp[:10])):
        return rows[:-1], True
    return rows, False


def compute(rows):
    closes = [float(r[3]) for r in rows]
    volumes = [float(r[4]) for r in rows]
    ind = indicators(closes, volumes)
    change = closes[-1] - closes[-2]
    # 52-week window: from the same calendar date one year back (included) to the closing date.
    start = year_back(rows[-1][0])
    year = [r for r in rows if r[0] >= start]
    return {
        "date": rows[-1][0],
        "close": closes[-1],
        "change": round(change, 2),
        "pct": round(change / closes[-2] * 100, 2),
        "volume": int(volumes[-1]),
        "avg_volume_20d": ind["avg_volume_20d"],
        "ma5": ind["ma5"], "ma20": ind["ma20"], "ma60": ind["ma60"], "ma120": ind["ma120"],
        "rsi14": ind["rsi14"],
        "macd": ind["macd"], "macd_signal": ind["macd_signal"], "macd_hist": ind["macd_hist"],
        # Real traded 52-week prices are filled in by us_stock_data.py.
        "high_52w": None, "low_52w": None,
        "return_20d_pct": ind["return_20d_pct"],
        "bars": len(rows),
        "window_52w": {"from": start, "to": rows[-1][0], "count": len(year), "first": year[0][0],
                       "full": rows[0][0] <= start,
                       "adjusted_high": max(float(r[1]) for r in year),
                       "adjusted_low": min(float(r[2]) for r in year)},
    }


def technicals(data, quote):
    """Validated technicals for the latest finished session. Raises ValueError."""
    validate(data)
    rows, dropped = finished_rows(data["rows"], quote)
    if len(rows) < MIN_ROWS:
        raise ValueError("not enough finished sessions")
    out = compute(rows)
    out["dropped_unfinished_candle"] = dropped
    # Once the market has closed, the regular-session close must agree with the quote.
    if (str(quote.get("timestamp", ""))[:10] == out["date"]
            and abs(float(quote["last_done"]) / out["close"] - 1) > 0.01):
        raise ValueError(f"quote last_done {quote['last_done']} differs from candle close {out['close']}")
    return out


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) != 3:
        raise SystemExit("usage: us_technicals.py <candles.json> <quote.json>")
    try:
        with open(sys.argv[1], encoding="utf-8") as fh:
            data = json.load(fh)
        with open(sys.argv[2], encoding="utf-8") as fh:
            quote = json.load(fh)[0]
        out = {"status": "ok", **technicals(data, quote)}
    except (OSError, ValueError, KeyError, IndexError, TypeError) as e:
        print(json.dumps({"status": "error", "error": str(e)}, ensure_ascii=False))
        sys.exit(1)
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
