# CLAUDE.md — agent_visualization

先讀 [README.md](README.md)，改 app 之前再讀 [docs/app.md](docs/app.md)。

## 這是什麼

兩部分：

1. **調查＋試用**：找出「營運一群 Claude Code agent 的 UI」現在有誰做、做到哪，把「還差什麼」寫下來。
2. **機器人工作室**（`app/`，擁有者 2026-12-18 決定做 MVP）：**疊在官方 Claude Code CLI 上的一層薄 UI**，只補官方缺的
   （圖形介面、交棒、每一隻花多少）。官方做了一樣的東西，就整個刪掉這一層；機器人與對話都是官方格式，不受影響。

## 慣例

- 文件、註解、畫面文字用**繁體中文**；commit 標題與內文用英文，標題寫「為什麼」。
- 調查要分清楚「**實際裝起來試過**」跟「**只看 README／文章**」，表格裡要標出來。來源一律附連結。
- **範例一律虛構**（`sandbox-app`、`C:/work/…`、`C:/Users/me/…`）：真實專案的名稱、路徑、內容、個人信箱都不進版控
  （`tests/test_public_ready.py` 守著）。`config.toml` 可以有真路徑，它不進版控。
- **權限**：機器人定義檔不准寫 `permissionMode: bypassPermissions` 或 `dontAsk`，試用指南也不教 `--dangerously-skip-permissions`。
- 不 import mvpPipelineStudy 或任何其他 repo，也不複製它的程式（授權不同：那邊是 PolyForm Noncommercial，這裡是 Apache-2.0）；兩邊只靠文件互通。

## app 的規矩（改 `app/` 之前）

細節與理由在 [docs/app.md](docs/app.md)。

- **薄的一層**：狀態讀 `claude agents --json`、對話讀官方 jsonl、機器人讀 `.claude/agents/*.md`。不自己開 agent、不另存對話、不發明機器人格式。
  這個 app 自己只記 CLI 沒有的（別名、派工紀錄），在 `var/state.json`。
- **只有人按按鈕才會開始花錢**：開 session（`dispatch`）與接著說（`talk`）只從人按的端點進來。
  團隊只「提議」下一棒，**不准自己往下走**；輪詢、預覽、交棒草稿都不准呼叫會花錢的指令。
- **永遠不跳過權限**：不准出現 `--dangerously-skip-permissions`、`--allow-dangerously-skip-permissions`、`bypassPermissions`、`dontAsk`。
  權限模式只有預設／`acceptEdits`／`plan`，人在每一次派工時選。`cli.assert_safe()` 在每一次執行前檢查。
- **呼叫 `claude` 只在 `app/cli.py`**：固定 argv 的 list、`shell=False`，不 join 字串；Windows 上拒絕 `.cmd`／`.bat`。
- **外面進來的名字與 id 先過 `app/ids.py`** 再進路徑或 argv。API 不收任何指令字串。
- **本機 server**：只綁 127.0.0.1；檢查 Host 與 Origin；`/api/` 全部要每次起動隨機的 token；不開 CORS。
- **讀寫文字一律寫明 UTF-8**（擁有者的 Windows 是 cp950）：`open`／`read_text`／`write_text` 帶 `encoding`；讀對話檔加 `errors="replace"`。
  `tests/test_utf8_io.py` 守著。
- **路徑用 pathlib**，要能在 Windows 與 Linux 跑。
- **CLI 的行為沒驗證過就寫進 docs/app.md 的「要在你的電腦上確認的」**，程式寫成猜錯也不會壞（有退路）。
- 技術棧：Python 3.11＋FastAPI＋Jinja2＋原生 JS／CSS。**沒有 SPA 框架、沒有 build step。** 網頁裡放對話文字一律先跳脫。

## 測試

- `python -m pytest`（約 5 秒）。**測試不准碰真的 claude、真的 `~/.claude`**：`tests/conftest.py` 把 `CLAUDE_CONFIG_DIR`、`CLAUDE_BIN`
  指到 tmp 與 `tools/fake_claude.py`；假的 claude 沒有 `CLAUDE_CONFIG_DIR` 就拒絕執行。
- 這個 repo 的開發環境本身就是一個 Claude Code session：**不要在這裡開真的 `claude --bg`**（花擁有者的額度）。
  唯讀的 `claude agents --json`、`claude --help` 可以用來對格式。
- 改到畫面就重拍截圖：`python tools/screenshots.py`，自己看過再 commit。

## 資料夾

每個資料夾都有一個 `README.md`（一檔一行）。

| 資料夾 | 是什麼 |
|---|---|
| `app/` | 機器人工作室的程式；`app/web/` 是網頁（模板＋原生 JS／CSS） |
| `tools/` | 假的 claude（測試與 demo）、拍截圖的腳本 |
| `tests/` | pytest |
| `docs/` | 調查、試用指南、評分表、試用紀錄、app 的說明；`docs/screenshots/` 是截圖 |
| `robots/` | Claude Code 原生的 agent 定義檔（`.md`＋YAML frontmatter）；app 的「倉庫」 |
| `trial/` | 試用小抄、建沙盒的腳本（`.ps1` 只用 ASCII）、沙盒內容 |
| `var/` | app 執行時的狀態與 demo（不進版控） |
