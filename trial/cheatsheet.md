# A 段小抄：Agent View＋四個機器人（約 30 分鐘）

> 沙盒裡埋了兩個 bug（`average([])` 會除以零、`percent` 少乘 10），README 也跟程式對不上兩處。
> 每一步後面的「看」，就是評分表要填的東西。

## 1. 建沙盒（1 分鐘）

```powershell
cd <agent_visualization 的位置>
powershell -ExecutionPolicy Bypass -File .\trial\setup-sandbox.ps1
cd C:\work\sandbox-app
python -m unittest
```

`-ExecutionPolicy Bypass` 只讓這一次執行這支腳本，不改系統設定（這是 PowerShell 的腳本政策，跟 Claude 的權限無關）。
腳本不會開任何 Claude session；資料夾已經存在就拒絕，不會覆蓋。應該看到 4 個測試裡 2 個失敗。

## 2. 一次派三個機器人（2 分鐘）

```powershell
claude --bg --agent scout -n "偵察-bug" "跑 python -m unittest 會失敗的那兩支，各是哪一行造成的？"
claude --bg --agent scout -n "偵察-文件" "README 寫的行為跟 calc.py 實際的行為，有哪裡對不上？"
claude --bg --agent builder -n "工人-修bug" -w fix-bug "修好 python -m unittest 失敗的測試，只改 calc.py，不要改測試。"
```

**看**：三行都是馬上回來嗎？（`--bg` 應該印出一個 id 就結束）

> 偵察員的工具只有 Read／Glob／Grep，不能跑指令：它得靠讀程式回答第一題。這是故意的，看它讀得出來嗎。

## 3. 打開總覽（10 分鐘）

```powershell
claude agents
```

| 試這個 | 按 | 看（W 是評分表的編號） |
|---|---|---|
| 選一隻 | `↑`／`↓` | W1：一眼看得出誰在跑、誰在等你、誰做完了嗎？ |
| 偷看 | `Space` | W1：看得出它現在在做什麼嗎？ |
| 插話 | 偷看面板裡打「先列出你打算改哪幾行，等我說好再改」按 `Enter` | W4：它有聽到嗎？會等你嗎？ |
| 進去看完整對話 | `Enter`，看完 `←`（輸入框是空的時候）退出 | W2：想看的都看得到嗎？ |
| 改名 | `Ctrl+R` | W3 |
| 釘選 | `Ctrl+T` | |
| 看花費 | 偷看面板裡送 `/usage` | W7：看得出這一隻花了多少嗎？三隻加起來呢？ |
| 停掉 | `Ctrl+X`（兩秒內再按一次＝從清單刪掉） | |
| 全部快捷鍵 | `?` | |

## 4. 手動交棒（10 分鐘）

工人做完後，把它的回報複製下來，派審查員，最後派匯報員：

```powershell
claude --bg --agent reviewer -n "審查-修bug" "任務：修好失敗的測試，只改 calc.py。工人的回報：<貼上>。請審查 fix-bug 這個 worktree 的改動。"
claude --bg --agent reporter -n "匯報" "把以下結果整理給我：<貼上兩個偵察員、工人、審查員的結論>"
```

**看**：W6 交棒這件事，手動貼來貼去有多煩？審查員有抓到問題嗎？匯報員那一頁你看得懂嗎？

## 5. 收尾（2 分鐘）

```powershell
claude agents            # 確認都停了；沒停的 Ctrl+X
cd C:\work\sandbox-app
git worktree list        # 工人開的 worktree 在這裡
```

沙盒整個資料夾不要了就直接刪（工人的 worktree 也要刪，位置看上面那一行）。

## 6. 填評分表

[../docs/scorecard.md](../docs/scorecard.md) 的「A」那一欄，特別是最後三題。填完跟 Claude 說「A 試完了」。
