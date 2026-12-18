# agent_visualization

想要一個 UI 來「營運一群機器人」：看得到每個 agent 在幹嘛、能看對話、改名字、派任務，
把寫好 prompt 的機器人當積木拖進來，讓它們組隊、在不同工作桌（worktree）做事，而且省 token。

這個 repo 有兩部分：

1. **調查＋試用**（先做的）：別人做了什麼、裝起來用用看、還差什麼。→ [docs/survey.md](docs/survey.md)
2. **機器人工作室**（2026-12-18 第一版）：調查的結論是官方 Claude Code 已經做到一半，缺的是圖形介面、交棒、花費，
   所以做了**疊在官方 CLI 上的一層薄 UI**，只補缺的那一塊。官方哪天補上了，刪掉這層就好，機器人跟對話照用。→ [docs/app.md](docs/app.md)

![機器人工作室的地板](docs/screenshots/01-floor.png)

## 怎麼跑這個 app

需要 Python 3.11 以上。Windows PowerShell：

```powershell
cd <agent_visualization 的位置>

# 1. 先玩 demo：假的 claude、假的專案，不花任何 token
python run.py --demo
#    第一次會自己建 .venv、裝套件，然後打開 http://127.0.0.1:8791/
#    把左邊的機器人拖到桌上 → 寫任務 → 按「開工」；做完按「交棒 → 下一隻」
#    （python 叫不到的話用 py run.py --demo）

# 2. 接真的 claude（建議先用沙盒專案：trial\setup-sandbox.ps1 一行建好）
copy config.example.toml config.toml
notepad config.toml        # 把 [[projects]] 的 path 改成你的專案，例如 C:/work/sandbox-app
python run.py              # Ctrl+C 結束
```

想自己管 venv 的話（跟上面等價）：

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
copy config.example.toml config.toml
.venv\Scripts\python run.py          # 已經在 venv 裡就不會再建一次
# 打開 http://127.0.0.1:8791/
```

注意：

- 要用**原生版的 `claude.exe`**（`claude install` 或官方安裝說明）。npm 裝的 `claude.cmd` 會被拒絕：批次檔會讓 cmd.exe 再解析一次參數，不安全。
- 只綁 `127.0.0.1`，別台電腦連不進來。網頁要的 token 每次起動都換。
- **只有你按「開工」或「送出」才會開始花 token**。輪詢、預覽、交棒草稿都不花。
- 很多 CLI 行為還沒在 Windows 上確認過，清單在 [docs/app.md](docs/app.md)「驗證過的 vs 要在你的電腦上確認的」。

## 先讀哪個

| 檔 | 是什麼 |
|---|---|
| [docs/app.md](docs/app.md) | 機器人工作室：用了哪些官方指令、架構、安全、哪些還沒驗證、跟八件事的對照 |
| [docs/survey.md](docs/survey.md) | 調查：現在有哪些工具、各自做到你要的哪幾件事（2026-12-18） |
| [docs/trial-guide.md](docs/trial-guide.md) | 試用指南：在自己的 Windows 電腦上，一個一個裝起來試 |
| [docs/scorecard.md](docs/scorecard.md) | 評分表：每試完一個就填一欄（機器人工作室也有一欄） |
| [docs/trial-log.md](docs/trial-log.md) | 試用紀錄：已經試過什麼、結果、卡在哪裡 |

## 資料夾

| 資料夾 | 是什麼 |
|---|---|
| [app/](app/) | 機器人工作室的程式（Python＋FastAPI＋原生 JS，沒有 build step） |
| [robots/](robots/) | 四個寫好的機器人（Claude Code 原生的 agent 定義檔），app 裡的「倉庫」 |
| [tools/](tools/) | 假的 claude（測試與 demo 用）、拍截圖的腳本 |
| [tests/](tests/) | pytest（全部用假的 claude，不碰真的 `~/.claude`） |
| [trial/](trial/) | 試用的小抄、一行建沙盒的腳本、埋好 bug 的沙盒內容 |
| [docs/](docs/) | 調查、試用指南、評分表、試用紀錄、app 的說明、截圖 |
| `run.py` | 起 app（`--demo` 用假的 claude） |
| `config.example.toml` | 設定範例；複製成 `config.toml`（不進版控）再改 |

## 一句話結論（調查）

1. **Claude Code 內建的 Agent View（`claude agents`）已經做到一半**：背景跑、改名、看對話、插話、停掉都有。
   缺的是圖形介面、團隊、每一隻花多少 token。→ 先試它，成本最低。
2. **最接近「營運一群機器人」的是 Paperclip**（開源、MIT、把 agent 當公司員工：組織圖、目標、預算、核准）。→ 第二個試。
3. **Claude Squad** 是終端機版的多 agent 管理（tmux＋worktree），Windows 要走 WSL。→ 想要輕量的話試。
4. **Vibe Kanban** 的公司 2026-04 已經倒了，看板功能在 0.1.44 被拿掉；社群還在出版本，但不建議當主力。
5. 缺的那一塊（圖形介面、交棒、花費）→ 這個 repo 的**機器人工作室**，疊在 1. 上面。

## 跟 mvpPipelineStudy 的關係

兩個 repo 互相獨立，誰也不 import 誰（授權也不同）。這裡試出來的東西（哪個機制真的有用、少了哪個會痛），
回頭寫進 mvpPipelineStudy 的 `docs/findings.md`，由擁有者決定要不要搬過去。

授權：[Apache 2.0](LICENSE)。
