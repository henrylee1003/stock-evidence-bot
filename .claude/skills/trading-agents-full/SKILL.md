---
name: trading-agents-full
description: Full TradingAgents analysis of one stock, with no media news - every role runs as a separate subagent (analysts, bull/bear debate 2 rounds, research manager, scenario analyst, 3-way permanent-loss check, Marks check). Never a buy/sell rating. Only when the user invokes /trading-agents-full.
disable-model-invocation: true
---

# TradingAgents 完整分析

Mirrors TauricResearch/TradingAgents for its research structure: specialised roles, independent views, a real multi-round debate, and layered checks. Every role is its own subagent; you are only the host. Do not add your own opinion to any role's output.
Goal: an objective analyst that lays out evidence and teaches Howard Marks《投資最重要的事》.

Argument: the stock (TW id/name or US ticker). If missing or unclear, ask one short question and stop.
Wording, evidence, dates and scenarios follow the **Report rules in AGENTS.md** and the **Writing rules** of the `trading-agents` skill (Step 2). This skill does not repeat them. Reply in Traditional Chinese.
Run every `python scripts/...` command with the Bash tool, one command per call, from the repo folder, with relative paths.
This takes several minutes. Write no text to the user while it runs: the only message is the final reply in Output, which starts with the analysis.

## Step 1 - Data

Exactly Step 1 of the `trading-agents` skill (including its stops: unknown stock, ETF, data error). The result is `<run>` and the data file `<run>/stock.json` (TW) or `<run>/stock_us.json` (US).

## Step 2 - Analyst team (parallel)

Exactly Step 2 of the `trading-agents` skill: `ta-market-analyst`, `ta-fundamentals-analyst` and, for a Taiwan stock only, `ta-sentiment-analyst`, in ONE message, replies saved to `<run>/1_*.md`. No news analyst, no media news and no web search, here or in any later step.
Below, "the reports" means: `<run>/1_market.md`, `<run>/1_fundamentals.md`, `<run>/1_sentiment.md` (TW) and the data file. Besides the files a step names, pass no other file to a role.

## Step 3 - Bull/bear debate (2 rounds, sequential)

Order: bull round 1 -> bear round 1 -> bull round 2 -> bear round 2.
For each turn launch `ta-bull-researcher` or `ta-bear-researcher` with: the reports, `<run>/2_debate.md` (if it exists), and the round number. Append each reply to `<run>/2_debate.md` before the next turn.

## Step 4 - Research manager (sets out what each side looks at)

Launch `ta-research-manager` with the reports and `<run>/2_debate.md`. Save to `<run>/3_plan.md`.

## Step 5 - Scenario analyst

Launch `ta-trader` with `<run>/3_plan.md` and the reports. Save to `<run>/4_trader.md`.

## Step 6 - Permanent-loss check (1 round, sequential)

Order: `ta-risk-aggressive` (暫時派) -> `ta-risk-conservative` (永久派) -> `ta-risk-neutral` (分辨派).
Give each: `<run>/4_trader.md`, `<run>/3_plan.md`, the reports, and `<run>/5_risk.md` (if it exists). Append each reply to `<run>/5_risk.md` before the next.

## Step 7 - Marks check

Launch `ta-portfolio-manager` with every file above. Save to `<run>/6_final.md`.

## Step 8 - Plain-language report (for a beginner)

1. Launch `ta-plain-writer` with: stock name and code, and the folder `<run>`. It writes `<run>/7_plain.json`. The report must stay short enough for a phone: the check enforces a length limit per card and for all cards together, and rejects facts repeated card after card.
2. Render (it checks the text first):
   ```bash
   python scripts/render_report_html.py <run> auto
   ```
   If it prints `FAIL`, launch a NEW `ta-plain-writer` with the Agent tool (never message the old one, never in the background), give it the printed problems and ask it to fix only those. At most 3 retries. Do this silently: write no message to the user about the check, the problems or the fixing.
   On success it prints the saved file, the 資料時間 line and the title.
3. Publish that file as a private artifact, using the printed title. Do not edit the HTML by hand.

## Output (phone-friendly)

Write the whole reply below to `<run>/reply.txt`, run `python scripts/check_plain.py <run> --text reply.txt`, and fix only what it lists (at most 2 retries, silently). Then send exactly that text. The path in the 網頁沒發布成功 line is the relative `out/reports/...` path the script printed.

The whole chat reply is exactly this, nothing before it and nothing after it except the allowed last lines. Its first characters are 【:

```
【<名稱> <代號>｜完整分析】
資料時間：<the line the render script printed>
<text.value lines, unchanged>
<text.cyclical lines, unchanged, if any>
多方（看好的一方）看的是：<一句，名詞第一次出現時用括號短短解釋>
空方（看壞的一方）看的是：<一句>

白話詳細報告（角色辯論和 Marks 檢查）：<artifact URL>
【提醒】這是整理好的證據，不是投資建議。要不要買賣由你自己決定。
```

Allowed last lines, each only when it applies:
- `text.missing` from the data script, unchanged.
- A subagent returned an error: its part is left out of the HTML, and one line 「這次少了：<card title of the role, without the part in brackets>（資料抓取失敗）」.
- Publishing failed: leave out the 白話詳細報告 line and add one last line 「網頁沒發布成功，報告檔在：<the saved file the render script printed>」.
- No HTML after 3 retries: leave out the 白話詳細報告 line and add one last line 「這次沒有做出網頁報告。」

No progress notes at any point, no next-step menu, no mention of tools, plugins, hooks or errors.
