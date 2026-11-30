# Usage: python scripts/us_valuation.py <pe_history.json> <closing date> [<close> <quote last_done>]
#        e.g. python scripts/us_valuation.py out/ta/MU_x/pe_history.json 2026-11-20 594.51 594.51
# Description: Decide a US stock's current PE and rank it in its own 5-year
#              history, always the same way. The current PE and its date come
#              from the Longbridge valuation_history overview saved by the host
#              (never typed by the model); when the quote price differs from the
#              report's closing price, the PE is rescaled to that close. Loss
#              periods (PE <= 0) are left out of the rank, because a negative PE
#              is not a smaller PE. The history is validated (count, order,
#              numbers, 5-year coverage); if it fails, no rank is given.
#              low_rank_with_higher_earnings() decides the one fixed sentence
#              for a low rank that comes with clearly higher trailing earnings.
#              Normally called through scripts/us_stock_data.py.
# Input: pe_history.json = {"date": "2026 年 11 月 20 日", "current": "7.92x",
#        "count": N, "series": [[date, pe], ...]} oldest first. Numeric strings
#        are accepted.
# Output: JSON on stdout: PER, its source and date, PER_percentile_5y,
#         PER_range_5y, unit of the history (日子 / 星期 / 月份), points.
# Dependencies: Python 3.9+ standard library only

import json
import os
import re
import sys
from datetime import timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from tw_stock_data import FIVE_YEARS_DAYS, pct_rank, to_date

SOURCE = "Longbridge valuation_history"
MAX_SOURCE_LAG_DAYS = 5     # overview date may be a weekend / holiday after the close
START_SLACK_DAYS = 62       # a monthly series may start up to two months late
END_SLACK_DAYS = 45
MIN_POINTS = 24
LOW_RANK_MAX = 30           # "the 5-year PE rank is low": at or below this percentile
EARNINGS_UP_RATIO = 1.5     # "clearly higher": trailing earnings at least this many times a year earlier
YEAR_AGO_SLACK_DAYS = 31    # how far before the same date last year the year-ago PE point may be
PRICE_MATCH_DAYS = 7        # how far the candle may be before that PE point


def parse_number(value):
    """Float from a number or a numeric string such as "7.92x"; None otherwise."""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    m = re.fullmatch(r"\s*(-?\d+(?:\.\d+)?)\s*[xX倍]?\s*", str(value).replace(",", ""))
    return float(m.group(1)) if m else None


def parse_date(value):
    """ISO date from "2026 年 11 月 20 日" or "2026-11-20"."""
    parts = re.findall(r"\d+", str(value or ""))
    if len(parts) < 3:
        return None
    try:
        return to_date(f"{int(parts[0]):04d}-{int(parts[1]):02d}-{int(parts[2]):02d}").isoformat()
    except ValueError:
        return None


def history_unit(dates):
    gaps = sorted((to_date(b) - to_date(a)).days for a, b in zip(dates, dates[1:]))
    median = gaps[len(gaps) // 2]
    return "日子" if median <= 4 else "星期" if median <= 10 else "月份"


def checked_series(data, closing_date):
    """Validated [(date, pe)] inside the 5-year window, or None when the history
    cannot support a 5-year rank."""
    series = data.get("series")
    if not isinstance(series, list) or len(series) != int(data.get("count", -1)):
        return None
    points = []
    for row in series:
        if not isinstance(row, (list, tuple)) or len(row) != 2:
            return None
        day, pe = str(row[0])[:10], parse_number(row[1])
        if pe is None:
            return None
        try:
            to_date(day)
        except ValueError:
            return None
        points.append((day, pe))
    days = [d for d, _ in points]
    if days != sorted(set(days)):
        return None
    end = to_date(closing_date)
    start = end - timedelta(days=FIVE_YEARS_DAYS)
    points = [(d, pe) for d, pe in points if start - timedelta(days=31) <= to_date(d) <= end]
    if len(points) < MIN_POINTS:
        return None
    if (to_date(points[0][0]) - start).days > START_SLACK_DAYS:
        return None
    if (end - to_date(points[-1][0])).days > END_SLACK_DAYS:
        return None
    return points


def non_trading_base_close(source_date, closing_date, candle_rows):
    """Close of the last session before a PE date that the candles prove is not a
    trading day, or None when that cannot be shown. A date after the last candle
    is unproven, and a session between the closing date and a later PE date means
    the PE may carry a price the report must not use."""
    closes = {}
    for row in candle_rows or []:
        try:
            closes[to_date(row[0]).isoformat()] = float(row[3])
        except (ValueError, TypeError, IndexError):
            return None
    if source_date in closes or closing_date not in closes or not any(d > source_date for d in closes):
        return None
    base_day = max((d for d in closes if d < source_date), default=None)
    if base_day is None or (source_date > closing_date and base_day != closing_date):
        return None
    if (to_date(closing_date) - to_date(base_day)).days > MAX_SOURCE_LAG_DAYS:
        return None
    return closes[base_day] if 0 < closes[base_day] < float("inf") else None


def valuation(data, closing_date, close=None, last_done=None, candle_rows=None):
    """Current PE (matched to the closing date) and its 5-year position."""
    out = {"date": closing_date, "PER": None, "PER_source": SOURCE, "PER_source_date": None,
           "PER_rescaled_to_close": False, "PER_percentile_5y": None, "PER_range_5y": None,
           "unit": None, "points": 0, "profit_points": 0, "loss_points": 0,
           "history_start": None, "history_end": None,
           "value_position": {"basis": None, "percentile_5y": None}}
    current = parse_number(data.get("current"))
    source_date = parse_date(data.get("date"))
    out["PER_source_date"] = source_date
    # The PE must belong to the report's closing date, not to an older price.
    lag = (to_date(source_date) - to_date(closing_date)).days if source_date else None
    # A PE dated on a non-trading day was priced at the last real close before it.
    base = non_trading_base_close(source_date, closing_date, candle_rows) if source_date and close else None
    if current is not None and current > 0 and lag is not None and (
            base is not None or 0 <= lag <= MAX_SOURCE_LAG_DAYS):
        price_then = base if base is not None else last_done
        if close and price_then and abs(price_then / close - 1) > 0.001:
            current = current * close / price_then  # same earnings, the closing price
            out["PER_rescaled_to_close"] = True
        out["PER"] = round(current, 2)
        out["value_position"]["basis"] = "PER"
    points = checked_series(data, closing_date)
    if points:
        positive = [pe for _, pe in points if pe > 0]
        out.update(points=len(points), profit_points=len(positive),
                   loss_points=len(points) - len(positive),
                   history_start=points[0][0], history_end=points[-1][0],
                   unit=history_unit([d for d, _ in points]))
        if out["PER"] and positive:
            pct = pct_rank(positive, out["PER"])
            out["PER_percentile_5y"] = pct
            out["PER_range_5y"] = [min(positive), max(positive)]
            out["value_position"]["percentile_5y"] = pct
    return out


def low_rank_with_higher_earnings(val, data, close, candle_rows):
    """D21: decide whether the fixed sentence 「本益比小，是因為公司這陣子賺得多。」 applies.
    Needs both: the 5-year PE rank is low, and trailing earnings per share are
    clearly higher than a year earlier. Trailing EPS is price / PE at each date
    (PE is a trailing figure); the year-ago price comes from the forward-adjusted
    candles, so a split does not distort it. A loss a year ago (PE <= 0) counts as
    lower earnings. Anything that cannot be checked gives applies = False."""
    out = {"applies": False, "rank_low": False, "year_ago_date": None, "year_ago_PER": None,
           "trailing_eps_ratio": None}
    pct, per = val.get("PER_percentile_5y"), val.get("PER")
    if pct is None or not per or not close:
        return out
    out["rank_low"] = pct <= LOW_RANK_MAX
    target = to_date(val["date"]) - timedelta(days=365)
    points = checked_series(data, val["date"]) or []
    # The last PE point on or before the same date a year earlier.
    near = [((target - to_date(d)).days, d, pe) for d, pe in points
            if 0 <= (target - to_date(d)).days <= YEAR_AGO_SLACK_DAYS]
    if not near:
        return out
    _, day, pe_then = min(near)
    out["year_ago_date"], out["year_ago_PER"] = day, pe_then
    if pe_then <= 0:                       # the company was losing money a year earlier
        out["applies"] = out["rank_low"]
        return out
    closes = []
    for row in candle_rows or []:
        try:
            gap = (to_date(day) - to_date(row[0])).days
            if 0 <= gap <= PRICE_MATCH_DAYS:
                closes.append((gap, float(row[3])))
        except (ValueError, TypeError, IndexError):
            continue
    if not closes:
        return out
    close_then = min(closes)[1]
    if close_then <= 0:
        return out
    ratio = (close / per) / (close_then / pe_then)
    out["trailing_eps_ratio"] = round(ratio, 2)
    out["applies"] = out["rank_low"] and ratio >= EARNINGS_UP_RATIO
    return out


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) not in (3, 5):
        raise SystemExit("usage: us_valuation.py <pe_history.json> <closing date> [<close> <quote last_done>]")
    try:
        with open(sys.argv[1], encoding="utf-8") as fh:
            data = json.load(fh)
        close, last_done = (float(sys.argv[3]), float(sys.argv[4])) if len(sys.argv) == 5 else (None, None)
        out = valuation(data, to_date(sys.argv[2]).isoformat(), close, last_done)
    except (OSError, ValueError, TypeError, AttributeError) as e:
        print(json.dumps({"status": "error", "error": str(e)}, ensure_ascii=False))
        sys.exit(1)
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
