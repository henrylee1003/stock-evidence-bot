# Usage: python scripts/tw_data.py [YYYY-MM-DD] [--force-fallback] [--out=FILE]
# Description: Fetch Taiwan market close data (TAIEX, TPEx index, TX futures,
#              institutional net buy/sell) from official
#              sources (TWSE / TPEx / TAIFEX), falling back to FinMind. Every value
#              is checked against the target date; stale data is rejected.
# Input: Optional target date (default: today in Asia/Taipei).
# Output: JSON on stdout (and in FILE, UTF-8) with status ("ok" | "closed" | "pending" | "error"), values, and the
#         source + data date of each field.
# Dependencies: Python 3.9+ standard library only (no pip install needed)

import csv
import io
import json
import os
import sys
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone

TPE = timezone(timedelta(hours=8))
UA = {"User-Agent": "Mozilla/5.0"}
FINMIND = "https://api.finmindtrade.com/api/v4/data"


class StaleData(Exception):
    """Raised when a source has no data for the target date."""


def http_get(url, params=None, data=None, timeout=20):
    if params:
        url = url + "?" + urllib.parse.urlencode(params)
    body = urllib.parse.urlencode(data).encode() if data else None
    req = urllib.request.Request(url, data=body, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def num(s):
    return float(str(s).replace(",", "").strip())


def roc_to_date(s):
    # "115/11/17" -> date(2026, 11, 17)
    y, m, d = s.split("/")
    return date(int(y) + 1911, int(m), int(d))


def finmind(dataset, d, data_id=None, start=None):
    params = {"dataset": dataset, "start_date": (start or d).isoformat(), "end_date": d.isoformat()}
    if data_id:
        params["data_id"] = data_id
    res = json.loads(http_get(FINMIND, params))
    if res.get("status") != 200:
        raise StaleData(f"FinMind {dataset}: {res.get('msg')}")
    return res["data"]


# ---------- TAIEX close + turnover ----------

def taiex_official(d):
    res = json.loads(http_get("https://www.twse.com.tw/rwd/zh/afterTrading/FMTQIK",
                              {"date": d.strftime("%Y%m%d"), "response": "json"}))
    for row in res.get("data", []):
        if roc_to_date(row[0]) == d:
            close, chg = num(row[4]), num(row[5])
            return {"close": close, "change": chg, "pct": chg / (close - chg) * 100,
                    "turnover_100m": num(row[2]) / 1e8}
    raise StaleData("TWSE FMTQIK has no row for target date")


def taiex_finmind(d):
    rows = finmind("TaiwanStockPrice", d, "TAIEX", d - timedelta(days=10))
    today = [r for r in rows if r["date"] == d.isoformat()]
    if not today:
        raise StaleData("FinMind TAIEX has no row for target date")
    t = today[0]
    close, chg = t["close"], t["spread"]
    return {"close": close, "change": chg, "pct": chg / (close - chg) * 100,
            "turnover_100m": t["Trading_money"] / 1e8}


# ---------- TPEx index ----------

def tpex_official(d):
    rows = json.loads(http_get("https://www.tpex.org.tw/openapi/v1/tpex_index"))
    for r in rows:
        if r["Date"] == d.strftime("%Y%m%d"):
            close, chg = num(r["Close"]), num(r["Change"])
            return {"close": close, "change": chg, "pct": chg / (close - chg) * 100}
    raise StaleData("TPEx index has no row for target date")


def tpex_finmind(d):
    today = [r for r in finmind("TaiwanStockPrice", d, "TPEx", d - timedelta(days=10))
             if r["date"] == d.isoformat()]
    if not today:
        raise StaleData("FinMind TPEx has no row for target date")
    close, chg = today[0]["close"], today[0]["spread"]
    return {"close": close, "change": chg, "pct": chg / (close - chg) * 100}


# ---------- TX futures (near month, day session) ----------

def tx_official(d):
    raw = http_get("https://www.taifex.com.tw/cht/3/futDataDown",
                   data={"down_type": "1", "commodity_id": "TX",
                         "queryStartDate": d.strftime("%Y/%m/%d"),
                         "queryEndDate": d.strftime("%Y/%m/%d")})
    rows = list(csv.reader(io.StringIO(raw.decode("big5", errors="replace"))))
    # Columns: date, contract, month, open, high, low, close, change, pct, ..., session(17)
    day = [r for r in rows[1:]
           if len(r) > 17 and r[0] == d.strftime("%Y/%m/%d") and r[1] == "TX"
           and "/" not in r[2] and r[17].strip() == "一般"]
    if not day:
        raise StaleData("TAIFEX TX has no day-session row for target date")
    near = min(day, key=lambda r: r[2].strip())  # nearest contract month
    return {"close": num(near[6]), "change": num(near[7]),
            "pct": num(near[8].rstrip("%")), "contract": near[2].strip()}


def tx_finmind(d):
    rows = [r for r in finmind("TaiwanFuturesDaily", d, "TX")
            if r["date"] == d.isoformat() and r["trading_session"] == "position"
            and "/" not in r["contract_date"]]
    if not rows:
        raise StaleData("FinMind TX has no row for target date")
    near = min(rows, key=lambda r: r["contract_date"])
    close, chg = near["close"], near["spread"]
    return {"close": close, "change": chg, "pct": near["spread_per"],
            "contract": near["contract_date"]}


# ---------- Institutional investors (TWSE, unit: 100M TWD) ----------

def inst_official(d):
    res = json.loads(http_get("https://www.twse.com.tw/rwd/zh/fund/BFI82U",
                              {"type": "day", "dayDate": d.strftime("%Y%m%d"), "response": "json"}))
    if res.get("stat") != "OK" or res.get("date") != d.strftime("%Y%m%d"):
        raise StaleData("TWSE BFI82U has no data for target date")
    net = {row[0]: num(row[3]) / 1e8 for row in res["data"]}
    return {"foreign": net["外資及陸資(不含外資自營商)"] + net["外資自營商"],
            "trust": net["投信"],
            "dealer": net["自營商(自行買賣)"] + net["自營商(避險)"],
            "total": net["合計"]}


def inst_finmind(d):
    rows = [r for r in finmind("TaiwanStockTotalInstitutionalInvestors", d)
            if r["date"] == d.isoformat()]
    if not rows:
        raise StaleData("FinMind institutional has no row for target date")
    net = {r["name"]: (r["buy"] - r["sell"]) / 1e8 for r in rows}
    needed = ("Foreign_Investor", "Investment_Trust", "Dealer_self", "Dealer_Hedging")
    if any(k not in net for k in needed):     # a missing row is not zero
        raise StaleData("FinMind institutional is incomplete")
    out = {"foreign": net["Foreign_Investor"] + net.get("Foreign_Dealer_Self", 0),
           "trust": net["Investment_Trust"],
           "dealer": net["Dealer_self"] + net["Dealer_Hedging"]}
    out["total"] = out["foreign"] + out["trust"] + out["dealer"]
    return out


# ---------- Trading-day check ----------

def is_holiday(d):
    if d.weekday() >= 5:
        return True
    try:
        res = json.loads(http_get("https://www.twse.com.tw/rwd/zh/holidaySchedule/holidaySchedule",
                                  {"response": "json", "queryYear": d.year - 1911}))
        for row in res.get("data", []):
            # Rows look like ["2026-01-01", "中華民國開國紀念日", ...]
            if row[0] == d.isoformat() and "交易" not in row[1]:
                return True
    except Exception:
        pass  # If the schedule is unreachable, let the data checks decide.
    return False


def fetch(name, official, fallback, d, force_fallback):
    errors = []
    sources = [("FinMind", fallback)] if force_fallback else [("official", official), ("FinMind", fallback)]
    for label, fn in sources:
        try:
            val = fn(d)
            val["source"] = label
            val["date"] = d.isoformat()
            return val, None
        except Exception as e:  # network error or stale data -> try next source
            errors.append(f"{label}: {e}")
    return None, f"{name} failed ({'; '.join(errors)})"


def emit(text):
    """Print the result; with --out=FILE also save it as UTF-8."""
    for arg in sys.argv[1:]:
        if arg.startswith("--out="):
            path = arg[len("--out="):]
            os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
            with open(path, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(text + "\n")
    print(text)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    force_fallback = "--force-fallback" in sys.argv
    d = date.fromisoformat(args[0]) if args else datetime.now(TPE).date()

    if is_holiday(d):
        emit(json.dumps({"status": "closed", "date": d.isoformat()}, ensure_ascii=False))
        return

    out = {"status": "ok", "date": d.isoformat(), "data": {}, "errors": []}
    jobs = {"taiex": (taiex_official, taiex_finmind),
            "tpex": (tpex_official, tpex_finmind),
            "tx": (tx_official, tx_finmind),
            "institutional": (inst_official, inst_finmind)}
    for name, (off, fb) in jobs.items():
        val, err = fetch(name, off, fb, d, force_fallback)
        if val:
            out["data"][name] = val
        else:
            out["errors"].append(err)
    if out["errors"]:
        now = datetime.now(TPE)
        # Before 16:30 on the same day, missing data is expected, not a failure.
        if d == now.date() and (now.hour, now.minute) < (16, 30):
            out["status"] = "pending"
        else:
            out["status"] = "error"
    emit(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
