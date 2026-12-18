# trial/

試用要用到的東西。

| 檔 | 是什麼 |
|---|---|
| `cheatsheet.md` | A 段小抄：一步一步試 Claude Code Agent View＋四個機器人，每一步寫要看什麼 |
| `setup-sandbox.ps1` | 一行建好沙盒專案（複製 `sandbox-seed/`、`git init`、把 `../robots/` 放進 `.claude/agents/`）；不開任何 session、不覆蓋已存在的資料夾 |
| `sandbox-seed/` | 沙盒的內容：`calc.py`（埋了兩個 bug）、`test_calc.py`（4 支測試、2 支會失敗）、`README.md`（跟程式有兩處對不上） |

`setup-sandbox.ps1` 只用 ASCII 字元，Windows PowerShell 5.1 用 cp950 讀也不會壞。
