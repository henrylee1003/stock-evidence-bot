# Usage: python scripts/verify_tw.py <tw_data.json> <report.txt>
# Description: Check a finished Taiwan daily report before it is shown.
#              1) The numeric block must match render_tw.py output exactly.
#              2) The news block must be exactly 3 lines: headline, reason,
#                 source line with an allowed outlet, the report date, and a link
#                 on an allowed domain.
#              3) No extra lines beyond the numeric block + news block.
# Input: The JSON from tw_data.py and the full report text file (UTF-8).
# Output: "PASS" or "FAIL" followed by one reason per line. Exit code 0 / 1.
# Dependencies: Python 3.9+ standard library only

import json
import os
import re
import sys
from datetime import date
from urllib.parse import urlparse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from render_tw import render  # noqa: E402

# Outlet name -> allowed link domains
OUTLETS = {
    "經濟日報": ["money.udn.com", "udn.com"],
    "工商時報": ["ctee.com.tw", "www.ctee.com.tw"],
    "鉅亨網": ["news.cnyes.com", "cnyes.com"],
    "路透": ["reuters.com", "www.reuters.com"],
    "彭博": ["bloomberg.com", "www.bloomberg.com"],
}


def check(data, report):
    errors = []
    expected = render(data).split("\n")
    lines = [ln.rstrip() for ln in report.strip().split("\n")]

    # 1) Numeric block must be byte-for-byte identical.
    if lines[:len(expected)] != expected:
        for n, (want, got) in enumerate(zip(expected, lines), 1):
            if want != got:
                errors.append(f"line {n} mismatch: want [{want}] got [{got}]")
        if len(lines) < len(expected):
            errors.append("report is shorter than the numeric block")
        return errors

    rest = [ln for ln in lines[len(expected):] if ln.strip()]

    # Closed / failed reports carry no news.
    if data["status"] != "ok":
        if rest:
            errors.append("closed/failed report must not contain extra lines")
        return errors

    # 2) News block.
    if len(rest) != 3:
        return errors + [f"news block must be 3 lines, got {len(rest)}"]
    headline, reason, source = rest
    if not headline.startswith("📰 "):
        errors.append("news line 1 must start with '📰 '")
    if not reason.startswith("→ "):
        errors.append("news line 2 must start with '→ '")

    m = re.match(r"^來源：(\S+) (\d{1,2})/(\d{1,2}) (https?://\S+)$", source)
    if not m:
        return errors + ["news line 3 must be '來源：<outlet> M/D <url>'"]
    outlet, mon, day, url = m.groups()
    d = date.fromisoformat(data["date"])
    if outlet not in OUTLETS:
        errors.append(f"outlet '{outlet}' not in allowed list {list(OUTLETS)}")
    else:
        host = urlparse(url).hostname or ""
        if not any(host == dom or host.endswith("." + dom) for dom in OUTLETS[outlet]):
            errors.append(f"link host '{host}' does not belong to {outlet}")
    if (int(mon), int(day)) != (d.month, d.day):
        errors.append(f"news date {mon}/{day} is not the report date {d.month}/{d.day}")
    return errors


def main():
    with open(sys.argv[1], encoding="utf-8") as fh:
        data = json.load(fh)
    with open(sys.argv[2], encoding="utf-8") as fh:
        report = fh.read()
    sys.stdout.reconfigure(encoding="utf-8")
    errors = check(data, report)
    if errors:
        print("FAIL")
        print("\n".join(errors))
        sys.exit(1)
    print("PASS")


if __name__ == "__main__":
    main()
