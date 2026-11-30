---
name: marks-check
description: Howard Marks check for one stock (《投資最重要的事》), from script data only, with no media news - price vs value, what is already published and priced, market mood in numbers, permanent-loss risk. Use only when the user types /marks-check <stock> or explicitly asks for a Marks 檢查 on a stock. Taiwan and US stocks. Never a buy/sell rating.
---

# Marks 檢查

Lays out one stock through four questions from Howard Marks. It teaches a way of thinking for a stock-market beginner.

Argument: the stock (TW id/name or US ticker). If missing or unclear, ask one short question and stop.
Wording, evidence, and dates follow the **Report rules in AGENTS.md** and the **Writing rules** of the `trading-agents` skill (Step 2). This skill does not repeat them. Reply in Traditional Chinese.
Run every `python scripts/...` command with the Bash tool, one command per call, from the repo folder, with relative paths.
Scripts decide the numbers and the fixed sentences. Never compute a number or reword a line that a script gives in `text`.

## Step 1 - Data

Exactly Step 1 of the `trading-agents` skill (including its stops: unknown stock, ETF, data error), but for a US stock do not call `financial_statement`. Always fetch: the data script picks the closing date, so a run with another closing date is never reused. The result is `<run>` and the data file `<run>/stock.json` (TW) or `<run>/stock_us.json` (US).

No media news and no web search: launch no subagent, never search the web and never open a web page.

## Step 2 - Answer the four questions

Each answer is 1-3 plain sentences built only from the data file. If nothing supports a question, leave that question out.

- **價格 vs 價值**: the `text.value` lines, unchanged, then the `text.cyclical` lines, unchanged, if any. Add nothing.
- **大家已經知道什麼**: what is already published in the data file: the latest earnings and the latest monthly revenue (TW), each with its period, and how far the price has already moved: the 20-day return. Do not say why the price moved. If the data file does not have enough for this, leave the line out.
- **市場情緒**: the `text.pendulum` line, unchanged (it already puts plain words beside the numbers). Add no label and no reading of it.
- **永久虧損風險**: what in the data could make a loss permanent instead of temporary (the company losing money, revenue falling for months), kept apart from a normal price drop. Facts only.

## Step 3 - Check, then reply

Write the reply to `<run>/marks.txt`, then run:

```bash
python scripts/check_plain.py <run> --text marks.txt
```

If it prints `FAIL`, fix only the listed problems and check again. At most 2 retries. Do this silently: write no message to the user about the check, the problems or the fixing. Then send the reply; its first characters are 【.

```
【<名稱> <代號>｜Marks 檢查】
資料時間：<text.data_time>
價格 vs 價值：...
大家已經知道什麼：...
市場情緒：...
永久虧損風險：...
【提醒】這是整理好的證據，不是投資建議。要不要買賣由你自己決定。
```

The reply has no news, no links and no source list. The only allowed extra line is `text.missing` from the data script, unchanged, as the last line. No progress notes, no next-step menu, no mention of tools or errors.
