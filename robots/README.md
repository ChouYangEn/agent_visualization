# robots/

寫好的機器人：Claude Code 原生的 agent 定義檔（`.md`＋YAML frontmatter，內文是它的 prompt）。
欄位說明見 [官方文件](https://code.claude.com/docs/en/sub-agents) 與 [../docs/survey.md](../docs/survey.md)。

| 檔 | 機器人 | 模型 | 能做什麼 |
|---|---|---|---|
| `scout.md` | 偵察員 | haiku | 只讀：找相關檔案、講現況 |
| `builder.md` | 工人 | sonnet | 改程式、跑測試；開自己的 worktree |
| `reviewer.md` | 審查員 | sonnet | 只讀：對照任務找錯，給結論 |
| `reporter.md` | 匯報員 | haiku | 只讀：整理成給人看的一頁 |

## 怎麼用

複製到一個**沙盒專案**的 `.claude/agents/`（不要先拿真的專案試），然後：

```powershell
# 整個 session 用這個機器人的身分，在背景跑、取名字
claude --bg --agent scout -n "偵察-登入流程" "登入失敗時錯誤訊息是在哪裡產生的？"
# 看所有機器人
claude agents
```

在一般的 session 裡，主 Claude 也會照 `description` 自己決定要不要派它們當 subagent。

## 省 token 的設計

- 只讀的機器人用 `haiku`、`effort: low`、`maxTurns` 壓低；`omitClaudeMd: true` 不讀 CLAUDE.md（當主 session 跑時這欄會被忽略）。
- 工人開自己的 worktree（`isolation: worktree`），不會跟別人搶同一個資料夾。
- 審查員是另一個乾淨的 context：只看結果，不吃工人的整段對話。
- 不寫 `permissionMode`：照專案原本的權限設定走，**不准用 `bypassPermissions`／`dontAsk`**。
