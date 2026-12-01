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

**本工具沒有下單功能。** Longbridge 那邊有，所以多加了鎖：Claude Code 擋下單和帳戶工具；Codex 只開 9 個行情和財報工具（要信任資料夾，也只管這個連線）。Claude Code 的鎖不會自動認得以後的新工具，在別的資料夾開對話時也管不到，所以還是不要同意交易權限。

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

## 每日排程（選用）

在 Claude Code 或 Codex 的排程功能裡，選這個 repo，指令填 `跑台股每日報告` 或 `跑美股每日報告（排程，加 --scheduled）`。建議時間：台股 18:00、美股 05:30（台北時間）。執行環境要能連網，美股還要能用 Longbridge。

這些 AI 不能代勞：

- **電腦上的排程**：電腦要開著。沒有人在旁邊按同意，所以網路等權限要自己先設好。
- **雲端排程**：看下面的「在雲端使用」。
- **Codex 完整版**：請在電腦上的 Codex 用。

## 在雲端使用（選用）

> **還沒在雲端測過。** 下面照 2026 年 11 月的官方文件寫，畫面可能會變。雲端直接選這個 repo，不用做「給 AI 的安裝步驟」。

### 先看這三件事

- **一次只選這一個 repo，也不要放進 Claude 的 Projects。** 不然下單的鎖不會生效。就算有鎖，登入 Longbridge 也不要同意交易權限。
- **雲端大多不會先問你同不同意。** 排程預設由另一個 AI 判斷能不能做。有時還是會停下來等你回答，沒收到報告就打開那次執行看看。
- **把用不到的連接器關掉。** 排程預設會帶上你所有的連接器，只留 Longbridge；只看台股就全部拿掉。

### Claude Code 雲端

這些 AI 不能代勞，要你自己做：

1. 用電腦網頁開 [claude.ai/code](https://claude.ai/code)（要付費方案），照畫面授權 GitHub，選這個 repo。
2. 在環境設定的 **Network access** 選 **Limited**，把網址貼進 **Allowed domains** 再存檔。不加就抓不到台股資料。

   看個股：

   ```text
   api.finmindtrade.com
   www.twse.com.tw
   www.tpex.org.tw
   www.taifex.com.tw
   ```

   要看大盤匯報，再加下面的網站。美股只用鉅亨網（`*.cnyes.com`）；其他是台股匯報找新聞用的，有些網站本來就會擋 AI：

   ```text
   *.udn.com
   ctee.com.tw
   *.ctee.com.tw
   *.cnyes.com
   *.reuters.com
   *.bloomberg.com
   ```

3. 想看美股：在[連接器頁面](https://claude.ai/customize/connectors)加入 Longbridge。它不用加進網址清單。
4. 開對話，輸入 `分析 2330`。設定好以後，手機 app 的 Code 也能用。

**每天自動跑**：

1. 到 [claude.ai/code/routines](https://claude.ai/code/routines) 新增排程，選這個 repo 和上面的環境，指令照「每日排程」填。
2. 用內建的每天時間，直接填當地時間。自己寫 cron 才要換成 UTC：台北 05:30 是**前一天** 21:30。
3. 先按 **Run now** 試跑，點進 **History** 打開那一次看內容。**沒有標 Error，不代表報告成功。**

要知道的事：

- 每次新對話都是全新的資料夾，`out/` 裡的報告不會留到下一次。
- 網頁報告：官方說排程可以發布，只有你看得到；一般雲端對話沒有寫清楚。大盤匯報本來就只有文字。
- 正常不會推東西到 GitHub。萬一看到 `claude/` 開頭的分支，不要合併。

### Codex 雲端

只建議看台股個股。

1. 建立環境並選這個 repo。關掉 **Enable all public internet access**，在 **Additional allowed domains** 加上面「看個股」的四個網址，再按 **Publish**。
2. 開對話，在 **Work in** 選 **Cloud** 和這個環境，輸入 `分析 2330`。

完整版的自訂角色官方只寫本機支援。美股和排程在 Codex 雲端能不能用，官方沒有說，請用電腦版。

## 已知限制

- 台股資料來自 FinMind、證交所、櫃買中心和期交所的免費公開介面，用太多次可能暫時被限制。資料介面（特別是鉅亨網）可能隨時改變或限制使用。
- 美股匯報的費半、新聞和核對都來自鉅亨網，抓不到時數字照給，並註明「未核對」。VIX 沒有第二來源可核對。
- 美股臨時宣布的提早收盤，工具不會知道，會說「還沒收盤」。
- 報告出來前，AI 有時會先說一兩句進度，看最後一則就好。
- Codex 版還沒有在真的 Codex 上測過。
- Codex 沒有私人網頁發布功能時，報告只會存成檔案。
- 數字可能延遲或出錯，重要的數字請再看一次官方來源。
- 大盤匯報會讀網路新聞，新聞裡的文字可能想騙 AI。看到它要做奇怪的事就拒絕。

## 聲明

這是整理公開資料的學習工具，不是投資建議。不保證正確、完整或即時，使用風險自負。作者不是持牌投資顧問，不提供個人化建議。

程式碼採 [MIT 授權](LICENSE)，不包含行情和新聞資料；資料的使用請遵守各資料商的條款。本專案與 Longbridge、FinMind、證交所、櫃買中心、期交所和鉅亨網都沒有關係。

研究角色的架構參考 [TradingAgents](https://github.com/TauricResearch/TradingAgents)，Marks 檢查的想法來自 Howard Marks《投資最重要的事》。本專案與它們都沒有關係。

## 給 AI 的安裝步驟

1. 檢查 `git --version` 和 Python 版本（3.9 以上，指令可能是 `python`、`python3` 或 `py -3`）。缺少就告訴使用者去哪裡安裝，然後停下。不要自行安裝系統軟體。
2. 如果目前資料夾已經是這個 repo，直接用。否則問使用者要放哪裡，再執行 `git clone https://github.com/henrylee1003/stock-evidence-bot.git`。目標資料夾已存在就停下來問，不要覆蓋或刪除。
3. 不需要安裝 Python 套件，也不需要 token。
4. 在 repo 資料夾執行 `python scripts/tw_stock_data.py 2330`。輸出的 `status` 是 `ok` 或 `partial` 才算台股可用。失敗就照實說，不要說裝好了。
5. 問使用者要不要看美股。要的話，請使用者照「連接 Longbridge」自己登入。不要代為登入、同意權限或索取密碼。
6. 最後告訴使用者：資料夾位置、測試結果、哪些還沒做，以及「請在這個資料夾開新對話，輸入：分析 2330」。

不要修改使用者的全域設定、放寬權限、建立排程，或碰 repo 以外的檔案。
