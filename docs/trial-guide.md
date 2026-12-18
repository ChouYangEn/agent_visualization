# 試用指南（Windows）

> 照順序試，每試完一個就填 [scorecard.md](scorecard.md) 的那一欄。
> 全部用一個**沙盒專案**試，不要先拿真的專案。下面的路徑都是範例（`C:/work/sandbox-app`），換成你自己的。
> 指令前面標「PowerShell」或「WSL」，表示要在哪裡打。

## 0. 準備（10 分鐘；用腳本 1 分鐘）

> **最快**：`powershell -ExecutionPolicy Bypass -File .\trial\setup-sandbox.ps1` 一行做完下面全部，
> 然後直接照 [../trial/cheatsheet.md](../trial/cheatsheet.md) 做 A 段。下面是手動版。

做一個沙盒專案，讓機器人有東西可以做：

```powershell
# PowerShell
mkdir C:\work\sandbox-app; cd C:\work\sandbox-app
git init
"# sandbox-app`n一個用來試機器人的小專案。" | Out-File -Encoding utf8 README.md
git add .; git commit -m "init"
```

放幾個小檔案進去（例如一支有 bug 的 Python 小程式＋一支測試），讓機器人有任務可以做。也可以直接請 Claude 幫你生一個。

把這個 repo 的機器人複製進去：

```powershell
# PowerShell（在 sandbox-app 裡）
mkdir .claude\agents
copy <agent_visualization 的位置>\robots\*.md .claude\agents\
```

確認 Claude Code 夠新（Agent View 要新版）：

```powershell
claude --version
claude update
```

## A. Claude Code 內建：Agent View＋機器人（最先試，30 分鐘）

**要看的**：官方內建的功能夠不夠，不用裝任何東西。

1. 派三個機器人同時做事（每一行都會立刻回來）：

   ```powershell
   claude --bg --agent scout -n "偵察-bug" "tests 裡失敗的那一支，是哪段程式造成的？"
   claude --bg --agent scout -n "偵察-文件" "README 跟程式實際的行為有哪裡對不上？"
   claude --bg --agent builder -n "工人-修bug" -w fix-bug "修好 tests 裡失敗的那一支，只改必要的地方。"
   ```

   `-w fix-bug` 讓工人在自己的 worktree 做事（定義檔裡的 `isolation: worktree` 只在它被當 subagent 派出時有用）。

2. 打開總覽：`claude agents`。試這些：
   - `↑`／`↓` 選一隻，`Space` 偷看它最後在做什麼
   - 在偷看面板打一句話按 `Enter`＝插話（例如「先不要改測試檔」）
   - `Ctrl+R` 改名、`Ctrl+T` 釘選、`Enter` 進去看完整對話、`←`（空白輸入時）退出來
   - 對一隻送 `/usage`，看它花了多少
   - `Ctrl+X` 停掉一隻，兩秒內再按一次就從清單刪掉
   - `?` 看全部快捷鍵

3. **手動交棒**（模擬團隊）：偵察員做完 → 把它的結論貼給工人 → 工人做完 → 派審查員 → 最後派匯報員。

   ```powershell
   claude --bg --agent reviewer -n "審查-修bug" "任務：修好失敗的測試。工人的回報：<貼上>。請審查 fix-bug worktree 的改動。"
   claude --bg --agent reporter -n "匯報" "把以下結果整理給我：<貼上偵察、工人、審查的結論>"
   ```

4. 記下：哪一步最煩？（大概會是「手動貼結果交棒」跟「不知道總共花多少」——這就是缺口，記到評分表。）

## B.（選試）Claude Code Agent teams：讓 agent 自己協調

```powershell
$env:CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS = "1"
claude
```

然後跟它說：「組一個團隊：一個偵察、一個工人、一個審查，分工修好失敗的測試。」
**要看的**：它自己分工、互相傳訊的時候，你看得到多少、插得進手嗎？花的 token 跟 A 的手動交棒比起來多多少？
（Windows 上沒有 tmux，分割視窗那種同時看大概用不了；這點沒有驗證過。）

## C. Paperclip：用公司結構營運機器人（1 小時）

**要看的**：組織圖、目標、預算、核准，這些「營運」機制對你到底有沒有用。

1. 裝 Node.js 24.11 以上（Paperclip 要求）：

   ```powershell
   winget install OpenJS.NodeJS.LTS
   node -v   # 要 v24.11 以上
   ```

2. 起一個本機看板（不用設定、不用 LLM key）：

   ```powershell
   mkdir C:\work\paperclip-trial; cd C:\work\paperclip-trial
   npx paperclipai up --company-name "Sandbox Robots"
   ```

   照它印出來的網址打開（預設 `http://127.0.0.1:3100`）。

3. 照它的畫面與 [文件](https://paperclip.ing/docs) 接上 Claude Code 當員工，給它一個小目標（例如「修好 sandbox-app 失敗的測試」）。

4. **注意**：Paperclip 的 agent 會照「心跳」定時自己醒來做事（不是你按才開始），一開始把預算設很小、試完記得停掉（`Ctrl+C`）。
   想把資料放在指定的地方，起的時候加 `--data-dir C:\work\paperclip-trial\data`，試完整個資料夾刪掉就乾淨了。

## D.（選試）Claude Squad：終端機版，要 WSL（30 分鐘）

**要看的**：最輕量的「一格一個 agent」夠不夠用。

1. 沒有 WSL 的話，系統管理員 PowerShell：`wsl --install`，重開機後進 Ubuntu。
2. 在 WSL 裡裝 Claude Code、tmux、gh：

   ```bash
   sudo apt update && sudo apt install -y tmux gh
   ```

   Claude Code 照 [官方安裝說明](https://code.claude.com/docs/en/setup) 在 WSL 裡另外裝一份、登入一次。
3. 照 [Claude Squad 的 README](https://github.com/smtg-ai/claude-squad) 安裝（先讀過它的安裝腳本再跑），然後在沙盒專案裡打 `cs`。
   沙盒專案從 Windows 那邊看是 `/mnt/c/work/sandbox-app`。

## E.（選試）監看儀表板

如果 A 試完覺得「看不到 subagent 內部、看不到 context 用量」最痛，再試一個讀 jsonl 的監看工具，例如
[jillBhatt26/agent-monitor](https://github.com/jillBhatt26/agent-monitor)（說是 Windows 可用）。只看不控，可以跟 A 一起開。

## 試完之後

把 [scorecard.md](scorecard.md) 填完，然後跟 Claude 說「試完了，看評分表」。接下來要決定的只有一件事：
**現成的夠用（就用它），還是缺口大到值得自己做一層薄的（只補缺的）。**
