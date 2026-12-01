---
name: trading-agents
description: Default stock analysis (TradingAgents, simple version) - analyst subagents run in parallel, then you list what the bull side and the bear side each look at, show where the valuation sits in the stock's own 5-year history and publish a beginner HTML report. Never a buy/sell rating. Use whenever the user asks to analyse one stock or asks about one stock in any wording - 分析 2303、聯電怎麼樣、MU 可以買嗎、幫我看旺矽. Taiwan (TWSE/TPEx) and US stocks. The full version with every role is a separate skill the user must invoke by name (/trading-agents-full). The Marks check is a separate skill (marks-check). Not for the overall market.
---

# TradingAgents 簡單分析

Follows TauricResearch/TradingAgents for the research part, with Claude only (no external API).
Simple version: the analysts are separate subagents; you, the host, do the later steps.
Goal: an objective analyst that lays out evidence for a stock-market beginner on a phone.

Wording, evidence, dates and scenarios follow the **Report rules in AGENTS.md**. This skill does not repeat them. Reply in Traditional Chinese.
Scripts decide the numbers and the fixed sentences. Never compute a number, type a 本益比, or reword a line that a script gives in `text`.
Run every `python scripts/...` command with the Bash tool, one command per call, from the repo folder, with relative paths (no `cd`, no `&&`, no redirection).

## Step 0 - Scope

- Stock unclear: ask one short question, then stop.
- The user asks about ONE aspect only (聯電籌碼怎樣, MU 營收如何): no subagents, no HTML, no run folder.
  - TW: run `python scripts/tw_stock_data.py <id or name>` (it prints the data and creates nothing) and answer from it.
  - US: call the Longbridge tool for that aspect and give the date of the data.
  - Reply with only this: `【<名稱> <代號>｜<面向>】`, then `資料時間：<text.data_time>`, then 3-5 short lines of facts, then the 【提醒】 line from the Output section.
- Otherwise run the steps below.

## Step 1 - Data

### Taiwan stock

```bash
python scripts/tw_stock_data.py <id or name> --run
```

It prints one JSON object: `status`, `run` (the new run folder), `stock`, `as_of` (the one closing date), `text`. Remember `run`; use it as `<run>` below. The data file is `<run>/stock.json`.

- `status` is `error`: reply with only its `say` sentence. Stop. Nothing was created.
- `stock.kind` is not `stock` (an ETF): reply with only the lines in `text.etf`, one per line, unchanged. Stop. No subagents, no HTML.
- `partial` is fine: go on. The script's `text.missing` line is used at the end.

### US stock

1. Call the Longbridge `quote` tool for `<TICKER>.US` with `_jq` `[.[] | {symbol, last_done, prev_close, timestamp}]`. If the result is empty or has no `last_done`, reply with only 「沒有「<使用者輸入>」這支股票，請確認代號。」 and stop.
2. Run `python scripts/us_stock_data.py --new <TICKER>` (Bash tool). It prints the new run folder `<run>`.
3. Write the quote result verbatim to `<run>/quote.json`. Then, in ONE message, call these Longbridge tools and write each result verbatim (UTF-8) to its file. If one of the last four fails, leave that file out.
   - `candlesticks`: symbol `<TICKER>.US`, period `day`, count `270`, forward_adjust `true`, trade_sessions `intraday`, `_jq` `(if type == "array" then . else (.candlesticks // .data // .items) end) as $r | {count: ($r | length), sum: {high: ($r | map(.high | tonumber) | add), low: ($r | map(.low | tonumber) | add), close: ($r | map(.close | tonumber) | add), volume: ($r | map(.volume | tonumber) | add)}, rows: ($r | map([.timestamp[0:10], .high, .low, .close, .volume]))}` -> `<run>/candles.json`
   - `valuation_history`: symbol `<TICKER>.US`, `_jq` `{date: .overview.date, current: .overview.metrics.pe.metric, count: (.history.metrics.pe.list | length), series: (.history.metrics.pe.list | map([.timestamp[0:10], .value]))}` -> `<run>/pe_history.json`
   - `financial_report_latest`: symbol `<TICKER>.US`, no `_jq` -> `<run>/earnings_us.json`
   - `static_info`: symbols `["<TICKER>.US"]`, `_jq` `[.[] | {symbol, name_hk, name_en}]` -> `<run>/info.json`
   - `financial_statement`: symbol `<TICKER>.US`, kind `IS`, report `qf`, periods `8` -> `<run>/statements_us.json`
4. Run `python scripts/us_stock_data.py <run>` (Bash tool). It writes `<run>/stock_us.json` and prints the same kind of JSON as the Taiwan script. If it prints `next`, make exactly that tool call (use the `_jq` printed under it), write the result verbatim to `<run>/raw_52w.json`, and run the script once more. If that tool call fails, write `{}` to that file and run the script once more.
   - `status` is `error`: fetch and write the files of step 3 once more and run the script again. Still `error`: reply with only its `say` sentence and stop.
   - `stock.kind` is `etf`: reply with only the lines in `text.etf`. Stop.

## Step 2 - Analysts (subagents, in parallel)

Stock analysis uses no media news and no web search: you and every subagent work only from the data file, the Longbridge data tools and the other roles' outputs. Never search the web or open a web page.

In ONE message, launch with the Agent tool:
- `ta-market-analyst` and `ta-fundamentals-analyst`: give stock name and code, market (TW/US), the closing date `as_of`, and the data file path (`<run>/stock.json` or `<run>/stock_us.json`). For a US stock also give `ta-fundamentals-analyst` `<run>/statements_us.json` if it exists.
- `ta-sentiment-analyst`: Taiwan stocks only (chip flows), same brief. Never launch it for a US stock.

Save each reply verbatim to `<run>/1_market.md`, `<run>/1_fundamentals.md`, `<run>/1_sentiment.md`.
If an analyst did not answer, go on without that section.

### Writing rules (this is the one place; the other skills and the agents point here)

- No media news, no web search, no links, and nothing remembered from outside the inputs, in any section, the headline or the chat reply. Every number comes from the data file, or for a US stock from a Longbridge data tool.
- Never say why a price moved, and do not say the cause is unknown or unconfirmed. Say only what the data shows.
- Checkable events come from the data: the next monthly revenue number, the next earnings release. Give a date for an event only when a data tool gives that date; otherwise name the event without a date.
- Moving-average and MACD values stay in the report's data table. In text copy the words of `text.trend` in the data file (for example 「高於 MA5，低於 MA20、MA60、MA120」); never work out a side yourself. Do not turn the 52-week high and low into a position percentage.
- Numbers of 1,000 or more take thousands separators (232,409 張). Quarters are written 「2026 Q3」 or 「Q3」, never 第三季.
- 循環股 / 盪鞦韆 wording appears only in the `text.cyclical` lines of a Taiwan stock. For a US stock never mention cycles; the script decides by itself whether `text.value` carries 「本益比小，是因為公司這陣子賺得多。」. Never write that sentence yourself.

## Step 3 - You list both sides

Using only the analyst reports and the data file:
1. 多方（看好的一方）看的是: 2-3 facts, with numbers from the data file.
2. 空方（看壞的一方）看的是: 2-3 facts, with numbers from the data file.
3. 情境: 2 scenarios, 「如果 <可以檢查的事>，代表 <什麼>」 (Report rules 5), using the checkable events of the Writing rules.

Do not weigh the two sides against each other. Do not include any Marks content (it lives in the `marks-check` skill).

## Step 4 - HTML report

1. Write `<run>/7_plain.json` (UTF-8, valid JSON):
   ```json
   {
     "headline": "一句白話重點：本益比在 5 年排 N%，以及最值得注意的一件事實",
     "sections": [{"id": "market", "text": "..."}],
     "new_terms": [{"term": "...", "lede": "...", "how": ["..."]}]
   }
   ```
   Section ids, in this order, leaving out any without evidence: `market`, `fundamentals`, `sentiment` (TW chip flows only), `bull`, `bear`, `scenarios`. There is no news section; the check rejects one.
   The script adds the 資料時間 line, the 5-year position card, the key data tables and the data source line. Do not write those.
   Each section: 2-4 short sentences, facts first, one everyday comparison where it helps. Copy numbers exactly from the data file (US: also from the fundamentals report); every other number is rejected. Keep jargon as is (RSI, 融資 ...) because the reader can tap it. Put jargon that is not in `data/glossary.json` into `new_terms`, explained in words only (no numbers).
2. Render (it checks the text first):
   ```bash
   python scripts/render_report_html.py <run> auto --simple
   ```
   If it prints `FAIL`, fix only the listed problems in `7_plain.json` and run it again. At most 3 retries. Do this silently: write no message to the user about the check, the problems or the fixing.
   On success it prints the saved file, the 資料時間 line and the title.
3. Publish that file as a private artifact, using the printed title. Do not edit the HTML by hand.

## Output (phone-friendly)

Write the whole reply below to `<run>/reply.txt`, run `python scripts/check_plain.py <run> --text reply.txt`, and fix only what it lists (at most 2 retries, silently). Then send exactly that text. The path in the 網頁沒發布成功 line is the relative `out/reports/...` path the script printed.

The whole chat reply is exactly this, nothing before it and nothing after it except the allowed last lines. Its first characters are 【. Write no text to the user at any earlier point of the run (no 「正在修」, no note about a check or a retry):

```
【<名稱> <代號>｜簡單分析】
資料時間：<the line the render script printed>
<text.value lines, unchanged>
<text.cyclical lines, unchanged, if any>
多方（看好的一方）看的是：<一句，名詞第一次出現時用括號短短解釋>
空方（看壞的一方）看的是：<一句>

白話詳細報告：<artifact URL>
想看 Marks 檢查：/marks-check <代號>
想看完整角色辯論：/trading-agents-full <代號>
【提醒】這是整理好的證據，不是投資建議。要不要買賣由你自己決定。
```

The two 想看 lines are always part of this reply (they stay even when the 白話詳細報告 line is left out). Never add them to an ETF reply (`text.etf`), a stock-not-found reply, or a one-aspect answer.

Allowed last lines, each only when it applies:
- `text.missing` from the data script, unchanged.
- An analyst subagent returned an error: one line 「這次少了：<面向>（資料抓取失敗）」. An analyst that simply had nothing to report is not a failure and gets no line.
- Publishing failed: leave out the 白話詳細報告 line and add one last line 「網頁沒發布成功，報告檔在：<the saved file the render script printed>」.
- No HTML after 3 retries: leave out the 白話詳細報告 line and add one last line 「這次沒有做出網頁報告。」

No progress notes, no mention of tools, plugins, hooks or errors. Apart from the two fixed 想看 lines, add no other next-step menu or offers. If the user asked 「可以買嗎」, the reply is the same; the 【提醒】 line already says the decision is theirs.
