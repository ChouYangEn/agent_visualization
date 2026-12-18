# tests/

pytest。全部用假的 claude（`tools/fake_claude.py`）與 tmp 資料夾，**不碰真的 claude、真的 `~/.claude`**。

```powershell
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest
```

| 檔 | 守什麼 |
|---|---|
| `conftest.py` | 共用 fixture：假的專案、設定、TestClient；autouse 把環境變數全部指到 tmp |
| `test_argv.py` | argv 的確切形狀；任何組合都不會出現跳過權限的旗標；`shell=False`；不等背景行程 |
| `test_validation.py` | 名字、id、worktree 的正則；路徑穿越；開頭是 `-` 的任務 |
| `test_security.py` | 沒 token／錯 token／錯 Host／外來 Origin → 403；沒有 CORS；API 不收指令 |
| `test_status.py` | `claude agents --json` 的解析與狀態字對照 |
| `test_transcripts.py` | token 依 message.id 去重、最後一句、正在用的工具、子 agent、增量讀、slug |
| `test_handoff.py` | 交棒草稿：原本的任務＋回報、長度上限、團隊的下一棒 |
| `test_robots.py` | 機器人架：官方格式、擋跳過權限的、複製倉庫、從畫面存檔 |
| `test_e2e_fake.py` | 用假的 claude 走一遍：派工→上桌→讀對話→改名→交棒→說話→停→移除；各種 CLI 回報 id 的方式 |
| `test_floor_and_config.py` | 收起、做完很久的、終端機開的 session、設定檔、demo |
| `test_utf8_io.py` | 讀寫文字一律寫明 UTF-8；沒有 `shell=True` |
| `test_public_ready.py` | 沒有真的使用者路徑、個人信箱；機器人不跳過權限；`config.toml` 不進版控 |
