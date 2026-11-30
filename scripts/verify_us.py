# Usage: python scripts/verify_us.py <us_quote.json> <us_sox.json|-> <report.txt> [--scheduled]
# Description: Check a finished US daily report before it is shown.
#              1) The numeric block must match render_us.py output exactly.
#              2) The SOX source (web search) must be dated on the US session
#                 date and come from an allowed site.
#              3) The news block must be 3 lines: headline, reason, source line
#                 with an allowed outlet, a date (session day or the next day,
#                 Taipei time) and a link on an allowed domain.
# Input: Longbridge quote JSON, SOX JSON (or "-" if none), report text (UTF-8).
# Output: "PASS" or "FAIL" + reasons. Exit code 0 / 1.
# Dependencies: Python 3.9+ standard library only

import json
import os
import re
import sys
from datetime import timedelta
from urllib.parse import urlparse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from render_us import build  # noqa: E402

NEWS_OUTLETS = {
    "經濟日報": ["udn.com"], "工商時報": ["ctee.com.tw"], "鉅亨網": ["cnyes.com"],
    "路透": ["reuters.com"], "彭博": ["bloomberg.com"], "CNBC": ["cnbc.com"],
}
SOX_SITES = ["nasdaq.com", "cnyes.com", "udn.com", "ctee.com.tw", "cnbc.com",
             "reuters.com", "bloomberg.com", "wsj.com", "marketwatch.com"]


def host_ok(url, domains):
    host = urlparse(url).hostname or ""
    return any(host == d or host.endswith("." + d) for d in domains)


def check(quotes, sox, report, scheduled):
    errors = []
    status, block, session = build(quotes, sox, scheduled)
    expected = block.split("\n")
    lines = [ln.rstrip() for ln in report.strip().split("\n")]
    if lines[:len(expected)] != expected:
        for n, (want, got) in enumerate(zip(expected, lines), 1):
            if want != got:
                errors.append(f"line {n} mismatch: want [{want}] got [{got}]")
        if len(lines) < len(expected):
            errors.append("report is shorter than the numeric block")
        return errors

    rest = [ln for ln in lines[len(expected):] if ln.strip()]
    if status != "ok":
        return ["closed/pending/failed report must not contain extra lines"] if rest else []

    if sox is not None:
        if sox.get("date") != session.isoformat():
            errors.append(f"SOX date {sox.get('date')} is not the session date {session}")
        if not host_ok(sox.get("url", ""), SOX_SITES):
            errors.append(f"SOX url not on an allowed site: {sox.get('url')}")

    if len(rest) != 3:
        return errors + [f"news block must be 3 lines, got {len(rest)}"]
    headline, reason, source = rest
    for m in re.finditer(r"VIX[^\d。，；]{0,8}(\d[\d,.]*\d|\d)", headline + "\n" + reason):
        if m.group(1) not in block:
            errors.append(f"VIX number {m.group(1)} in the news lines is not in the report")
    if not headline.startswith("📰 "):
        errors.append("news line 1 must start with '📰 '")
    if not reason.startswith("→ "):
        errors.append("news line 2 must start with '→ '")
    sm = re.match(r"^來源：(\S+) (\d{1,2})/(\d{1,2}) (https?://\S+)$", source)
    if not sm:
        return errors + ["news line 3 must be '來源：<outlet> M/D <url>'"]
    outlet, mon, day, url = sm.groups()
    if outlet not in NEWS_OUTLETS:
        errors.append(f"outlet '{outlet}' not in allowed list {list(NEWS_OUTLETS)}")
    elif not host_ok(url, NEWS_OUTLETS[outlet]):
        errors.append(f"link host does not belong to {outlet}")
    ok_days = {(session.month, session.day), ((session + timedelta(days=1)).month, (session + timedelta(days=1)).day)}
    if (int(mon), int(day)) not in ok_days:
        errors.append(f"news date {mon}/{day} is not the session day or the next day")
    return errors


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    with open(args[0], encoding="utf-8") as fh:
        quotes = json.load(fh)
    sox = None
    if args[1] != "-":
        with open(args[1], encoding="utf-8") as fh:
            sox = json.load(fh)
    with open(args[2], encoding="utf-8") as fh:
        report = fh.read()
    sys.stdout.reconfigure(encoding="utf-8")
    errors = check(quotes, sox, report, "--scheduled" in sys.argv)
    if errors:
        print("FAIL")
        print("\n".join(errors))
        sys.exit(1)
    print("PASS")


if __name__ == "__main__":
    main()
