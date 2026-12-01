# Usage: python scripts/us_web.py <us_quote.json> <us_web.json>
# Description: Get the web items of the US daily report from cnyes (an allowed
#              domain): the SOX close, a second copy of the Dow / S&P 500 / Nasdaq
#              closes to check the Longbridge numbers against, and the news
#              candidates of the session. An index is used only when it is dated
#              on the session date and stamped after the close. One part failing
#              never stops the others, and none of them stops the report.
# Input: the Longbridge quote JSON used by render_us.py.
# Output: <us_web.json> (an old file is removed first), and on screen "SOX ok" /
#         "SOX none", "INDEX ok" / "INDEX mismatch: <names>" / "INDEX unchecked:
#         <names>", then "NEWS <n>" and the candidates
#         (M/D HH:MM, url, title, summary), closing reports first. "NEWS none"
#         when there is no candidate.
# Dependencies: Python 3.9+ standard library only

import html
import json
import math
import os
import re
import sys
import threading
import time
import urllib.request
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from render_us import SYMBOLS, TPE, build, index_state, load_web  # noqa: E402
from us_calendar import close_time  # noqa: E402

QUOTE = "https://ws.api.cnyes.com/ws/api/v1/quote/quotes/{}?column=I,G,F"
HISTORY = "https://ws.api.cnyes.com/ws/api/v1/charting/history?symbol={}&resolution=D&quote=1"
CODES = {"SOX": "GI:SOX:INDEX", ".DJI.US": "GI:DJI:INDEX", ".SPX.US": "GI:INX:INDEX", ".IXIC.US": "GI:IXIC:INDEX"}
NEWS = "https://api.cnyes.com/media/api/v1/newslist/category/us_stock?limit=30&page={}&startAt={}&endAt={}"
MAX_NEWS = 25
STEP_SECONDS = 45      # hard limit for each index, and for all news pages together


def get(url):
    for attempt in (1, 2):       # one retry for a transient failure
        try:
            with urllib.request.urlopen(url, timeout=15) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception:
            if attempt == 2:
                raise
            time.sleep(2)


def start(fn, out):
    """Run fn(out) in a thread; finish() gives it a hard time limit."""
    def run():
        try:
            fn(out)
        except Exception as e:  # the report goes on without this part
            print(f"{type(e).__name__}: {e}", file=sys.stderr)
    t = threading.Thread(target=run, daemon=True)
    t.start()
    return t, out


def finish(job, deadline):
    t, out = job
    t.join(max(0, deadline - time.monotonic()))
    if t.is_alive():
        print("time limit reached", file=sys.stderr)
    return list(out)


def index_data(session, quote, history):
    """{close, prev, pct} of the session, or None when it is not that day's close."""
    q, h = quote["data"][0], history["data"]
    day = datetime.fromtimestamp(h["t"][0], timezone.utc).date()
    if day != session:
        return None
    hour, minute = map(int, close_time(session).split(":"))
    closed = datetime(session.year, session.month, session.day, hour, minute,
                      tzinfo=timezone(timedelta(hours=ny_offset(session))))
    stamp = datetime.fromtimestamp(q["200007"], timezone.utc).astimezone(closed.tzinfo)
    if stamp < closed or stamp.date() != session:
        return None
    # The prior close comes from the quote itself: the daily history can miss a day.
    close, prev, pct, bar = float(q["6"]), float(q["21"]), float(q["56"]), float(h["c"][0])
    if not all(math.isfinite(x) for x in (close, prev, pct, bar)) or prev <= 0:
        return None
    own = (close / prev - 1) * 100
    if abs(close - bar) > 0.01 or abs(own - pct) > 0.02:
        return None
    if prev == bar:          # the quote already rolled to the next session
        return None
    return {"close": close, "prev": prev, "pct": own}


def ny_offset(d):
    """Hours from UTC: -4 from the 2nd Sunday of March to the 1st Sunday of November."""
    mar = datetime(d.year, 3, 8).date()
    nov = datetime(d.year, 11, 1).date()
    start = mar + timedelta(days=(6 - mar.weekday()) % 7)
    end = nov + timedelta(days=(6 - nov.weekday()) % 7)
    return -4 if start <= d < end else -5


def news_items(session, out, fetch=get):
    """Candidates from the evening of the session to the next evening, Taipei time."""
    begin = datetime(session.year, session.month, session.day, 21, 0, tzinfo=TPE)
    end = begin + timedelta(days=1, seconds=-1)
    page = 1
    while page <= 10:          # pages already in `out` survive a later page failing
        d = fetch(NEWS.format(page, int(begin.timestamp()), int(end.timestamp())))["items"]
        for x in d["data"]:
            try:
                if begin.timestamp() <= x["publishAt"] <= end.timestamp():
                    out.append((x["publishAt"], int(x["newsId"]), clean(x["title"]), clean(x.get("summary"))[:200]))
            except Exception as e:  # skip one broken item
                print(f"item: {e}", file=sys.stderr)
        if page >= d.get("last_page", page):
            break
        page += 1


def top(items):
    rank = {"〈美股盤後〉": 0, "〈美股盤中〉": 1, "〈美股早盤〉": 2}
    return sorted(items, key=lambda x: (next((r for k, r in rank.items() if k in x[2]), 3), -x[0]))[:MAX_NEWS]


def clean(text):
    text = re.sub(r"<[^>]+>", " ", html.unescape(text or "")).encode("utf-8", "replace").decode("utf-8")
    return re.sub(r"\s+", " ", text).strip()


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    quote_path, web_path = sys.argv[1:3]
    old = load_web(web_path)
    if os.path.exists(web_path):
        os.remove(web_path)
    with open(quote_path, encoding="utf-8") as fh:
        quotes = json.load(fh)
    status, text, session = build(quotes)
    if status != "ok":
        print(text)
        return

    def index_job(code):
        return lambda out: out.append(index_data(session, get(QUOTE.format(code)), get(HISTORY.format(code))))

    deadline = time.monotonic() + STEP_SECONDS
    jobs = {name: start(index_job(code), []) for name, code in CODES.items()}
    news = start(lambda out: news_items(session, out), [])
    found = {name: (finish(job, deadline) or [None])[0] for name, job in jobs.items()}
    items = top(finish(news, deadline))

    sox = found.pop("SOX")
    # A second copy fetched earlier for this session stays, so a mismatch cannot vanish on a rerun.
    kept = old["index"] if old and old["date"] == session.isoformat() else {}
    web = {"date": session.isoformat(),
           "sox": sox and {"close": round(sox["close"], 2), "pct": round(sox["pct"], 2), "source": "鉅亨網"},
           "index": {**kept, **{k: {"close": v["close"], "prev": v["prev"]} for k, v in found.items() if v}},
           "news": []}
    lines = []
    for at, news_id, title, summary in items:
        t = datetime.fromtimestamp(at, TPE)
        day, url = f"{t.month}/{t.day}", f"https://news.cnyes.com/news/id/{news_id}"
        web["news"].append([day, url])
        lines += [f"{day} {t:%H:%M} {url}", f"  {title}", f"  {summary}"]
    bad, unchecked, small = index_state(quotes, web)
    bad += small
    names = dict(SYMBOLS)
    state = ("INDEX mismatch: " + "、".join(names[x] for x in bad) if bad else
             "INDEX unchecked: " + "、".join(names[x] for x in unchecked) if unchecked else "INDEX ok")
    with open(web_path, "w", encoding="utf-8") as fh:
        json.dump(web, fh, ensure_ascii=False)
    print("\n".join(["SOX ok" if sox else "SOX none", state, f"NEWS {len(items)}" if items else "NEWS none"] + lines))
    sys.stdout.flush()
    os._exit(0)      # do not wait for a thread stuck on a slow server


if __name__ == "__main__":
    main()
