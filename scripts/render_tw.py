# Usage: python scripts/render_tw.py <tw_data.json> [--out=FILE]
# Description: Turn the JSON from tw_data.py into the fixed numeric block of the
#              Taiwan daily report. Numbers are only ever written by this script,
#              never typed by the model.
# Input: Path to the JSON file produced by tw_data.py.
# Output: The report header + numeric lines on stdout (UTF-8). For a closed
#         market or a fetch failure, a notice with no numbers instead.
# Dependencies: Python 3.9+ standard library only

import json
import os
import sys
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from tw_data import emit  # noqa: E402

WEEKDAY = "一二三四五六日"


def arrow(x):
    return "▲" if x > 0 else ("▼" if x < 0 else "—")


def signed(x, digits=1):
    return f"{x:+,.{digits}f}"


def header(d):
    return f"【台股 {d.month}/{d.day}（{WEEKDAY[d.weekday()]}）】"


def render(data):
    d = date.fromisoformat(data["date"])
    if data["status"] == "closed":
        return f"{header(d)}\n今日休市，無報告。"
    if data["status"] == "pending":
        return f"{header(d)}\n今天的收盤資料 16:30 後才有，請晚點再問。"
    if data["status"] != "ok":
        reasons = "；".join(data.get("errors", [])) or "unknown"
        return f"{header(d)}\n台股報告失敗：{reasons}"

    v = data["data"]
    t, o, x, i = v["taiex"], v["tpex"], v["tx"], v["institutional"]
    lines = [
        header(d),
        f"加權 {t['close']:,.2f} {arrow(t['change'])}{abs(t['change']):,.2f}（{t['pct']:+.2f}%） 成交 {t['turnover_100m']:,.0f} 億",
        f"櫃買 {o['close']:,.2f} {arrow(o['change'])}{abs(o['change']):,.2f}（{o['pct']:+.2f}%）",
        f"台指期 {x['close']:,.0f} {arrow(x['change'])}{abs(x['change']):,.0f}（{x['pct']:+.2f}%）",
        f"三大法人(億)：外資 {signed(i['foreign'])}｜投信 {signed(i['trust'])}｜自營 {signed(i['dealer'])}",
    ]
    return "\n".join(lines)


def main():
    with open(sys.argv[1], encoding="utf-8") as fh:
        data = json.load(fh)
    sys.stdout.reconfigure(encoding="utf-8")
    emit(render(data))


if __name__ == "__main__":
    main()
