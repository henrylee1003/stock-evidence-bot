# Usage: python scripts/us_stock_data.py --new <TICKER>     create a run folder, print its path
#        python scripts/us_stock_data.py <run folder>        build stock_us.json from the saved tool results
# Description: US counterpart of tw_stock_data.py. Reads the Longbridge tool
#              results that the host saved verbatim in the run folder, validates
#              them and writes stock_us.json with ONE closing date (`as_of`):
#              technicals from finished sessions only, real traded 52-week
#              high/low, the current PE matched to that close with its source,
#              the 5-year position, the latest earnings facts, and the fixed
#              report sentences in `text` (including the one sentence that says a
#              small PE comes with higher earnings, when the data shows it).
#              When the real 52-week prices are still needed, the summary's
#              `next` gives the exact tool call.
# Input: <run>/quote.json and <run>/candles.json (required); if fetched,
#        <run>/pe_history.json, <run>/earnings_us.json, <run>/info.json,
#        <run>/raw_52w.json. See the trading-agents skill for each tool call.
# Output: <run>/stock_us.json and a short JSON summary on stdout. A field that
#         cannot be computed honestly is null. `failed` lists the parts
#         that could not be fetched or used.
# Dependencies: Python 3.9+ standard library only

import json
import os
import re
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from tw_stock_data import (DISCLAIMER, ROOT, TPE, Failure, md, new_run_folder,
                           pendulum_line, side_line, trend_lines, value_lines)
from us_technicals import technicals
from us_valuation import low_rank_with_higher_earnings, parse_number, valuation

FAILED_LABELS = {"valuation": "本益比 5 年位置", "earnings": "最新財報", "raw_52w": "52 週高低"}
TO_TRADITIONAL = str.maketrans({"财": "財", "报": "報", "营": "營", "净": "淨", "润": "潤", "业": "業"})
EARNINGS_FIELDS = [("operating_revenue", "營收", True), ("net_profit", "淨利", True), ("eps", "EPS", False)]
RAW_52W_JQ = ('(if type == "array" then . else (.candlesticks // .data // .items) end) as $r | '
              '[$r[] | select(.timestamp[0:10] >= "{start}" and .timestamp[0:10] <= "{end}")] as $w | '
              '{{from: "{start}", to: "{end}", count: ($w | length), first: $w[0].timestamp[0:10], '
              'last: $w[-1].timestamp[0:10], high: ($w | map(.high | tonumber) | max), '
              'low: ($w | map(.low | tonumber) | min)}}')


def load(folder, name):
    """(data, state): state is "ok", "absent" or "bad"."""
    path = os.path.join(folder, name)
    if not os.path.exists(path):
        return None, "absent"
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh), "ok"
    except (OSError, ValueError):
        return None, "bad"


def company_name(info):
    """Traditional-Chinese name when the tool gives one, else the English name."""
    first = info[0] if isinstance(info, list) and info else info
    if not isinstance(first, dict):
        return None
    for key in ("name_hk", "name_en"):
        value = str(first.get(key) or "").strip()
        if value:
            return value
    return None


def earnings_section(data):
    """Latest reported period and its headline numbers, as the tool gave them."""
    if not isinstance(data, dict) or not isinstance(data.get("indicators"), list):
        return None
    by_field = {i.get("field_name"): i for i in data["indicators"] if isinstance(i, dict)}
    currency = {"USD": "美元"}.get(str(data.get("currency", "")), str(data.get("currency", "")))
    items = []
    for field, label, in_100m in EARNINGS_FIELDS:
        value = parse_number((by_field.get(field) or {}).get("indicator_value"))
        if value is None:
            continue
        yoy = parse_number((by_field.get(field) or {}).get("yoy"))
        items.append({"label": label,
                      "value": round(value / 1e8, 2) if in_100m else value,
                      "unit": ("億" if in_100m else "") + currency,
                      "yoy_pct": round(yoy * 100, 2) if yoy is not None else None})
    period = str(data.get("report_txt") or data.get("report") or "").translate(TO_TRADITIONAL).strip()
    if not items or not period:
        return None
    return {"period": period, "items": items}


def real_52w(raw, window):
    """Real traded 52-week high/low, accepted only when the tool result covers
    exactly the script's window and shows no split inside it."""
    try:
        ok = (raw["from"] == window["from"] and raw["to"] == window["to"]
              and int(raw["count"]) == window["count"] and raw["first"] == window["first"]
              and raw["last"] == window["to"])
        high, low = float(raw["high"]), float(raw["low"])
    except (KeyError, TypeError, ValueError):
        return None
    if not ok or not 0 < low <= high:
        return None
    # Forward-adjusted prices differ from real ones only slightly unless a split happened.
    if not 0.8 <= high / window["adjusted_high"] <= 1.25 or not 0.8 <= low / window["adjusted_low"] <= 1.25:
        return None
    return high, low


def build(folder, now):
    quotes, state = load(folder, "quote.json")
    quote = quotes[0] if state == "ok" and isinstance(quotes, list) and quotes else {}
    symbol = str(quote.get("symbol") or "")
    if not symbol or parse_number(quote.get("last_done")) is None:
        raise Failure("not_found", "沒有這支美股，請確認代號。")
    ticker = symbol.split(".")[0]
    candles, state = load(folder, "candles.json")
    if state != "ok":
        raise Failure("data_failed", "股價資料沒有存好，請再抓一次。")
    try:
        price = technicals(candles, quote)
    except (ValueError, KeyError, IndexError, TypeError) as e:
        print(f"candles: {e}", file=sys.stderr)
        raise Failure("data_failed", "股價資料沒有通過檢查，請再抓一次。")

    info, _ = load(folder, "info.json")
    out = {"status": "ok", "fetched_at": now.isoformat(timespec="minutes"),
           "stock": {"id": ticker, "symbol": symbol, "name": company_name(info), "market": "us", "kind": "stock"},
           "as_of": price["date"], "failed": []}
    window = price.pop("window_52w")
    next_call = None
    if window["full"]:
        raw, state = load(folder, "raw_52w.json")
        if state == "absent":
            next_call = {
                "why": "需要沒有還原的實際成交價，才能算 52 週最高和最低",
                "tool": "Longbridge candlesticks",
                "params": {"symbol": symbol, "period": "day", "count": 270, "forward_adjust": False,
                           "trade_sessions": "intraday",
                           "_jq": RAW_52W_JQ.format(start=window["from"], end=window["to"])},
                "save_as": "raw_52w.json",
                "then": "run this script again on the same folder",
            }
        else:
            pair = real_52w(raw, window) if state == "ok" else None
            if pair:
                price["high_52w"], price["low_52w"] = pair
            else:
                out["failed"].append("raw_52w")
    out["price"] = price

    history, state = load(folder, "pe_history.json")
    if state == "ok" and isinstance(history, dict):
        try:
            out["valuation"] = valuation(history, price["date"], price["close"],
                                         parse_number(quote.get("last_done")), candles.get("rows"))
            # Low 5-year rank together with clearly higher trailing earnings.
            out["valuation"]["low_rank_with_higher_earnings"] = low_rank_with_higher_earnings(
                out["valuation"], history, price["close"], candles.get("rows"))
        except (ValueError, TypeError) as e:
            print(f"valuation: {e}", file=sys.stderr)
            out["failed"].append("valuation")
    else:
        out["failed"].append("valuation")
    earnings_raw, state = load(folder, "earnings_us.json")
    earnings = earnings_section(earnings_raw) if state == "ok" else None
    if earnings:
        out["earnings"] = earnings

    # A fund has neither earnings nor a PE: only price and trend are shown.
    v = out.get("valuation") or {}
    no_pe = v.get("PER") is None and not v.get("points")
    if state == "ok" and not earnings and "valuation" in out and no_pe:
        out["stock"]["kind"] = "etf"
        out.pop("valuation", None)
    elif not earnings:
        if no_pe:        # cannot tell a company from a fund
            raise Failure("data_failed", "財報和本益比資料沒有抓到，請再抓一次。")
        out["failed"].append("earnings")
    if out["failed"]:
        out["status"] = "partial"

    fund = out["stock"]["kind"] == "etf"
    time_parts = [f"股價到 {md(price['date'])} 收盤"]
    if earnings and not fund:
        time_parts.append(f"財報到 {earnings['period']}")
    labels = [FAILED_LABELS[k] for k in out["failed"]]
    text = {"data_time": "，".join(time_parts),
            "value": [] if fund else value_lines(out.get("valuation")),
            "cyclical": [],     # no cyclical block for US stocks
            "trend": side_line(price),
            "pendulum": pendulum_line(price),
            "missing": f"這次少了：{'、'.join(labels)}（資料抓取失敗）" if labels else None}
    if fund:
        title = " ".join(x for x in (out["stock"]["name"], ticker) if x)
        text["etf"] = ([f"【{title}】", "目前還不支援 ETF 的分析，這裡只列價格和走勢。",
                        f"資料時間：{text['data_time']}"]
                       + trend_lines(price, "美元") + [DISCLAIMER.replace("證據", "資料")]
                       + ([text["missing"]] if text["missing"] else []))
    out["text"] = text
    return out, next_call


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    args = sys.argv[1:]
    now = datetime.now(TPE)
    if len(args) == 2 and args[0] == "--new":
        ticker = args[1].upper().split(".")[0]
        if not re.fullmatch(r"[A-Z][A-Z0-9\-]{0,9}", ticker):
            raise SystemExit("ticker must look like MU or BRK-B")
        folder = new_run_folder(ticker, now)
        print(json.dumps({"run": os.path.relpath(folder, ROOT).replace(os.sep, "/")}, ensure_ascii=False))
        return
    if len(args) != 1 or not os.path.isdir(args[0]):
        raise SystemExit("usage: us_stock_data.py --new <TICKER> | us_stock_data.py <run folder>")
    folder = args[0]
    try:
        out, next_call = build(folder, now)
    except Failure as f:
        print(json.dumps({"status": "error", "reason": f.reason, "say": f.say}, ensure_ascii=False))
        sys.exit(1)
    with open(os.path.join(folder, "stock_us.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=2)
    summary = {"status": out["status"], "run": folder.replace(os.sep, "/"), "stock": out["stock"],
               "as_of": out["as_of"],
               "text": out["text"]}
    if next_call:
        summary["next"] = next_call
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    if next_call:
        # The same filter again without JSON escaping, ready to copy.
        print("_jq (copy exactly):")
        print(next_call["params"]["_jq"])


if __name__ == "__main__":
    main()
