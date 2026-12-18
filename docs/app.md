# 機器人工作室（這個 repo 的 app）

> 疊在官方 Claude Code CLI 上的**一層薄 UI**：看得到每一隻在幹嘛、讀它的對話、改名、派工、插話、交棒、看花費。
> 2026-12-18 第一版（MVP）。截圖在 [screenshots/](screenshots/)，怎麼跑見 [../README.md](../README.md)「怎麼跑這個 app」。

![地板](screenshots/01-floor.png)

## 為什麼是「薄的一層」

[survey.md](survey.md) 的結論：W1～W5 官方的 Agent View（`claude agents`）＋機器人定義檔已經做到，只是在終端機裡；
真正的缺口是**圖形介面、交棒（W6）、每一隻花多少（W7）**。所以這個 app：

- **不自己開 agent、不自己存對話**：派工、插話、停、移除全部呼叫官方 CLI；狀態讀 `claude agents --json`；對話讀官方的 jsonl。
- **機器人用官方格式**（`.claude/agents/<名字>.md`）：這個 app 不在了，機器人照樣能用 `claude --agent` 派。
- **自己只記 CLI 沒有的**：別名、派工紀錄（哪個機器人、哪張桌子、原本的任務、團隊第幾棒、接自誰），在 `var/state.json`。刪掉只少了標籤。

官方哪天做了一樣的東西，整個 `app/` 刪掉就好，機器人跟對話都留著。

## 用到的官方指令

| 做什麼 | 指令（固定 argv、`shell=False`） | 什麼時候跑 |
|---|---|---|
| 看全部 agent | `claude agents --json --all`（舊版不吃 `--all` 就退回 `--json`） | 輪詢器：有人在看畫面每 3 秒，沒人看 30 秒；整個 server 只有一個 |
| 派工 | `claude --bg --agent <機器人> -n <名字> [-w <worktree>] [--permission-mode acceptEdits\|plan] "<任務>"` | **人按「開工」** |
| 接著說 | `claude --bg --resume <session-id> "<話>"`；還開著的先 `claude stop <id>` | **人按「送出」** |
| 停 | `claude stop <id>` | 人按 |
| 移除 | `claude rm <id>`（CLI 自己判斷安不安全；對話會留著） | 人按，要再確認一次 |
| 終端機輸出 | `claude logs <id>` | 打開抽屜的「終端機」分頁 |

讀的檔（只讀）：

| 檔 | 拿來做什麼 |
|---|---|
| `<claude home>/projects/<cwd slug>/<sessionId>.jsonl` | 對話、正在用的工具、最後一句話、token 與花費 |
| `<同上>/<sessionId>/subagents/agent-<id>.jsonl`＋`.meta.json` | 子 agent 的對話與花費（Agent View 不會把子 agent 列成一行） |
| `<專案>/.claude/agents/*.md`、`~/.claude/agents/*.md` | 機器人架 |
| 這個 repo 的 `robots/*.md` | 倉庫：按「複製到這個專案」才會寫進專案的 `.claude/agents/` |

會寫的檔：`var/state.json`（這個 app 的）、`var/tmp/`（呼叫 CLI 的暫存輸出）、按了「複製到專案」或「存檔」才會寫 `.claude/agents/*.md`。

## 畫面上的東西

| 東西 | 是什麼 |
|---|---|
| **工作桌** | 一個專案資料夾，或專案＋一個 worktree 名字（`claude -w <名字>`）。寫在 `config.toml` |
| **機器人架**（左邊） | 這個專案的、使用者層的、倉庫的機器人；拖到桌上＝打開派工對話框 |
| **位子**（桌上的卡） | 一隻 agent：頭像（機器人的顏色）、狀態圈（在做會轉、等你會閃）、現在在用的工具或最後一句話、花費、脈絡大小 |
| **大廳** | 不在任何一張桌子上的 session（例如你自己在終端機開的） |
| **帳本** | 今天花多少（照 API 牌價估算）、每個機器人花多少、價目表 |
| **抽屜**（點卡片） | 對話（工具呼叫收合、結果截斷）、子 agent、`claude logs`、資訊與花費；底下是插話、交棒、停、收起、移除 |
| **團隊**（左下） | 一串排好順序的機器人。拖到桌上＝派第一棒；每一棒做完，卡片上出現「交棒 → 下一隻」 |

狀態六種（＋兩種這個 app 自己的）：在做、等你、閒著、做完了、壞了、停了；起動中（剛派、CLI 清單上還沒出現）、不在清單（CLI 不再列它）。
CLI 給了看不懂的狀態字，畫面上顯示「看不懂」＋原字，不猜。

## 交棒怎麼走

1. 一隻做完 → 卡片上「交棒 → reviewer」（有團隊）或「交棒…」。
2. 對話框預先填好：下一隻機器人、桌子（團隊寫的，或沿用前一棒的）、任務草稿＝
   **原本的任務（永遠是第一棒的，不會一棒包一棒）＋前一棒的最後一段回報＋前一棒在哪張桌子**。
3. 人看過、改過，按「開工」才會開下一棒。**團隊永遠不會自己往下走。**

只傳「最後一段回報」而不是整段對話，是省 token 的主要設計：審查員拿到的是乾淨的 context。

## 架構（`app/`）

| 模組 | 做什麼 | 副作用 |
|---|---|---|
| `ids.py` | 所有名字與 id 的正則；任務文字開頭是 `-` 會補空白 | 無 |
| `config.py` | 讀 `config.toml`（沒有就讀範例）；環境變數 `AV_CONFIG`、`AV_HOME`、`CLAUDE_BIN`、`CLAUDE_CONFIG_DIR` 可以蓋過 | 無 |
| `cli.py` | **唯一呼叫 `claude` 的地方**：組 argv、`assert_safe()`、執行（輸出寫暫存檔，不等背景行程） | 跑 CLI |
| `agents.py` | 解析 `claude agents --json`、狀態字對照 | 無 |
| `transcripts.py` | 算 slug、找對話檔、增量摘要（token 依 message.id 去重）、整份對話給抽屜 | 無 |
| `pricing.py` | 價目表（可在 config 蓋過）、一則訊息的花費 | 無 |
| `robots.py` | 讀／寫機器人定義檔、複製倉庫 | 寫 `.claude/agents/` |
| `state.py` | `var/state.json`：派工紀錄、別名、收起來的 | 寫 `var/` |
| `floor.py` | 輪詢器＋把清單、紀錄、摘要組成一份快照；把 CLI 的 session 認回這裡的派工 | 寫 `var/state.json`（補 session id） |
| `handoff.py` | 交棒的任務草稿 | 無 |
| `actions.py` | 人按按鈕後做的事：預覽、派工、說話、停、移除、收起、改名、交棒草稿 | 跑 CLI |
| `server.py` | FastAPI；安全的三道門 | — |
| `demo.py` | `run.py --demo` 的假專案與假設定 | 寫 `var/demo/` |
| `web/` | Jinja2 一頁＋原生 JS／CSS（沒有 build step） | — |

### 認出「這是我剛派的那一隻」

2.1.352 的 `--bg` **會忽略 `--session-id`**（執行檔裡有 `warning: --bg manages the session id; ignoring --session-id`），
所以派工時拿不到 session id。這個 app 用自己的鑰匙（`d-xxxxxxxxxxxx`）記這一次派工，然後在 CLI 清單上依序找：

1. session id 一樣（`--bg` 的輸出裡如果有 UUID）
2. `--bg` 印出來的短 id 一樣，或是 session id 的開頭
3. 名字一樣（`-n` 給的）、開始時間在派工後 10 分鐘內、資料夾在同一個專案底下

所以**同一天內名字不能重複**（派工對話框會擋；不填名字就自動編號）。

## 安全

| 規則 | 在哪裡守 |
|---|---|
| 不准跳過權限：argv 裡出現 `--dangerously-*`、`bypassPermissions`、`dontAsk`、或 `--permission-mode` 後面不是 `acceptEdits`／`plan` 就拒絕執行 | `cli.assert_safe()`，每一次執行前；`tests/test_argv.py` |
| 定義檔寫了 `permissionMode: bypassPermissions`／`dontAsk` 的機器人：架上標紅、不能派；從畫面存的機器人永遠不寫 `permissionMode` | `robots.py`、`actions._plan()` |
| 權限模式只有三種（預設／acceptEdits／plan），人在每一次派工時選 | 派工對話框、`cli.PERMISSION_MODES` |
| 固定 argv、`shell=False`，不 join 字串 | `cli.run()`；`tests/test_utf8_io.py` 掃 `shell=` |
| Windows 上找到的是 `claude.cmd`／`.bat` 就拒絕（cmd.exe 會重新解析參數，交棒貼進來的回報裡有 `&` 就可能變成指令） | `cli.base_command()` |
| 名字、id、worktree 進路徑或 argv 前先過正則；任務文字開頭是 `-` 會補一個空白，CLI 才不會當成旗標 | `ids.py`；`tests/test_validation.py` |
| 只綁 127.0.0.1；Host 只收 `127.0.0.1:<port>`／`localhost:<port>`；有 Origin 就要是自己；`/api/` 全部要 `X-AV-Token`（每次起動隨機）；沒有 CORS；CSP 只准自己的 script | `server.py`；`tests/test_security.py` |
| 只有人按按鈕才會開 session 或接著說話；輪詢、預覽、交棒草稿都不會 | `actions.py`；`tests/test_e2e_fake.py::test_preview_changes_nothing` |
| 讀寫文字一律 UTF-8（擁有者的 Windows 是 cp950）；讀對話檔 `errors="replace"` | `tests/test_utf8_io.py` |
| 對話裡的文字（agent 寫的）放進網頁前一律跳脫 | `app.js` 的 `esc()` |

## 驗證過的 vs 要在你的電腦上確認的

**在 Claude Code 的雲端容器裡驗證過（Linux、Claude Code 2.1.352）**：

- `claude agents --json`（＋`--all`）不用終端機就能跑；欄位 `pid`、`cwd`、`kind`、`startedAt`（毫秒）、`sessionId`、`name`、`status`；看過的狀態字 `busy`、`idle`；`kind` 看過 `interactive`。
- `claude --help` 的說明：`--bg` 印出 attach／logs／stop／rm 用的 id；`--bg --resume <session-id>` 會接著同一個 session，**但它還在跑的話會開一個複本**；
  `stop`、`rm`（會刪它的 worktree，對話留著）、`logs`、`attach`、`respawn`；`--permission-mode` 的選項。
- 執行檔裡的字串：`--bg` 會忽略 `--session-id`；worktree 放在 `.claude/worktrees/`（`EnterWorktree` 的說明，`-w` 推定一樣）。
- 對話檔格式：一則 assistant 訊息的每個內容區塊各一行、共用 `message.id` 與 `usage`（不去重會算成好幾倍）；`cost-state` 行；
  子 agent 在 `<sessionId>/subagents/`，`.meta.json` 有 `toolUseId`、`description`、`agentType`、`model`。
- slug：`/home/…/x` → `-home-…-x`（每個非英數字元換成 `-`）。
- 整個 app 對**假的 claude**（`tools/fake_claude.py`）跑過：派工、上桌、讀對話與子 agent、改名、交棒、說話、先停再說、停、移除、壞掉、外面開的 session。
- 對**真的 CLI 與真的對話檔**唯讀跑過一次（這個容器自己的 session，沒有開新的）：它出現在大廳、`busy` 顯示成「在做」；
  76 個工具呼叫全部對上結果；3 個子 agent 從工具呼叫連得過去、對話讀得到。
  `cost-state` 記的花費（$4.17）比估算（主 session 約 $5.8、含子 agent $31）低很多：它只在某些時候寫、看起來也不含子 agent，
  所以畫面上標「不一定最新」，以估算為主。

**還沒驗證、要在擁有者的 Windows 上試的**（都有退路，試完請記進 [trial-log.md](trial-log.md)）：

| # | 假設 | 不對的話會怎樣 | 退路 |
|---|---|---|---|
| 1 | `claude --bg` 會印出 `claude attach <id>` 或單獨一個 id | 拿不到短 id | 用名字＋時間＋資料夾認（測過） |
| 2 | `agents --json` 對背景 session 會給短 id（欄位名叫 `id`／`shortId`／`short_id`…） | 同上 | 用 session id 的開頭或名字認（測過） |
| 3 | 背景 session 的狀態字：等你＝`waiting`／`needs_input`／`blocked`…、做完＝`completed`／`done`… | 卡片顯示「看不懂」＋原字 | 把看到的字加進 `app/agents.py` 的 `_MAP`（一行） |
| 4 | `claude stop／rm／logs` 在沒有短 id 時吃 session UUID | 停不下來，畫面會顯示 CLI 的錯誤 | 在終端機 `claude agents` 裡停 |
| 5 | `-w <名字>` 開在 `<專案>/.claude/worktrees/<名字>`；第二次 `-w` 同名會接著用同一個 worktree | 卡片可能被放到主桌而不是那張桌子；審查員看不到工人的改動 | 派工紀錄會記桌子，放桌子不靠路徑；交棒文字裡有前一棒的路徑 |
| 6 | 停掉的 session 用 `--bg --resume` 會在原地接著做，而且保留 `--agent` 的身分 | 接著說的那一輪可能不是用那個機器人的 prompt | 改用終端機 `claude attach <id>` |
| 7 | Windows 的 slug：`C:\work\sandbox-app` → `C--work-sandbox-app` | 找不到對話檔 | 算不中就掃整個 `projects/` 找 `<sessionId>.jsonl` |
| 8 | Windows 上用 `CREATE_NO_WINDOW` 呼叫 `claude --bg` 沒問題 | 背景 session 起不來 | `config.toml` 的 `hide_console = false` |
| 9 | `claude agents --json` 在 Windows 上 3 秒一次不會太吃 CPU | 風扇轉 | `poll_seconds` 調大 |
| 10 | `cost-state` 行（CLI 自己記的花費）會一直有；它的意思（只算主 session？算到哪一刻？） | 「CLI 自己記的」那個數字消失或對不上 | 估算照樣有；畫面上已標「不一定最新」 |

**CLI 做不到、所以這個 app 也沒做的**：

- **改名**：CLI 沒有給程式用的改名（只有 Agent View 裡的 `Ctrl+R`、session 裡的 `/rename`）。這裡的改名是**這個 app 自己的別名**，CLI 裡的名字不變（資訊分頁看得到兩個）。
- **在它做到一半時插話**：CLI 沒有非互動的插話方式（只有 Agent View 的偷看面板）。這裡只能「先停下來再接著說」，或照畫面上的 `claude attach <id>` 到終端機插話。
- **回答它的問題／核准權限**：同上，要到終端機 `claude attach`。卡片會變黃、閃，告訴你要去哪裡。

## 跟八件事（W1～W8）對照

| # | 要的 | 這個 app | 還缺 |
|---|---|---|---|
| W1 | 看得到每個在幹嘛 | 地板＋狀態圈＋現在在用的工具＋最後一句話；上面一排「在做／等你／做完／壞了」 | 狀態字還沒對過真的背景 session（上面 #3） |
| W2 | 能看對話 | 抽屜：對話、工具呼叫（收合、結果截斷）、子 agent 的對話、`claude logs` | 唯讀 |
| W3 | 改名字 | 別名（這個 app 的）；CLI 的名字在派工時用 `-n` 給 | 不會改到 CLI 那邊 |
| W4 | 派任務、插話 | 拖機器人到桌上、看 argv、按開工；做完的直接接著說；在跑的先停再說 | 跑到一半插話、回答問題要 `claude attach` |
| W5 | 機器人當積木 | 機器人架（專案／使用者層／倉庫）、拖拉、複製倉庫、從畫面新增或另存 | — |
| W6 | 團隊、工作桌、交棒 | 工作桌＝資料夾或 worktree；團隊＝一串機器人；交棒草稿帶原本的任務＋回報 | 線性、一棒一棒人按；沒有分支、平行、自動往下 |
| W7 | 省 token | 每隻、每個機器人、今天的估算；脈絡大小條；交棒只傳最後的回報 | 只看得到、限不住（沒有預算或自動停） |
| W8 | 好裝、Windows、權限 | `python run.py` 自己建 .venv；`--demo` 不花 token；不跳過權限 | 還沒在 Windows 上實際跑過 |

## 刻意不做的（先用用看再說）

- **自動往下一棒、排程、預算上限、核准流程**：mvpPipelineStudy 的經驗是每加一個機制都要付維護成本；先看手動交棒夠不夠。
- **在網頁上改設定（專案、桌子、團隊）**：改 `config.toml`；網頁只改機器人（因為那本來就是要給人寫的檔）。
- **即時推播（SSE／WebSocket）**：輪詢 2 秒、有變才重畫，夠用。
- **跨機器、多人**：只給本機的一個人用。

## 開發

```powershell
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest            # 約 5 秒；全部用假的 claude，不碰真的 ~/.claude
.venv\Scripts\python tools\screenshots.py # 重拍 docs/screenshots/（要 playwright）
```
