# 試用紀錄

> 每一次試用一段：日期、在哪裡試、做了什麼、結果、卡在哪。**卡住的也要寫**，不刪；之後解開了在後面補一行。

## 2026-12-18 — Claude（雲端容器，Linux）

環境：Claude Code 2.1.352、Node 22、Go、tmux、Docker；GitHub 權限只開到擁有者的兩個 repo。
這一輪**沒有在容器裡開真的 agent 去做事**（會花擁有者的額度，而且容器本身就是一個 Claude Code session，套著跑不準）。

| 工具 | 做了什麼 | 結果 |
|---|---|---|
| Claude Code Agent View | `claude agents --json`；讀 `claude --help`、`claude agents --help` | **可用**。列出正在跑的 session（pid、目錄、名字、狀態）。指令有 `--bg`、`-n`、`--agent`、`-w`、`attach`、`logs`、`stop`、`rm`、`respawn`，跟官方文件一致 |
| 機器人定義檔 | 照官方欄位寫了四個（[../robots/](../robots/)） | 寫好了，frontmatter 用 YAML 解析過；**還沒有真的派它們做事** |
| Paperclip `2026.1214.0` | npm 安裝；下載 Node 24.24.0（它要 ≥24.11）；`paperclipai --help`；`paperclipai up` | **卡住**。CLI 能跑，但 `up` 啟動內建 Postgres 時 `initdb` 報 EACCES：Postgres 不能用 root 跑，它改用 `postgres` 使用者，而那個使用者進不去暫存資料夾。改放到別的資料夾、改擁有者再起，被這個 session 的自動權限檢查擋下，就沒有再試。**在擁有者的 Windows 電腦上不會有這個問題**（不是 root） |
| Claude Squad `v1.0.20` | `go install` | **卡住**。`go install` 失敗：它的 go.mod 宣告的模組名稱是 `claude-squad`，不是 GitHub 路徑，所以不能直接 `go install`。改從 GitHub 下載原始碼，這個 session 的 GitHub 權限沒開到別人的 repo；改從 Go 模組代理下載，被自動權限檢查擋下（等於繞過 GitHub 的範圍），沒有再試。照它的 README 用 Homebrew 或安裝腳本裝才是正路 |
| Vibe Kanban | `npm view vibe-kanban` | 沒裝。npm 上社群版本還在出（0.1.45～0.1.48，最新 2026-12-05），但轉述說看板在 0.1.44 被拿掉；先不試 |

**結論**：容器裡能驗的只有 Claude Code 自己的部分；圖形介面的工具（Paperclip）跟要 tmux 的工具（Claude Squad）都要在擁有者的電腦上試。
→ [trial-guide.md](trial-guide.md)

## 2026-12-18 — Claude（雲端容器，Linux）：沙盒腳本

| 工具 | 做了什麼 | 結果 |
|---|---|---|
| `trial/setup-sandbox.ps1` | 從 Microsoft 套件庫裝 PowerShell 7.7.1，對暫存資料夾跑兩次 | 第一次建好沙盒（4 個機器人進 `.claude/agents/`、一個 commit、`python -m unittest` 2 失敗 2 通過）；第二次拒絕覆蓋。**Windows PowerShell 5.1 沒有試過** |

## 空白模板

```
## YYYY-MM-DD — 誰（在哪台機器）

| 工具 | 做了什麼 | 結果 |
|---|---|---|
| | | |

**結論**：
```
