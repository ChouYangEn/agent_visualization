# app/web/

網頁。原生 JS／CSS，沒有框架、沒有 build step。

| 檔 | 是什麼 |
|---|---|
| `templates/index.html` | 唯一的一頁（Jinja2）：上面一條、機器人架、地板、抽屜、三個對話框；token 放在 `<meta name="av-token">` |
| `static/app.css` | 樣式：暗色預設、亮色 `[data-theme=light]`、狀態色、機器人頭像的動畫 |
| `static/app.js` | 輪詢 `/api/floor`、畫地板、拖拉派工、抽屜（對話、子 agent、終端機、花費）、交棒、機器人編輯 |

規矩：從 API 來的文字（尤其是 agent 寫的對話）一律先 `esc()` 再放進 HTML；CSP 只准這裡的 script，不能寫 inline script。
