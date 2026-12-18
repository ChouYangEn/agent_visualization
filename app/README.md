# app/

機器人工作室的程式：疊在官方 Claude Code CLI 上的一層薄 UI。設計與理由在 [../docs/app.md](../docs/app.md)。

| 檔 | 是什麼 |
|---|---|
| `__init__.py` | 版本號 |
| `ids.py` | 名字與 id 的正則；進路徑或 argv 之前一律先過這裡 |
| `config.py` | 讀 `config.toml`（沒有就讀 `config.example.toml`）；專案、工作桌、團隊、價目表 |
| `cli.py` | **唯一呼叫 `claude` 的地方**：argv 的形狀、`assert_safe()`（不准跳過權限）、執行 |
| `agents.py` | 解析 `claude agents --json`、狀態字對照 |
| `transcripts.py` | 找對話檔（slug、掃描）、增量摘要（token、最後一句、正在用的工具）、整份對話 |
| `pricing.py` | 價目表與一則訊息的花費（估算） |
| `robots.py` | 機器人架：讀／寫 `.claude/agents/*.md`、把 `robots/` 複製到專案 |
| `state.py` | `var/state.json`：這個 app 自己記的（派工紀錄、別名、收起來的） |
| `floor.py` | 唯一的輪詢器；把 CLI 清單、派工紀錄、對話摘要組成畫面要的快照 |
| `handoff.py` | 交棒的任務草稿、團隊的下一棒 |
| `actions.py` | 人按按鈕後做的事：預覽、派工、說話、停、移除、收起、改名、交棒草稿 |
| `server.py` | FastAPI：Host／Origin／token 三道門、所有 `/api/` 端點 |
| `demo.py` | `python run.py --demo` 的假專案與設定（放 `var/demo/`） |
| `web/` | 網頁：一頁模板＋原生 JS／CSS，見 [web/README.md](web/README.md) |

一個按鈕走過的路：`web/static/app.js` → `server.py` → `actions.py`（驗證、組 argv）→ `cli.py`（檢查、執行）→ 輪詢器 `floor.py` 下一輪看到它。
