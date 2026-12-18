# agent_visualization

想要一個 UI 來「營運一群機器人」：看得到每個 agent 在幹嘛、能看對話、改名字、派任務，
把寫好 prompt 的機器人當積木拖進來，讓它們組隊、在不同工作桌（worktree）做事，而且省 token。

**這一輪不自己寫程式。** 先調查別人做了什麼、裝起來用用看，把「還差什麼」寫下來。
差的那一塊夠大，才考慮自己做；如果現成的已經夠用，這本身就是結論。

## 先讀哪個

| 檔 | 是什麼 |
|---|---|
| [docs/survey.md](docs/survey.md) | 調查：現在有哪些工具、各自做到你要的哪幾件事（2026-12-18） |
| [docs/trial-guide.md](docs/trial-guide.md) | 試用指南：在自己的 Windows 電腦上，一個一個裝起來試 |
| [docs/scorecard.md](docs/scorecard.md) | 評分表：每試完一個就填一欄，最後拿來決定要不要自己做 |
| [docs/trial-log.md](docs/trial-log.md) | 試用紀錄：已經試過什麼、結果、卡在哪裡 |
| [robots/](robots/) | 四個寫好的機器人（Claude Code 原生的 agent 定義檔），試用時直接複製進沙盒專案 |
| [trial/](trial/) | 試用的小抄、一行建沙盒的腳本、埋好 bug 的沙盒內容 |

## 從哪裡開始試

照 [trial/cheatsheet.md](trial/cheatsheet.md) 做，約 30 分鐘：一行建沙盒、派三個機器人、在 `claude agents` 裡看、插話、改名、交棒。

## 一句話結論（目前）

1. **Claude Code 內建的 Agent View（`claude agents`）已經做到一半**：背景跑、改名、看對話、插話、停掉都有。
   缺的是圖形介面、團隊、每一隻花多少 token。→ 先試它，成本最低。
2. **最接近「營運一群機器人」的是 Paperclip**（開源、MIT、把 agent 當公司員工：組織圖、目標、預算、核准）。→ 第二個試。
3. **Claude Squad** 是終端機版的多 agent 管理（tmux＋worktree），Windows 要走 WSL。→ 想要輕量的話試。
4. **Vibe Kanban** 的公司 2026-04 已經倒了，看板功能在 0.1.44 被拿掉；社群還在出版本，但不建議當主力。

## 跟 mvpPipelineStudy 的關係

兩個 repo 互相獨立，誰也不 import 誰。這裡試出來的東西（哪個機制真的有用、少了哪個會痛），
回頭寫進 mvpPipelineStudy 的 `docs/findings.md`，由擁有者決定要不要搬過去。

授權：[Apache 2.0](LICENSE)。
