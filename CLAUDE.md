# CLAUDE.md — agent_visualization

先讀 [README.md](README.md)。

## 這是什麼

一個調查＋試用的 repo：找出「營運一群 Claude Code agent 的 UI」現在有誰做、做到哪，
把「還差什麼」寫下來。**這一輪不寫自己的程式**；要開始寫之前先跟擁有者確認。

## 慣例

- 文件用**繁體中文**；commit 標題與內文用英文，標題寫「為什麼」。
- 調查要分清楚「**實際裝起來試過**」跟「**只看 README／文章**」，表格裡要標出來。來源一律附連結。
- **範例一律虛構**（`sandbox-app`、`C:/work/…`、`C:/Users/me/…`）：真實專案的名稱、路徑、內容、個人信箱都不進版控。
- **權限**：機器人定義檔不准寫 `permissionMode: bypassPermissions` 或 `dontAsk`，試用指南也不教 `--dangerously-skip-permissions`。
- 不 import mvpPipelineStudy 或任何其他 repo；兩邊只靠文件互通。

## 資料夾

| 資料夾 | 是什麼 |
|---|---|
| `docs/` | 調查、試用指南、評分表、試用紀錄 |
| `robots/` | Claude Code 原生的 agent 定義檔（`.md`＋YAML frontmatter），複製到沙盒專案的 `.claude/agents/` 用 |
| `trial/` | 試用小抄、建沙盒的腳本（`.ps1` 只用 ASCII）、沙盒內容 |
