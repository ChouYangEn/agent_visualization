# tools/

開發用的小工具，app 本身不需要它們。

| 檔 | 是什麼 |
|---|---|
| `fake_claude.py` | 假的 `claude`：只模仿 `agents --json`、`--bg`、`--resume`、`stop`、`rm`、`logs`，照劇本寫假的對話檔。不花 token；沒設 `CLAUDE_CONFIG_DIR` 就拒絕執行，碰不到真的 `~/.claude` |
| `screenshots.py` | 起一套 demo、照劇本派工與交棒，用 Playwright 拍 `docs/screenshots/`（要另外 `pip install playwright`） |
