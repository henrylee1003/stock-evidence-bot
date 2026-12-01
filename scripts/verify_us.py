# Usage: python scripts/verify_us.py <us_quote.json> <us_web.json> <report.txt> [--scheduled]
# Description: Check a finished US daily report before it is shown.
#              1) The numeric block must match render_us.py output exactly
#                 (render_us.py itself checks the indices against us_web.json).
#              2) The news block must be 3 lines: headline, reason, source line.
#                 The date and link must be one item of the list that us_web.py
#                 fetched, so an invented article cannot pass. Headline and
#                 reason must hold no link or domain name. The single line
#                 NO_NEWS is accepted instead, so missing news never blocks the
#                 numbers.
# Input: Longbridge quote JSON, output of us_web.py (may be missing), report text (UTF-8).
# Output: "PASS" or "FAIL" + reasons. Exit code 0 / 1.
# Dependencies: Python 3.9+ standard library only

import json
import os
import re
import sys
import unicodedata

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from render_us import build, load_web  # noqa: E402

NO_NEWS = "📰 查無當日新聞"
# scheme://, www., a name ending in letters after a dot (evil.com), or an IP address
LINK = re.compile(r"://|www\.|[^\W_]\.[^\W\d_]{2,}|\d\.\d+\.\d", re.IGNORECASE)


def has_link(text):
    """True for a link or domain name, also in full-width or with invisible characters."""
    text = unicodedata.normalize("NFKC", text)
    plain = "".join(c for c in text if unicodedata.category(c) != "Cf")
    return bool(LINK.search(plain))


def check(quotes, web, report, scheduled):
    errors = []
    status, block, session = build(quotes, web, scheduled)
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

    if rest == [NO_NEWS]:
        return errors
    if len(rest) != 3:
        return errors + [f"news block must be 3 lines, got {len(rest)}"]
    headline, reason, source = rest
    if has_link(headline) or has_link(reason):
        errors.append("headline and reason must not contain a link or a domain name")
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
    listed = web["news"] if web and web["date"] == session.isoformat() else []
    if outlet != "鉅亨網" or (f"{int(mon)}/{int(day)}", url) not in listed:
        errors.append("news date and link are not an item of the us_web.py list")
    return errors


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    with open(args[0], encoding="utf-8") as fh:
        quotes = json.load(fh)
    web = load_web(args[1])
    with open(args[2], encoding="utf-8") as fh:
        report = fh.read()
    sys.stdout.reconfigure(encoding="utf-8")
    errors = check(quotes, web, report, "--scheduled" in sys.argv)
    if errors:
        print("FAIL")
        print("\n".join(errors))
        sys.exit(1)
    print("PASS")


if __name__ == "__main__":
    main()
