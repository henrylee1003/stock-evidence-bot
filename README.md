# stock-evidence-bot

一個給股市新手的 AI 股票整理工具。它把數字和正反兩面的證據整理給你看，**不推薦買賣、不評等、不預測，也不會下單**。支援台股和美股。

## 安裝：把這段貼給 Claude Code 或 Codex

```text
幫我安裝這個工具，照 README 的「給 AI 的安裝步驟」做：https://github.com/henrylee1003/stock-evidence-bot
```

## AI 不能代勞，要你自己做的事

| 什麼時候 | 你要做什麼 |
|---|---|
| 安裝前 | 裝好 [Git](https://git-scm.com/)、[Python 3.9 以上](https://www.python.org/downloads/)，以及 Claude Code 或 Codex，並登入自己的帳號。 |
| repo 還是私人時 | 請擁有者先邀請你的 GitHub 帳號，接受邀請並登入 GitHub。 |
| 安裝和使用時 | 出現權限詢問時，看清楚內容再決定要不要同意。 |
| 裝完第一次 | 在下載好的資料夾開一個**新對話**，並選擇是否信任這個資料夾。舊對話看不到新技能。 |
| 想看美股 | 自己登入 Longbridge，步驟在下一段。只看台股可以跳過。 |
| 用 Codex 抓資料 | 本機預設不能連網。跳出詢問時，看清楚指令再決定要不要同意。 |
| 想每天自動收到大盤匯報 | 自己設定排程，步驟在「每日排程」。 |
| 用完整版 | 會叫很多個 AI 角色，很吃用量，先確認額度夠。 |
| 看完報告 | 買不買、賣不賣，由你自己決定。 |

密碼、驗證碼、API key 都不要貼給 AI，也不要放進這個資料夾。

### 連接 Longbridge（看美股才需要）

你需要一個已完成開戶流程的 Longbridge 帳號，或它的模擬帳戶。能不能用，看你的地區和帳號權限。

- **Claude Code**：到 [claude.ai 的連接器頁面](https://claude.ai/customize/connectors)，用你的 Claude 帳號登入，再加入 Longbridge。官方說這個連接器不能下單，但**可能讀得到你的帳戶資料**。不要改用 `claude mcp add`，那種連線有下單功能。
- **Codex**：先信任這個資料夾，再自己執行 `codex mcp login longbridge`，在瀏覽器登入。桌面版 Codex 如果沒有 `codex` 指令，就在設定的 MCP 頁面登入。
- **中國大陸帳號**：官方另有網址 `https://mcp.longbridge.cn`，Codex 要自己改 `.codex/config.toml`。

登入時如果列出權限，**只同意行情和財報這類讀取權限，不要同意下單或交易。**

**本工具沒有下單功能。** Longbridge 那邊有，所以多加了鎖：Claude Code 用 `.claude/settings.json` 擋下單和帳戶工具；Codex 用 `.codex/config.toml` 只開 9 個行情和財報工具（要信任資料夾才生效，也只管這個連線）。Longbridge 以後如果新增工具，Claude Code 的名單不會自動更新，所以登入時還是不要同意交易權限。

## 怎麼用

在這個資料夾開對話，直接打字：

| 想看什麼 | Claude Code | Codex |
|---|---|---|
| 一支股票（簡單版） | `分析 2330` | `分析 2330` |
| 一支股票（完整角色辯論，會花好幾分鐘） | `/trading-agents-full 2330` | `$trading-agents-full 2330` |
| Howard Marks 檢查 | `/marks-check 2330` | `$marks-check 2330` |
| 台股大盤 | `今天大盤怎樣` | `今天大盤怎樣` |
| 美股大盤 | `昨晚美股怎樣` | `昨晚美股怎樣` |

HTML 報告會存在 `out/reports/`。

## 給 AI 的安裝步驟

1. 檢查 `git --version` 和 Python 版本（3.9 以上，指令可能是 `python`、`python3` 或 `py -3`）。缺少就告訴使用者去哪裡安裝，然後停下。不要自行安裝系統軟體。
2. 如果目前資料夾已經是這個 repo，直接用。否則問使用者要放哪裡，再執行 `git clone https://github.com/henrylee1003/stock-evidence-bot.git`。目標資料夾已存在就停下來問，不要覆蓋或刪除。
3. 不需要安裝 Python 套件，也不需要 token。
4. 在 repo 資料夾執行 `python scripts/tw_stock_data.py 2330`。輸出的 `status` 是 `ok` 或 `partial` 才算台股可用。失敗就照實說，不要說裝好了。
5. 問使用者要不要看美股。要的話，請使用者照「連接 Longbridge」自己登入。不要代為登入、同意權限或索取密碼。
6. 最後告訴使用者：資料夾位置、測試結果、哪些還沒做，以及「請在這個資料夾開新對話，輸入：分析 2330」。

不要修改使用者的全域設定、放寬權限、建立排程，或碰 repo 以外的檔案。

## 每日排程（選用）

在 Claude Code 或 Codex 的排程功能裡，選這個 repo，指令填 `跑台股每日報告` 或 `跑美股每日報告（排程，加 --scheduled）`。建議時間：台股 18:00、美股 05:30（台北時間）。執行環境要能連網，美股還要能用 Longbridge。

這些 AI 不能代勞：

- **電腦上的排程**：電腦要開著。沒有人在旁邊按同意，所以網路等權限要自己先設好。
- **雲端排程**：自己授權 GitHub、開放網路，並連上 Longbridge。
- **Codex 完整版**：自訂角色只支援電腦上的 Codex。

## 已知限制

- 台股資料來自 FinMind、證交所和櫃買中心的免費公開介面，用太多次可能暫時被限制。
- 美股大盤的排程曾出現問題，原因還沒找到。手動詢問不受排程影響。
- Codex 版還沒有在真的 Codex 上測過。
- Codex 沒有私人網頁發布功能時，報告只會存在電腦裡。
- 數字可能延遲或出錯，重要的數字請再看一次官方來源。

## 聲明

這是整理公開資料的學習工具，不是投資建議。資料的使用請遵守各資料商的條款。
研究角色的架構參考 [TradingAgents](https://github.com/TauricResearch/TradingAgents)，Marks 檢查的想法來自 Howard Marks《投資最重要的事》。本專案與它們都沒有關係。
