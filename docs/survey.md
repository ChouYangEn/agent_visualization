# 調查：營運一群 Claude Code agent 的工具（2026-12-18）

> 「實測」＝在 Claude Code 的雲端容器裡真的跑過指令；「讀文件」＝官方文件逐字讀過；「轉述」＝只看搜尋摘要或第三方文章，沒有驗證。
> 這個領域變化很快，半年前的比較文已經有一半過時（例如 Crystal、Vibe Kanban）。

## 要的東西（評分的尺）

擁有者的原話整理成八件事，每個工具都拿這八件來比：

| # | 要的 | 白話 |
|---|---|---|
| W1 | 看得到每個 agent 在幹嘛 | 一眼看出誰在跑、誰在等我、誰做完了、誰壞了 |
| W2 | 能看對話 | 點進去看它想了什麼、跑了什麼工具 |
| W3 | 改名字 | 給它一個人看得懂的名字，不是一串 id |
| W4 | 派任務、插話 | 給它新任務、在它做到一半時補一句 |
| W5 | 帶 prompt 的機器人當積木 | 寫好一次（prompt、模型、工具、輪數），需要時拖進來就用 |
| W6 | 團隊、工作桌、跟誰對接 | 一群機器人分工，各自在不同 worktree，做完交棒 |
| W7 | 省 token | 看得到每一隻花多少，能限制（模型、輪數、預算） |
| W8 | 好裝、Windows 能用、權限守得住 | 不用 bypass 權限，擁有者的電腦是 Windows |

## 總表

○＝做得到　△＝做得到一部分　×＝做不到　？＝不確定

| 工具 | 形式 | 授權 | 查證 | W1 | W2 | W3 | W4 | W5 | W6 | W7 | W8 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| **Claude Code Agent View**（`claude agents`） | 終端機畫面（官方，research preview） | 隨 Claude Code | 實測＋讀文件 | ○ | ○ | ○ | ○ | ○ | △ | △ | ○ |
| **Claude Code Agent teams** | 一個領頭 session 帶成員（官方，實驗） | 隨 Claude Code | 讀文件（舊） | △ | △ | △ | △ | ○ | ○ | × | △ |
| **Paperclip** | Node 伺服器＋React 網頁 | MIT | 實測到一半 | ？ | ？ | ？ | ○ | ？ | ○ | ○ | ？ |
| **Claude Squad** | 終端機（tmux＋worktree） | AGPL-3.0 | 轉述 | ○ | ○ | △ | ○ | × | △ | × | △ |
| **Vibe Kanban** | 網頁看板 | Apache-2.0 | 轉述＋npm 紀錄 | △ | △ | △ | △ | × | △ | × | ？ |
| **Conductor** | Mac app | 閉源 | 轉述 | ○ | ○ | ？ | ○ | × | △ | ？ | × |
| **Nimbalyst** | 桌面 app、看板 | 個人免費、閉源 | 轉述（作者自家文章） | ○ | ○ | ？ | ○ | ？ | △ | ？ | ？ |
| **Opcode**（舊名 Claudia） | 桌面 GUI、自訂 agent | AGPL-3.0 | 轉述 | △ | ○ | ？ | ○ | ○ | × | △ | ？ |
| **監看儀表板**（disler observability、agent-monitor 等） | 網頁／TUI，只看不控 | 各自不同 | 轉述 | ○ | △ | × | × | × | × | △ | ？ |

## 各工具重點

### 1. Claude Code Agent View（官方內建，最優先試）

**實測**：這個容器的 Claude Code 是 2.1.352，`claude agents --json` 直接列出正在跑的 session（pid、目錄、名字、狀態）。
`claude --help` 列出的相關指令與旗標：

| 想做的 | 指令 |
|---|---|
| 派一個機器人在背景做事 | `claude --bg --agent <機器人> -n <名字> "<任務>"`（`--bg` 立刻回來、印出 id） |
| 給它自己的工作桌 | 加 `-w <名字>`（`--worktree`：開一個 git worktree） |
| 看所有 agent | `claude agents`（全螢幕畫面）；`claude agents --json`（給程式用） |
| 看對話 | `claude attach <id或名字>`、`claude logs <id或名字>` |
| 停掉、移除、重開 | `claude stop <id>`、`claude rm <id>`、`claude respawn <id>` |

**讀文件**（[agent-view](https://code.claude.com/docs/en/agent-view)）：

- 狀態：Working（在跑）、Needs input（黃，等你回答或核准）、Idle（閒著）、Completed（綠）、Failed（紅）、Stopped（灰）。
  畫面分組：Pinned、Ready for review、Needs input、Working、Completed。
- 在畫面裡：`Space` 偷看（最後的輸出或它在問的問題）、在偷看面板裡打字按 Enter＝插話、`Ctrl+R` 改名、`Ctrl+T` 釘選、
  `Ctrl+X` 停掉（兩秒內再按一次＝從清單刪掉）、`Enter`／`→` 進入對話、`Alt+1`～`9` 直接跳到第幾個。
- 插話給正在跑的 session 會排隊；`/model`、`/effort`、`/rename`、`/usage` 立刻生效；`/stop` 停掉它。
- **一個 session 自己派出的 subagent 不會另外列一行**：要看 subagent 內部，還是得讀它的 jsonl 紀錄檔。
- 文件標明是 research preview，畫面與快捷鍵可能會改。

**機器人定義檔**（[sub-agents](https://code.claude.com/docs/en/sub-agents)）就是 W5 要的積木：`.claude/agents/<名字>.md`，
YAML frontmatter 寫 `name`、`description`（必填）、`tools`、`model`、`effort`、`maxTurns`、`color`、`isolation: worktree`、`omitClaudeMd`、`initialPrompt` 等，
內文就是它的 prompt。`claude --agent <名字>` 讓整個 session 用這個機器人的身分跑。**這個資料夾的 [robots/](../robots/) 就是照這個格式寫的。**

**缺的**：圖形介面（它是終端機畫面）、團隊與交棒（W6）、每一隻花多少錢（W7：文件只說能送 `/usage`，沒看到每個 session 的花費欄）。

### 2. Claude Code Agent teams（官方，實驗功能）

設 `CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS=1`。一個領頭 session 帶幾個成員，成員各自有 context、互相傳訊、共用任務清單，
可以用 tmux／iTerm2 分割視窗同時看。限制（讀 2026 年初的文件）：一個 session 一個團隊、不能巢狀、結束後接不回來、比較耗 token。
**最接近 W6 的官方做法**，但 agent 自己決定交給誰，人能插手的地方少。

### 3. Paperclip（最接近「營運一群機器人」）

- npm 套件 `paperclipai`，MIT，2026-03 上線，**2026-12-14 還在出新版**（npm 紀錄）。需要 Node.js 24.11 以上。
- 自稱「orchestrate AI agent teams to run a business」：公司、組織圖、目標、議題（issue）、專案、預算、人在關鍵點核准；
  agent 照「心跳」定時醒來看自己的工作佇列。它不取代 Claude Code，而是把 Claude Code、Codex 這類 agent 包進公司結構裡。
- `npx paperclipai up`：免設定、不用 LLM key，在本機起一個看板（預設 port 3100，內建 Postgres）。
- **實測到一半**：在容器裡裝好了、CLI 能跑，但內建 Postgres 不能用 root 啟動，被環境擋住（細節見 [trial-log.md](trial-log.md)）。
  畫面長什麼樣、W1～W3 做得怎樣，要在擁有者的電腦上試。
- 疑慮：它的「心跳」是**定時自己開工**，跟 mvpPipelineStudy「人按才開」的規矩相反；預算與組織圖正好是 mvp 刻意不做的機制。
  所以它很適合拿來**驗證「這些機制到底有沒有用」**。

### 4. Claude Squad（終端機、輕量）

tmux＋git worktree，一個 agent 一格，可以看、插話、暫停、推分支。支援 Claude Code、Codex、Aider。
**Windows 沒有原生版，要走 WSL**。沒有「機器人定義檔」的概念（W5），也看不到每一隻花多少。

### 5. Vibe Kanban（不建議當主力）

公司（Bloop）2026-04-10 倒閉；轉述指出 0.1.44 起專案頁的看板被拿掉、只剩匯出鍵。
npm 上社群版本還在出（0.1.45～0.1.48，最新 2026-12-05），但看板有沒有回來不確定；而且主程式從 Bloop 自己的 CDN 下載，CDN 一停就裝不起來。

### 6. 其他

- **Conductor**：Mac only、閉源，口碑好但擁有者是 Windows，跳過。
- **Nimbalyst**：看板式、個人免費、閉源；比較文多是它自己寫的，可信度打折。
- **Opcode**：桌面 GUI，有「自訂 agent」（很像 W5），但上游最後一次 push 看起來是 2025-10，不確定還有沒有在維護。
- **監看儀表板**：disler/claude-code-hooks-multi-agent-observability、jillBhatt26/agent-monitor、nyanko3141592/subagent-viewer 等。
  只看不控；靠 hooks 的只看得到開始與結束，靠 jsonl 的才看得到中間過程與 context 用量。可以搭配上面任何一個用。

## 這份調查目前的判斷

- **W1～W5 官方已經做到了**（Agent View＋定義檔），只是在終端機裡。如果擁有者用一週覺得終端機就夠，那就不用做 UI。
- **W6（團隊、交棒）跟 W7（每隻花多少、預算）是真正的缺口**。官方的 agent teams 跟 Paperclip 是兩種相反的答案：
  前者讓 agent 自己協調，後者用公司結構管。兩個都試過，才知道擁有者要的是哪一種。
- 如果最後要自己做，最薄的做法是：**疊在官方的 `claude --bg`／`claude agents --json`／定義檔上面**，只補圖形介面、交棒、花費。
  官方哪天補上了，就刪掉自己那一層，機器人跟資料照用。
- **2026-12-18 更新**：擁有者決定先做這一層的 MVP 試試看 → [app.md](app.md)（機器人工作室）。

## 來源

- 官方：[Agent view](https://code.claude.com/docs/en/agent-view)、[Subagents](https://code.claude.com/docs/en/sub-agents)、[Agent teams](https://code.claude.com/docs/en/agent-teams)、
  [Agent view 介紹文](https://claude.com/resources/articles/agent-view-in-claude-code)
- 比較文：[DEV：Best Tools for Managing Parallel AI Coding Agents in 2026](https://dev.to/stravukarl/best-tools-for-managing-parallel-ai-coding-agents-in-2026-14l8)、
  [agentpedia：Best Parallel Coding Agent Orchestrators 2026](https://agentpedia.codes/blog/best-parallel-coding-agent-orchestrators-2026)、
  [crystl：Best AI agent orchestration tools](https://crystl.dev/blog/best-ai-agent-orchestration-tools/)、
  [MindStudio：Vibe Kanban vs Paperclip vs Claude Code Dispatch](https://www.mindstudio.ai/blog/vibe-kanban-vs-paperclip-vs-claude-code-dispatch)、
  [Nimbalyst vs Conductor vs Vibe Kanban](https://nimbalyst.com/compare/nimbalyst-vs-conductor-vs-vibe-kanban/)
- Paperclip：[文件](https://paperclip.ing/docs)、[MindStudio：What is Paperclip](https://www.mindstudio.ai/blog/what-is-paperclip-zero-human-ai-company-framework)、
  [Dealroom 報導](https://dealroom.co/news/126802-paperclip-the-open-source-framework-turning-ai-agents-into-companies/)
- Vibe Kanban：[GitHub](https://github.com/BloopAI/vibe-kanban)、[jimmysong.io 條目](https://jimmysong.io/en/ai/vibe-kanban)
- Claude Squad：[README](https://raw.githubusercontent.com/smtg-ai/claude-squad/main/README.md)、[Homebrew](https://formulae.brew.sh/formula/claude-squad)
- Opcode：[GitHub](https://github.com/winfunc/opcode)
- 監看儀表板：[disler/claude-code-hooks-multi-agent-observability](https://github.com/disler/claude-code-hooks-multi-agent-observability)、
  [jillBhatt26/agent-monitor](https://github.com/jillBhatt26/agent-monitor)、[nyanko3141592/subagent-viewer](https://github.com/nyanko3141592/subagent-viewer)
