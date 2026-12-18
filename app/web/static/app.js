// 機器人工作室：原生 JS，沒有框架、沒有 build step。
// 畫面上的資料全部來自 /api/*（每個 request 都帶 X-AV-Token）。
// 從對話檔來的文字（agent 寫的、人寫的）一律先 esc() 再放進 HTML。
"use strict";

const TOKEN = document.querySelector('meta[name="av-token"]').content;
const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

const S = {
  snap: null,
  rev: "",
  meta: null,
  shelf: null,
  shelfProject: localStorage.getItem("av.shelfProject") || "",
  drawerKey: null,
  drawerTab: "conv",
  drawerSub: null,
  convSig: "",
  dispatch: null, // 正在編的派工草稿
  previewTimer: null,
  pollTimer: null,
  robotDlg: null,
};

const STATUS_WORD = {
  needs_input: "等你", failed: "壞了", working: "在做", idle: "閒著", completed: "做完了",
  stopped: "停了", starting: "起動中", gone: "不在清單", unknown: "看不懂",
};
const FLAG = { needs_input: "!", failed: "✕", completed: "✓", stopped: "■", gone: "?" };
const COLORS = ["red", "blue", "green", "yellow", "purple", "orange", "pink", "cyan"];

// ------------------------------------------------------------ 小工具
function esc(v) {
  return String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
function botVar(color) {
  return COLORS.includes(color) ? `var(--bot-${color})` : "var(--bot-none)";
}
function fmtTok(n) {
  n = Number(n || 0);
  if (n >= 1e6) return (n / 1e6).toFixed(n >= 1e7 ? 0 : 1) + "M";
  if (n >= 1e3) return (n / 1e3).toFixed(n >= 1e4 ? 0 : 1) + "k";
  return String(n);
}
function fmtUsd(x) {
  x = Number(x || 0);
  if (x === 0) return "$0";
  if (x < 0.01) return "<$0.01";
  return "$" + (x < 10 ? x.toFixed(2) : x.toFixed(1));
}
function fmtElapsed(sec) {
  sec = Math.max(0, Math.floor(sec));
  const h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60), s = sec % 60;
  if (h) return `${h}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
  return `${m}:${String(s).padStart(2, "0")}`;
}
function fmtTime(ts) {
  if (!ts) return "";
  const d = new Date(ts * 1000);
  return d.toLocaleTimeString("zh-TW", { hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false });
}
// 很小的 markdown：`code`、**粗體**、## 標題行。先 esc 再轉，不會放進任何 HTML。
function md(text) {
  let h = esc(text);
  h = h.replace(/`([^`\n]{1,200})`/g, "<code>$1</code>");
  h = h.replace(/\*\*([^*\n]{1,200})\*\*/g, "<b>$1</b>");
  h = h.replace(/^(#{1,4}) (.+)$/gm, '<span class="h">$2</span>');
  return h;
}

// 卡片上的一句話：去掉 markdown 記號
function plain(text) {
  return String(text || "").replace(/(^|\s)#{1,6}\s/g, "$1").replace(/`+/g, "").replace(/\*\*/g, "").replace(/\s+/g, " ").trim();
}

function avatar(color, status, size = 44) {
  return `<svg class="bot s-${esc(status)}" viewBox="0 0 48 48" width="${size}" height="${size}" style="--bot:${botVar(color)}" aria-hidden="true">
    <line x1="24" y1="4.5" x2="24" y2="11" class="ant"/><circle cx="24" cy="4.5" r="3" class="ant-tip"/>
    <rect x="5" y="18" width="4.5" height="9" rx="2" class="ear"/><rect x="38.5" y="18" width="4.5" height="9" rx="2" class="ear"/>
    <rect x="9" y="10.5" width="30" height="25" rx="8.5" class="head"/>
    <rect x="13" y="16" width="22" height="13" rx="5.5" class="visor"/>
    <g class="blinker"><circle cx="19" cy="22.5" r="2.7" class="eye"/><circle cx="29" cy="22.5" r="2.7" class="eye"/></g>
    <rect x="15" y="37" width="18" height="8" rx="3.5" class="body"/>
  </svg>`;
}

async function api(path, { method = "GET", body } = {}) {
  const opt = { method, headers: { "X-AV-Token": TOKEN } };
  if (body !== undefined) {
    opt.headers["Content-Type"] = "application/json";
    opt.body = JSON.stringify(body);
  }
  const res = await fetch(path, opt);
  let data = null;
  try { data = await res.json(); } catch { data = { error: `HTTP ${res.status}` }; }
  if (!res.ok) {
    const err = new Error((data && data.error) || `HTTP ${res.status}`);
    err.data = data;
    err.status = res.status;
    throw err;
  }
  return data;
}

function toast(text, kind = "") {
  const el = document.createElement("div");
  el.className = "toast " + kind;
  el.textContent = text;
  $("#toasts").appendChild(el);
  setTimeout(() => el.remove(), kind === "bad" ? 9000 : 4500);
}

function confirmBox(title, text, yes = "確定") {
  const dlg = $("#confirm-dialog");
  $("#confirm-title").textContent = title;
  $("#confirm-text").textContent = text;
  $("#confirm-yes").textContent = yes;
  dlg.returnValue = "";
  dlg.showModal();
  return new Promise((resolve) => dlg.addEventListener("close", () => resolve(dlg.returnValue === "yes"), { once: true }));
}

// ------------------------------------------------------------ 主題
function initTheme() {
  const saved = localStorage.getItem("av.theme");
  const prefersLight = window.matchMedia && window.matchMedia("(prefers-color-scheme: light)").matches;
  document.documentElement.dataset.theme = saved || (prefersLight ? "light" : "dark");
  $("#btn-theme").addEventListener("click", () => {
    const next = document.documentElement.dataset.theme === "light" ? "dark" : "light";
    document.documentElement.dataset.theme = next;
    localStorage.setItem("av.theme", next);
  });
  $("#brand-bot").innerHTML = avatar("purple", "working", 34);
}

// ------------------------------------------------------------ 輪詢
async function poll(force = false) {
  clearTimeout(S.pollTimer);
  try {
    const data = force
      ? await api("/api/refresh", { method: "POST" })
      : await api("/api/floor?rev=" + encodeURIComponent(S.rev));
    if (!data.unchanged) {
      S.snap = data;
      S.rev = data.rev;
      renderAll();
    }
  } catch (e) {
    showBanner("連不上這個 app 的 server：" + e.message + "（如果剛重開過，重新整理頁面）");
  }
  // 按鈕觸發的 poll(true) 可能跟排好的那一次同時在飛：設新的之前先清掉，永遠只留一個計時器
  clearTimeout(S.pollTimer);
  S.pollTimer = setTimeout(poll, document.hidden ? 10000 : 2000);
}

function showBanner(text, warn = false) {
  const b = $("#banner");
  if (!text) { b.hidden = true; return; }
  b.hidden = false;
  b.className = "banner" + (warn ? " warn" : "");
  b.textContent = text;
}

// ------------------------------------------------------------ 畫地板
function renderAll() {
  const snap = S.snap;
  if (!snap) return;
  const cli = snap.cli || {};
  const cs = $("#cli-state");
  cs.className = "cli-state " + (cli.ok ? "ok" : "bad");
  cs.textContent = cli.ok ? "claude 連得上" : "claude 有問題";
  cs.title = cli.ok ? `用的是 ${cli.bin || "claude"}` : cli.error || "";
  const warnings = snap.warnings || [];
  if (!cli.ok && cli.error) showBanner("claude agents --json 失敗：" + cli.error);
  else if (warnings.length) showBanner("設定檔：" + warnings.join("；"), true);
  else showBanner("");
  renderStats();
  renderDesks();
  renderLobby();
  renderLedger();
  renderTeams();
  if (S.drawerKey) refreshDrawerHead();
}

function renderStats() {
  const c = S.snap.counts || {};
  const m = S.snap.meter || {};
  const chip = (st, label) =>
    `<span class="chip st-${st} ${st === "needs_input" && c[st] ? "hot" : ""}" style="color:var(--st-${st})"><span class="dot"></span>${label} <b>${c[st] || 0}</b></span>`;
  $("#stats").innerHTML =
    chip("working", "在做") + chip("needs_input", "等你") + chip("completed", "做完") + chip("failed", "壞了") +
    `<span class="chip money" title="照 API 牌價估算；訂閱制不是這樣算錢">今天（估） <b>${fmtUsd(m.today?.usd)}</b></span>` +
    `<span class="chip" title="今天的輸出 token">輸出 <b>${fmtTok(m.today?.output)}</b></span>`;
}

function seatHTML(card) {
  const st = card.status;
  const now = Date.now() / 1000;
  let bubble = "";
  const line = card.line || {};
  const wrap = (cls, inner) => `<div class="bubble ${cls}"><span class="clamp">${inner}</span></div>`;
  if (st === "needs_input") {
    bubble = wrap("ask", `⚠ 它在等你（回答問題或核准權限）。在終端機 <code>claude attach ${esc(card.short_id || card.name)}</code> 回它`);
  } else if (line.kind === "tool") {
    bubble = wrap("tool", `<span class="tname">${esc(line.name)}</span> ${esc(line.brief || "")}`);
  } else if (line.text) {
    bubble = wrap("", esc(plain(line.text)));
  } else {
    bubble = wrap("", st === "starting" ? "剛派出去，等它出現在 claude agents 的清單上…" : "（還沒有對話）");
  }
  const badges = [];
  if (card.team) badges.push(`<span class="badge team">${esc(card.team.name)} ${card.team.step + 1}/${card.team.total}</span>`);
  if (card.parent) {
    const p = S.snap.cards[card.parent];
    badges.push(`<span class="badge from" title="從誰手上接棒">接自 ${esc(p ? p.name : card.parent.slice(0, 8))}</span>`);
  }
  if (card.permission_mode && card.permission_mode !== "default") badges.push(`<span class="badge mode">${esc(card.permission_mode)}</span>`);
  if (card.subagents && card.subagents.length) badges.push(`<span class="badge">子 agent ${card.subagents.length}</span>`);
  if (card.kind === "interactive") badges.push(`<span class="badge">終端機</span>`);
  if (st === "unknown" && card.status_raw) badges.push(`<span class="badge">狀態字：${esc(card.status_raw)}</span>`);
  const ctx = card.context_tokens || 0;
  const ctxPct = Math.min(100, (ctx / 200000) * 100);
  const actions = [];
  actions.push(`<button class="btn ghost" data-act="open">對話</button>`);
  if (card.can.handoff) {
    const next = card.team && card.team.next;
    actions.push(`<button class="btn ghost ${next ? "next" : ""}" data-act="handoff">${next ? "交棒 → " + esc(next.robot) : "交棒…"}</button>`);
  }
  if (card.can.stop) actions.push(`<button class="btn ghost danger" data-act="stop">停</button>`);
  const since = card.started_at || now;
  return `
    <div class="seat-top">
      <div class="bot-wrap">${avatar(card.robot_color, st, 40)}${FLAG[st] ? `<span class="flag">${FLAG[st]}</span>` : ""}</div>
      <div style="min-width:0">
        <div class="seat-name" title="${esc(card.name)}">${esc(card.name)}</div>
        <div class="seat-sub">${card.robot ? `<span>🤖 ${esc(card.robot)}</span>` : `<span title="不是從這個 app 派的">外面開的</span>`}
          <span>·</span><span class="elapsed" data-since="${since}" data-live="${card.alive ? 1 : 0}" data-last="${card.last_ts || since}">${fmtElapsed((card.alive ? now : (card.last_ts || now)) - since)}</span></div>
      </div>
      <span class="pill">${esc(STATUS_WORD[st] || st)}</span>
    </div>
    ${bubble}
    ${badges.length ? `<div class="badges">${badges.join("")}</div>` : ""}
    <div class="seat-foot" title="脈絡＝最近一次呼叫送進去的 token（越大越貴、越容易忘事）">
      <span class="money" title="照 API 牌價估算">${fmtUsd(card.tokens.usd)}</span>
      <span>出 ${fmtTok(card.tokens.output)}</span>
      <span>脈絡 ${fmtTok(ctx)}</span>
      <span class="meter-bar"><span style="width:${ctxPct.toFixed(1)}%"></span></span>
    </div>
    <div class="seat-actions">${actions.join("")}</div>`;
}

function syncSeats(container, keys, emptyHTML) {
  const cards = S.snap.cards;
  const existing = new Map($$(":scope > .seat", container).map((el) => [el.dataset.key, el]));
  $$(":scope > .empty-seat, :scope > .empty", container).forEach((e) => e.remove());
  keys.forEach((k, i) => {
    const card = cards[k];
    const html = seatHTML(card);
    let el = existing.get(k);
    if (!el) {
      el = document.createElement("div");
      el.className = "seat";
      el.dataset.key = k;
      el.addEventListener("click", onSeatClick);
    }
    el.className = `seat st-${card.status}` + (S.drawerKey === k ? " selected" : "");
    if (el._html !== html) { el.innerHTML = html; el._html = html; }
    const at = container.children[i];
    if (at !== el) container.insertBefore(el, at || null);
    existing.delete(k);
  });
  existing.forEach((el) => el.remove());
  if (emptyHTML) container.insertAdjacentHTML("beforeend", emptyHTML);
}

function renderDesks() {
  const root = $("#desks");
  const desks = S.snap.desks || [];
  if (!desks.length) {
    root.innerHTML = `<div class="desk"><div class="desk-head"><div class="desk-name">還沒有工作桌</div></div>
      <div class="desk-path">在 config.toml 加 [[projects]] 與 [[desks]]（範例見 config.example.toml）</div></div>`;
    return;
  }
  const seen = new Set();
  desks.forEach((d, i) => {
    seen.add(d.id);
    let el = $(`.desk[data-desk="${CSS.escape(d.id)}"]`, root);
    if (!el) {
      el = document.createElement("div");
      el.className = "desk";
      el.dataset.desk = d.id;
      el.innerHTML = `<div class="desk-head"></div><div class="desk-path"></div><div class="tabletop"></div>`;
      wireDrop(el);
      root.appendChild(el);
    }
    if (root.children[i] !== el) root.insertBefore(el, root.children[i]);
    el.classList.toggle("missing", !d.project_exists);
    const counts = d.cards.map((k) => S.snap.cards[k].status);
    const head = `
      <div class="desk-icon">${d.worktree ? "⎇" : "▦"}</div>
      <div><div class="desk-name">${esc(d.name)}</div>
        <div class="desk-meta"><span>${esc(d.project_name)}</span>${d.worktree ? `<span>·</span><span class="wt">worktree ${esc(d.worktree)}</span>` : `<span>·</span><span>專案資料夾本身</span>`}
        ${d.project_exists ? "" : `<span style="color:var(--st-failed)">· 資料夾不存在</span>`}</div></div>
      <div class="desk-count">${counts.map((s) => `<span class="mini" style="background:var(--st-${s})" title="${esc(STATUS_WORD[s])}"></span>`).join("")}</div>`;
    const headEl = $(".desk-head", el);
    if (headEl._html !== head) { headEl.innerHTML = head; headEl._html = head; }
    const pathEl = $(".desk-path", el);
    pathEl.textContent = d.path;
    pathEl.title = d.note ? `${d.note}\n${d.path}` : d.path;
    const empty = `<div class="empty-seat">把機器人拖到這裡<br><small>${d.worktree ? "它會在自己的 worktree 做事" : "直接在專案資料夾裡做（適合只讀的）"}</small></div>`;
    syncSeats($(".tabletop", el), d.cards, d.cards.length < 4 ? empty : "");
  });
  $$(".desk", root).forEach((el) => { if (!seen.has(el.dataset.desk)) el.remove(); });
}

function renderLobby() {
  const keys = S.snap.lobby || [];
  $("#lobby-wrap").hidden = !keys.length;
  const tucked = S.snap.tucked || 0;
  $("#lobby-wrap h2 small").textContent = "不在任何一張桌子上的 session（例如你自己開的終端機）" + (tucked ? `；另外有 ${tucked} 隻做完很久或收起來的沒顯示` : "");
  syncSeats($("#lobby"), keys, "");
}

function renderLedger() {
  const m = S.snap.meter || {};
  const rows = m.robots || [];
  const max = Math.max(0.000001, ...rows.map((r) => r.totals.usd));
  const tr = rows.map((r) => `
    <tr>
      <td><span class="rname" style="--bot:${botVar(r.color)}">${avatar(r.color, "idle", 22)} ${r.robot ? esc(r.robot) : "<span style='color:var(--faint)'>（沒有標機器人）</span>"}</span></td>
      <td class="num">${r.sessions}</td>
      <td><div class="share" style="--bot:${botVar(r.color)}"><span style="width:${((r.totals.usd / max) * 100).toFixed(1)}%"></span></div></td>
      <td class="num money">${fmtUsd(r.totals.usd)}</td>
      <td class="num">${fmtTok(r.totals.output)}</td>
      <td class="num">${fmtTok(r.totals.input + r.totals.cache_write)}</td>
      <td class="num">${fmtTok(r.totals.cache_read)}</td>
    </tr>`).join("");
  const prices = (m.prices || []).map((p) => `<tr><td>${esc(p.model)}</td><td class="num">${p.input}</td><td class="num">${p.output}</td><td class="num">${p.cache_write_5m}</td><td class="num">${p.cache_read}</td></tr>`).join("");
  $("#ledger").innerHTML = `
    <div class="ledger-head">
      <h2>帳本</h2>
      <span class="big">${fmtUsd(m.today?.usd)}</span><span class="sub">今天（${esc(m.date || "")}）照 API 牌價估算</span>
      <span class="sub">· 畫面上全部 ${fmtUsd(m.total?.usd)}</span>
      ${m.cli_usd_total ? `<span class="sub" title="CLI 偶爾寫進對話檔的 cost-state：不一定是最新的，看起來也不含子 agent">· CLI 自己記的 ${fmtUsd(m.cli_usd_total)}（不一定最新）</span>` : ""}
      ${m.total?.unpriced ? `<span class="sub" style="color:var(--st-needs_input)">· ${m.total.unpriced} 則訊息的 model 不在價目表上，沒算進去</span>` : ""}
    </div>
    <table>
      <thead><tr><th>機器人</th><th class="num">場數</th><th>佔比</th><th class="num">估算</th><th class="num">輸出</th><th class="num">新讀入</th><th class="num">快取讀</th></tr></thead>
      <tbody>${tr || `<tr><td colspan="7" style="color:var(--faint)">還沒有花費</td></tr>`}</tbody>
    </table>
    <details><summary>價目表（美元／百萬 token；改 config.toml 的 [prices]）</summary>
      <table><thead><tr><th>model</th><th class="num">輸入</th><th class="num">輸出</th><th class="num">寫快取</th><th class="num">讀快取</th></tr></thead><tbody>${prices}</tbody></table>
      <p>用 Pro／Max 訂閱的話不是照這個付錢，這個數字只拿來比「哪一隻比較貴」。</p>
    </details>`;
}

function renderTeams() {
  const teams = S.snap.teams || [];
  const html = teams.map((t) => `
    <div class="team" draggable="true" data-team="${esc(t.id)}" title="拖到工作桌上＝派第一棒（還是要你按開工）">
      <b>${esc(t.name)}</b>
      <div class="chain">${t.steps.map((s, i) => `${i ? '<span class="arrow">→</span>' : ""}<span title="${esc(s.robot)}${s.desk ? " @ " + esc(s.desk) : ""}">${avatar(robotColor(s.robot), "idle", 26)}</span>`).join("")}</div>
      ${t.note ? `<div class="note">${esc(t.note)}</div>` : ""}
    </div>`).join("") || `<p class="hint">在 config.toml 加 [[teams]]（一串排好順序的機器人）。</p>`;
  const list = $("#team-list");
  if (list._html !== html) {
    list.innerHTML = html;
    list._html = html;
    $$(".team", list).forEach((el) => {
      el.addEventListener("dragstart", (ev) => {
        ev.dataTransfer.setData("text/x-av-team", el.dataset.team);
        ev.dataTransfer.effectAllowed = "copy";
      });
      el.addEventListener("click", () => startTeam(el.dataset.team, null));
    });
  }
}

function robotColor(name) {
  if (!S.shelf) return "";
  const all = [...(S.shelf.projects[S.shelfProject] || []), ...S.shelf.user, ...S.shelf.catalog];
  const r = all.find((x) => x.name === name);
  return r ? r.color : "";
}

// 經過時間每秒更新（不重畫整張卡）
setInterval(() => {
  const now = Date.now() / 1000;
  $$(".elapsed[data-since]").forEach((el) => {
    if (el.dataset.live !== "1") return;
    el.textContent = fmtElapsed(now - Number(el.dataset.since));
  });
}, 1000);

// ------------------------------------------------------------ 機器人架
async function loadShelf() {
  S.shelf = await api("/api/shelf");
  const sel = $("#shelf-project");
  const projects = S.meta.projects;
  if (!S.shelfProject || !projects.find((p) => p.id === S.shelfProject)) S.shelfProject = projects[0]?.id || "";
  sel.innerHTML = projects.map((p) => `<option value="${esc(p.id)}" ${p.id === S.shelfProject ? "selected" : ""}>${esc(p.name)}</option>`).join("");
  renderShelf();
  if (S.snap) renderTeams();
}

function robotHTML(r) {
  const tags = [];
  if (r.model) tags.push(`<span class="tag model">${esc(r.model)}</span>`);
  if (r.effort) tags.push(`<span class="tag">effort ${esc(r.effort)}</span>`);
  if (r.max_turns) tags.push(`<span class="tag">≤${r.max_turns} 輪</span>`);
  if (r.tools && r.tools.length) tags.push(`<span class="tag" title="${esc(r.tools.join(", "))}">工具 ${r.tools.length}</span>`);
  if (r.isolation === "worktree") tags.push(`<span class="tag">worktree</span>`);
  if (r.unsafe) tags.push(`<span class="tag warn">要求跳過權限・不派</span>`);
  else if (r.problems && r.problems.length) tags.push(`<span class="tag warn" title="${esc(r.problems.join("\n"))}">定義檔有問題</span>`);
  return `<div class="robot ${r.scope} ${r.unsafe ? "unsafe" : ""}" draggable="${r.unsafe ? "false" : "true"}" style="--bot:${botVar(r.color)}"
      data-robot="${esc(r.name)}" data-scope="${esc(r.scope)}" data-project="${esc(r.project || "")}">
    <div>${avatar(r.color, "idle", 40)}</div>
    <div style="min-width:0"><div class="r-name">${esc(r.name)}</div>
      <div class="r-desc">${esc(r.description || "（沒有 description）")}</div>
      <div class="tags">${tags.join("")}</div></div>
  </div>`;
}

function renderShelf() {
  const sh = S.shelf;
  const proj = sh.projects[S.shelfProject] || [];
  const projName = S.meta.projects.find((p) => p.id === S.shelfProject)?.name || "";
  const projNames = new Set(proj.map((r) => r.name));
  const userNames = new Set(sh.user.map((r) => r.name));
  const catalog = sh.catalog.filter((r) => !projNames.has(r.name) && !userNames.has(r.name));
  let html = "";
  html += `<div class="shelf-group">${esc(projName)} 的 .claude/agents</div>`;
  html += proj.map(robotHTML).join("") || `<p class="hint">這個專案還沒有機器人。按下面「把倉庫的機器人複製到這個專案」。</p>`;
  if (sh.user.length) html += `<div class="shelf-group">使用者層 ~/.claude/agents</div>` + sh.user.map(robotHTML).join("");
  if (catalog.length) html += `<div class="shelf-group">倉庫 robots/（要先複製才能派）</div>` + catalog.map(robotHTML).join("");
  $("#shelf-list").innerHTML = html;
  $$("#shelf-list .robot").forEach((el) => {
    el.addEventListener("dragstart", (ev) => {
      ev.dataTransfer.setData("text/x-av-robot", el.dataset.robot);
      ev.dataTransfer.effectAllowed = "copy";
      el.classList.add("dragging");
    });
    el.addEventListener("dragend", () => el.classList.remove("dragging"));
    el.addEventListener("click", () => openRobot(el.dataset.scope, el.dataset.robot, el.dataset.project));
  });
}

function wireDrop(deskEl) {
  let depth = 0;
  const accepts = (ev) => ev.dataTransfer.types.includes("text/x-av-robot") || ev.dataTransfer.types.includes("text/x-av-team");
  deskEl.addEventListener("dragenter", (ev) => { if (!accepts(ev)) return; ev.preventDefault(); depth++; deskEl.classList.add("drop-ok"); });
  deskEl.addEventListener("dragover", (ev) => { if (!accepts(ev)) return; ev.preventDefault(); ev.dataTransfer.dropEffect = "copy"; });
  deskEl.addEventListener("dragleave", () => { depth = Math.max(0, depth - 1); if (!depth) deskEl.classList.remove("drop-ok"); });
  deskEl.addEventListener("drop", (ev) => {
    ev.preventDefault();
    depth = 0;
    deskEl.classList.remove("drop-ok");
    const robot = ev.dataTransfer.getData("text/x-av-robot");
    const team = ev.dataTransfer.getData("text/x-av-team");
    if (robot) openDispatch({ robot, desk: deskEl.dataset.desk, task: "" });
    else if (team) startTeam(team, deskEl.dataset.desk);
  });
}

// ------------------------------------------------------------ 派工對話框
function robotOptions(selected) {
  const sh = S.shelf;
  const seen = new Set();
  const opts = [];
  const add = (r, label) => {
    if (seen.has(r.name)) return;
    seen.add(r.name);
    opts.push(`<option value="${esc(r.name)}" ${r.name === selected ? "selected" : ""}>${esc(r.name)}${label}</option>`);
  };
  Object.values(sh.projects).flat().forEach((r) => add(r, ""));
  sh.user.forEach((r) => add(r, "（使用者層）"));
  sh.catalog.forEach((r) => add(r, "（倉庫）"));
  if (selected && !seen.has(selected)) opts.push(`<option value="${esc(selected)}" selected>${esc(selected)}</option>`);
  return opts.join("");
}

function openDispatch(draft) {
  S.dispatch = { robot: "", desk: "", name: "", task: "", permission_mode: "default", team: null, step: null, parent: null, ...draft };
  const d = S.dispatch;
  $("#d-robot").innerHTML = robotOptions(d.robot);
  $("#d-desk").innerHTML = (S.meta.desks || []).map((x) =>
    `<option value="${esc(x.id)}" ${x.id === d.desk ? "selected" : ""}>${esc(x.name)}${x.worktree ? "（worktree " + esc(x.worktree) + "）" : ""}</option>`).join("");
  $("#d-name").value = d.name || "";
  $("#d-task").value = d.task || "";
  $$('input[name="d-mode"]').forEach((el) => { el.checked = el.value === (d.permission_mode || "default"); });
  const relay = $("#dispatch-relay");
  const bits = [];
  if (d.from) bits.push(`<span>${avatar(robotColor(d.from.robot), "completed", 22)}</span><b>${esc(d.from.name || "前一棒")}</b><span class="arrow">→</span><span>${avatar(robotColor(d.robot), "idle", 22)}</span><b>${esc(d.robot || "?")}</b>`);
  if (d.team) {
    const t = (S.snap.teams || []).find((x) => x.id === d.team);
    if (t) bits.push(`<span class="badge team">${esc(t.name)} 第 ${d.step + 1}/${t.steps.length} 棒</span>`);
  }
  if (d.from && !d.report_found) bits.push(`<span style="color:var(--st-needs_input)">前一棒沒有文字回報</span>`);
  relay.hidden = !bits.length;
  relay.innerHTML = bits.join(" ");
  $("#dispatch-title").textContent = d.from ? "交棒：派下一棒" : d.team ? "派團隊的第一棒" : "派工";
  $("#dispatch-dialog").showModal();
  (d.task ? $("#d-name") : $("#d-task")).focus();
  schedulePreview(0);
}

function readDispatchForm() {
  const d = S.dispatch;
  d.robot = $("#d-robot").value;
  d.desk = $("#d-desk").value;
  d.name = $("#d-name").value.trim();
  d.task = $("#d-task").value;
  d.permission_mode = ($('input[name="d-mode"]:checked') || {}).value || "default";
  return {
    robot: d.robot, desk: d.desk, name: d.name, task: d.task, permission_mode: d.permission_mode,
    team: d.team, step: d.step, parent: d.parent,
  };
}

function schedulePreview(ms = 280) {
  clearTimeout(S.previewTimer);
  S.previewTimer = setTimeout(runPreview, ms);
}

async function runPreview() {
  const payload = readDispatchForm();
  const go = $("#d-go");
  const robot = findRobot(payload.robot);
  $("#d-robot-card").innerHTML = robot
    ? `<div>${avatar(robot.color, "idle", 52)}</div><div><div class="rd-name">${esc(robot.name)}</div><div class="rd-desc">${esc(robot.description)}</div>
       <div class="tags">${robot.model ? `<span class="tag model" style="--bot:${botVar(robot.color)}">${esc(robot.model)}</span>` : ""}${robot.max_turns ? `<span class="tag">≤${robot.max_turns} 輪</span>` : ""}${robot.effort ? `<span class="tag">effort ${esc(robot.effort)}</span>` : ""}${(robot.tools || []).map((t) => `<span class="tag">${esc(t)}</span>`).join("")}</div></div>`
    : "";
  const probs = $("#d-problems");
  if (!payload.task.trim()) {
    $("#d-argv").innerHTML = "";
    $("#d-cwd").textContent = "";
    probs.innerHTML = `<li class="warn">寫一句任務，下面就會出現實際會跑的指令。</li>`;
    go.disabled = true;
    return;
  }
  try {
    const p = await api("/api/preview", { method: "POST", body: payload });
    const parts = p.argv.map((a, i) => {
      const cls = i === p.argv.length - 1 ? "task" : a.startsWith("-") ? "flag" : "val";
      const shown = i < (p.base_len || 1) ? a.split(/[\\/]/).pop() : a;
      return `<span class="${cls}" title="${esc(a)}">${esc(shown)}</span>`;
    });
    $("#d-argv").innerHTML = parts.join("");
    $("#d-cwd").textContent = "在 " + p.cwd + " 執行" + (p.desk.worktree ? `；agent 會在 ${p.desk.path} 做事` : "");
    if (!payload.name) $("#d-name").placeholder = p.name;
    const items = [];
    p.problems.forEach((x) => items.push(`<li class="bad">✕ ${esc(x)}${/倉庫|複製/.test(x) ? ` <button type="button" class="btn small" data-copy="${esc(payload.robot)}">複製到這個專案</button>` : ""}</li>`));
    p.warnings.forEach((x) => items.push(`<li class="warn">⚠ ${esc(x)}</li>`));
    if (p.ok) items.push(`<li class="good">✓ 可以開工。按下去才會開 session。</li>`);
    probs.innerHTML = items.join("");
    $$("[data-copy]", probs).forEach((b) => b.addEventListener("click", async () => {
      const desk = S.meta.desks.find((x) => x.id === payload.desk);
      await copyCatalog(desk.project, [b.dataset.copy]);
      schedulePreview(0);
    }));
    go.disabled = !p.ok;
  } catch (e) {
    $("#d-argv").innerHTML = "";
    probs.innerHTML = `<li class="bad">✕ ${esc(e.message)}</li>`;
    go.disabled = true;
  }
}

function findRobot(name) {
  if (!S.shelf) return null;
  const all = [...Object.values(S.shelf.projects).flat(), ...S.shelf.user, ...S.shelf.catalog];
  return all.find((r) => r.name === name) || null;
}

async function submitDispatch() {
  const payload = readDispatchForm();
  const go = $("#d-go");
  go.disabled = true;
  go.textContent = "開工中…";
  try {
    const res = await api("/api/dispatch", { method: "POST", body: payload });
    $("#dispatch-dialog").close();
    toast(`派出去了：${payload.name || payload.robot}`, "good");
    await poll(true);
    if (res.key) openDrawer(res.key);
  } catch (e) {
    toast(e.message, "bad");
  } finally {
    go.textContent = "開工";
    go.disabled = false;
  }
}

async function startTeam(teamId, deskId) {
  try {
    const draft = await api(`/api/teams/${encodeURIComponent(teamId)}/draft`, { method: "POST", body: { desk: deskId } });
    openDispatch(draft);
  } catch (e) { toast(e.message, "bad"); }
}

async function copyCatalog(projectId, names) {
  try {
    const r = await api("/api/robots/copy", { method: "POST", body: { project: projectId, names } });
    const msg = [];
    if (r.copied.length) msg.push("複製了：" + r.copied.join("、"));
    if (r.skipped.length) msg.push("跳過：" + r.skipped.map((s) => `${s.name}（${s.why}）`).join("、"));
    toast(msg.join("\n") || "沒有東西要複製", r.copied.length ? "good" : "");
    await loadShelf();
  } catch (e) { toast(e.message, "bad"); }
}

// ------------------------------------------------------------ 卡片上的按鈕
function onSeatClick(ev) {
  const seat = ev.currentTarget;
  const key = seat.dataset.key;
  const act = ev.target.closest("[data-act]")?.dataset.act;
  if (act === "handoff") { ev.stopPropagation(); return startHandoff(key); }
  if (act === "stop") { ev.stopPropagation(); return stopAgent(key); }
  openDrawer(key);
}

async function startHandoff(key, robot, desk) {
  try {
    const draft = await api(`/api/agents/${encodeURIComponent(key)}/handoff`, { method: "POST", body: { robot, desk } });
    if (!draft.robot) draft.robot = (S.shelf.projects[S.shelfProject] || [])[0]?.name || "";
    openDispatch(draft);
  } catch (e) { toast(e.message, "bad"); }
}

async function stopAgent(key) {
  const card = S.snap.cards[key];
  if (!(await confirmBox("停下這一隻？", `${card ? card.name : key} 會停下來；對話會留著，之後可以接著說。`, "停下"))) return;
  try {
    await api(`/api/agents/${encodeURIComponent(key)}/stop`, { method: "POST" });
    toast("停下了", "good");
    poll(true);
  } catch (e) { toast(e.message, "bad"); }
}

async function removeAgent(key) {
  const card = S.snap.cards[key];
  if (!(await confirmBox("從清單移除？", `會跑 claude rm：${card ? card.name : key} 從清單消失，安全的話連它的 worktree 一起刪（CLI 自己判斷）。對話檔會留著。`, "移除"))) return;
  try {
    await api(`/api/agents/${encodeURIComponent(key)}/rm`, { method: "POST" });
    toast("移除了", "good");
    closeDrawer();
    poll(true);
  } catch (e) { toast(e.message, "bad"); }
}

// ------------------------------------------------------------ 抽屜（對話）
function openDrawer(key) {
  S.drawerKey = key;
  S.drawerSub = null;
  S.convSig = "";
  S.drawerTab = "conv";
  $$("#drawer-tabs button").forEach((b) => b.classList.toggle("on", b.dataset.tab === "conv"));
  $("#drawer").classList.add("open");
  $("#drawer").setAttribute("aria-hidden", "false");
  $$(".seat").forEach((s) => s.classList.toggle("selected", s.dataset.key === key));
  refreshDrawerHead();
  loadDrawerBody(true);
}

function closeDrawer() {
  S.drawerKey = null;
  $("#drawer").classList.remove("open");
  $("#drawer").setAttribute("aria-hidden", "true");
  $$(".seat.selected").forEach((s) => s.classList.remove("selected"));
}

function refreshDrawerHead() {
  const card = S.snap && S.snap.cards[S.drawerKey];
  if (!card) return;
  $("#drawer-bot").innerHTML = `<div class="st-${card.status}"><div class="bot-wrap">${avatar(card.robot_color, card.status, 40)}${FLAG[card.status] ? `<span class="flag">${FLAG[card.status]}</span>` : ""}</div></div>`;
  const input = $("#rename-input");
  if (document.activeElement !== input) input.value = card.name;
  const desk = (S.snap.desks || []).find((d) => d.id === card.desk);
  $("#drawer-sub").innerHTML = `<span class="st-${card.status}"><span class="pill">${esc(STATUS_WORD[card.status])}</span></span>
    ${card.robot ? `<span>🤖 ${esc(card.robot)}</span>` : ""}${desk ? `<span>· ${esc(desk.name)}</span>` : ""}
    <span>· ${fmtUsd(card.tokens.usd)}</span>${card.aliased ? `<span title="CLI 裡的名字">· CLI：${esc(card.cli_name)}</span>` : ""}`;
  $("#stop-first-wrap").hidden = !card.alive;
  $("#btn-stop").hidden = !card.can.stop;
  $("#btn-rm").hidden = !card.can.rm;
  $("#btn-hide").hidden = !card.can.hide;
  const talkBox = $("#talk-text");
  talkBox.disabled = !card.can.talk;
  talkBox.placeholder = card.can.talk ? "接著跟它說…（Ctrl+Enter 送出）"
    : card.kind === "interactive" ? "這是你在終端機開的 session：直接在那個終端機打字" : "現在還不能跟它說話";
  $("#btn-handoff").hidden = !card.can.handoff;
  const subsBtn = $('#drawer-tabs button[data-tab="subs"]');
  subsBtn.innerHTML = `子 agent<span class="count">${card.subagents.length || ""}</span>`;
  if (S.drawerTab === "conv" && card.alive) loadDrawerBody(false);
  if (S.drawerTab === "info") loadDrawerBody(false);
}

async function loadDrawerBody(scrollEnd) {
  const key = S.drawerKey;
  if (!key) return;
  const body = $("#drawer-body");
  const card = S.snap.cards[key];
  if (S.drawerTab === "info") { body.innerHTML = infoHTML(card); return; }
  if (S.drawerTab === "logs") {
    body.innerHTML = `<p class="hint">claude logs 的輸出（背景 session 最近的終端機畫面）</p><div class="logs"><pre>讀取中…</pre></div>`;
    try {
      const r = await api(`/api/agents/${encodeURIComponent(key)}/logs`);
      if (S.drawerKey === key && S.drawerTab === "logs") $(".logs pre", body).textContent = r.text || "（沒有輸出）";
    } catch (e) { $(".logs pre", body).textContent = e.message; }
    return;
  }
  const sub = S.drawerTab === "subs" ? S.drawerSub : null;
  if (S.drawerTab === "subs" && !sub) {
    body.innerHTML = subsHTML(card);
    $$(".sub-card", body).forEach((el) => el.addEventListener("click", () => { S.drawerSub = el.dataset.sub; S.convSig = ""; loadDrawerBody(true); }));
    return;
  }
  try {
    const url = `/api/agents/${encodeURIComponent(key)}/conversation` + (sub ? `?subagent=${encodeURIComponent(sub)}` : "");
    const conv = await api(url);
    if (S.drawerKey !== key) return;
    const last = conv.items[conv.items.length - 1];
    const sig = `${S.drawerTab}|${sub}|${conv.items.length}|${conv.omitted}|${last ? (last.result || last.text || "").length : 0}|${conv.error}`;
    if (sig === S.convSig) return;
    S.convSig = sig;
    const atBottom = body.scrollTop + body.clientHeight >= body.scrollHeight - 40;
    body.innerHTML = (sub ? `<button class="btn small back" id="sub-back">← 回到子 agent 清單</button>` : "") + convHTML(conv);
    if (sub) $("#sub-back").addEventListener("click", () => { S.drawerSub = null; loadDrawerBody(true); });
    $$("[data-open-sub]", body).forEach((b) => b.addEventListener("click", () => {
      S.drawerTab = "subs"; S.drawerSub = b.dataset.openSub; S.convSig = "";
      $$("#drawer-tabs button").forEach((x) => x.classList.toggle("on", x.dataset.tab === "subs"));
      loadDrawerBody(true);
    }));
    if (scrollEnd || atBottom) body.scrollTop = body.scrollHeight;
  } catch (e) {
    body.innerHTML = `<p class="hint">${esc(e.message)}</p>`;
  }
}

function convHTML(conv) {
  if (conv.error) return `<p class="hint">${esc(conv.error)}</p>`;
  const out = [];
  if (conv.omitted) out.push(`<div class="omitted">前面還有 ${conv.omitted} 項沒顯示</div>`);
  for (const it of conv.items) {
    if (it.kind === "user") {
      out.push(`<div class="msg user"><div class="who"><span>你／交棒的人</span><span>${fmtTime(it.ts)}</span></div><div class="text">${esc(it.text)}</div></div>`);
    } else if (it.kind === "assistant") {
      out.push(`<div class="msg assistant"><div class="who"><span>它</span><span>${fmtTime(it.ts)}</span><span>${esc(it.model || "")}</span></div><div class="text">${md(it.text)}</div></div>`);
    } else if (it.kind === "thinking") {
      out.push(`<details class="think"><summary>💭 想了一下${it.text ? "" : "（內容沒有存下來）"}</summary>${it.text ? `<div class="tt">${esc(it.text)}</div>` : ""}</details>`);
    } else if (it.kind === "tool") {
      const cls = it.result === null ? "run" : it.is_error ? "err" : "ok";
      const icon = it.result === null ? "…" : it.is_error ? "✕" : "✓";
      out.push(`<details class="tool ${cls}"><summary><span class="ti">${icon}</span><span class="tn">${esc(it.name)}</span><span class="tb">${esc(it.brief)}</span></summary>
        <pre>${esc(it.input)}</pre>${it.result !== null ? `<pre class="res">${esc(it.result)}</pre>` : ""}
        ${it.subagent ? `<button type="button" class="btn small sub-link" data-open-sub="${esc(it.subagent)}">打開這個子 agent 的對話 →</button>` : ""}</details>`);
    }
  }
  for (const t of conv.talks || []) {
    if (!conv.items.some((i) => i.kind === "user" && i.text.trim() === t.text.trim())) {
      out.push(`<div class="msg user"><div class="who"><span>你（送出中）</span><span>${fmtTime(t.at)}</span></div><div class="text">${esc(t.text)}</div></div>`);
    }
  }
  return out.join("") || `<p class="hint">還沒有對話。</p>`;
}

function subsHTML(card) {
  if (!card.subagents.length) return `<p class="hint">這一隻沒有派出子 agent。（Agent View 的清單也不會列子 agent；這裡直接讀它的紀錄檔。）</p>`;
  return card.subagents.map((s) => `
    <div class="sub-card" data-sub="${esc(s.id)}"><b>${esc(s.description || s.id)}</b>
      <small>${esc(s.agent_type)} · ${esc(s.model)} · ${fmtUsd(s.usd)} · 出 ${fmtTok(s.output)}${s.finished ? " · 做完了" : ""}</small></div>`).join("");
}

function infoHTML(card) {
  const t = card.tokens;
  const rows = [
    ["session id", `<span class="mono">${esc(card.session_id || "—")}</span>`],
    ["短 id", `<span class="mono">${esc(card.short_id || "—")}</span>`],
    ["CLI 的名字", esc(card.cli_name || "—")],
    ["CLI 的狀態字", `<span class="mono">${esc(card.status_raw || "—")}</span>`],
    ["在哪裡做", `<span class="mono">${esc(card.cwd || "—")}</span>`],
    ["用過的 model", esc((card.models || []).join(", ") || "—")],
    ["工具呼叫", String(card.tool_calls || 0)],
    ["原本的任務", esc(card.task || "—")],
  ];
  return `<div class="info">
    <div class="tok-grid">
      <div class="tok"><small>估算花費（API 牌價）</small><b class="money">${fmtUsd(t.usd)}</b></div>
      <div class="tok" title="CLI 偶爾寫進對話檔的 cost-state：不一定是最新的，看起來也不含子 agent"><small>CLI 自己記的（不一定最新、不含子 agent）</small><b>${card.cli_usd != null ? fmtUsd(card.cli_usd) : "—"}</b></div>
      <div class="tok"><small>輸出 token</small><b>${fmtTok(t.output)}</b></div>
      <div class="tok"><small>新讀入（輸入＋寫快取）</small><b>${fmtTok(t.input + t.cache_write)}</b></div>
      <div class="tok"><small>快取讀（便宜）</small><b>${fmtTok(t.cache_read)}</b></div>
      <div class="tok"><small>現在的脈絡大小</small><b>${fmtTok(card.context_tokens)}</b></div>
    </div>
    <dl>${rows.map(([k, v]) => `<dt>${k}</dt><dd>${v}</dd>`).join("")}</dl>
    <p class="hint">終端機裡直接接手：<code>claude attach ${esc(card.short_id || card.session_id)}</code></p>
  </div>`;
}

// ------------------------------------------------------------ 機器人對話框
async function openRobot(scope, name, project) {
  const dlg = $("#robot-dialog");
  try {
    const q = scope === "project" ? `?project=${encodeURIComponent(project)}` : "";
    const r = await api(`/api/robots/${encodeURIComponent(scope)}/${encodeURIComponent(name)}${q}`);
    S.robotDlg = r;
    $("#robot-title").textContent = `機器人：${r.name}`;
    const where = r.scope === "project" ? `專案 ${r.project} 的 .claude/agents/${r.file}` : r.scope === "user" ? `~/.claude/agents/${r.file}` : `倉庫 robots/${r.file}`;
    $("#robot-view").innerHTML = `
      <div class="robot-detail"><div>${avatar(r.color, "working", 52)}</div><div><div class="rd-name">${esc(r.name)}</div>
        <div class="rd-desc">${esc(r.description)}</div><div class="hint">${esc(where)}</div></div></div>
      <div class="tags" style="margin-bottom:10px">${[r.model && "model " + r.model, r.effort && "effort " + r.effort, r.max_turns && "≤" + r.max_turns + " 輪",
        r.isolation && "isolation " + r.isolation, r.omit_claude_md && "不讀 CLAUDE.md", ...(r.tools || [])].filter(Boolean).map((x) => `<span class="tag">${esc(x)}</span>`).join("")}</div>
      ${(r.problems || []).map((p) => `<p style="color:var(--st-failed)">✕ ${esc(p)}</p>`).join("")}
      <pre>${esc(r.body)}</pre>
      ${r.scope === "catalog" ? `<button type="button" class="btn" id="rv-copy">複製到「${esc(S.meta.projects.find((p) => p.id === S.shelfProject)?.name || "")}」</button>` : ""}`;
    const cp = $("#rv-copy");
    if (cp) cp.addEventListener("click", async () => { await copyCatalog(S.shelfProject, [r.name]); dlg.close(); });
    $("#robot-view").hidden = false;
    $("#robot-edit").hidden = true;
    $("#r-save").hidden = true;
    $("#r-edit-btn").hidden = false;
    dlg.showModal();
  } catch (e) { toast(e.message, "bad"); }
}

function openRobotEditor(base) {
  const r = base || { name: "", description: "", model: "haiku", effort: "low", max_turns: 15, tools: ["Read", "Glob", "Grep"], color: "blue", body: "你是…\n\n做完用這個格式回報：\n## 結論\n## 不確定的\n" };
  $("#robot-title").textContent = base ? `編輯／另存：${r.name}` : "新機器人";
  $("#r-name").value = r.name || "";
  $("#r-desc").value = r.description || "";
  const m = S.meta;
  $("#r-model").innerHTML = `<option value="">（照預設）</option>` + m.models.map((x) => `<option ${x === r.model ? "selected" : ""}>${x}</option>`).join("");
  $("#r-effort").innerHTML = `<option value="">（照預設）</option>` + m.efforts.map((x) => `<option ${x === r.effort ? "selected" : ""}>${x}</option>`).join("");
  $("#r-turns").value = r.max_turns || "";
  $("#r-tools").value = (r.tools || []).join(", ");
  $("#r-iso").checked = r.isolation === "worktree";
  $("#r-omit").checked = !!r.omit_claude_md;
  $("#r-body").value = r.body || "";
  $("#r-overwrite").checked = false;
  $("#r-target").innerHTML = m.projects.map((p) => `<option value="${esc(p.id)}" ${p.id === (r.project || S.shelfProject) ? "selected" : ""}>專案：${esc(p.name)}</option>`).join("") +
    `<option value="" ${r.scope === "user" ? "selected" : ""}>使用者層 ~/.claude/agents</option>`;
  const colors = $("#r-colors");
  colors.innerHTML = "顏色 " + COLORS.map((c) => `<button type="button" data-color="${c}" class="${c === r.color ? "on" : ""}" style="--bot:var(--bot-${c})" title="${c}"></button>`).join("");
  colors.dataset.value = r.color || "";
  $$("button", colors).forEach((b) => b.addEventListener("click", () => {
    colors.dataset.value = b.dataset.color;
    $$("button", colors).forEach((x) => x.classList.toggle("on", x === b));
  }));
  $("#robot-view").hidden = true;
  $("#robot-edit").hidden = false;
  $("#r-save").hidden = false;
  $("#r-edit-btn").hidden = true;
  const dlg = $("#robot-dialog");
  if (!dlg.open) dlg.showModal();
}

async function saveRobot() {
  const payload = {
    project: $("#r-target").value || null,
    overwrite: $("#r-overwrite").checked,
    robot: {
      name: $("#r-name").value.trim(),
      description: $("#r-desc").value.trim(),
      model: $("#r-model").value,
      effort: $("#r-effort").value,
      maxTurns: $("#r-turns").value,
      tools: $("#r-tools").value,
      color: $("#r-colors").dataset.value,
      isolation: $("#r-iso").checked ? "worktree" : "",
      omitClaudeMd: $("#r-omit").checked,
      body: $("#r-body").value,
    },
  };
  try {
    const r = await api("/api/robots/save", { method: "POST", body: payload });
    toast(`存好了：${r.file}`, "good");
    $("#robot-dialog").close();
    await loadShelf();
  } catch (e) { toast(e.message, "bad"); }
}

// ------------------------------------------------------------ 接線
function wire() {
  $("#btn-refresh").addEventListener("click", () => poll(true));
  $("#shelf-project").addEventListener("change", (ev) => {
    S.shelfProject = ev.target.value;
    localStorage.setItem("av.shelfProject", S.shelfProject);
    renderShelf();
  });
  $("#btn-copy-catalog").addEventListener("click", () => copyCatalog(S.shelfProject, null));
  $("#btn-new-robot").addEventListener("click", () => openRobotEditor(null));
  $("#r-edit-btn").addEventListener("click", () => openRobotEditor(S.robotDlg));
  $("#robot-form").addEventListener("submit", (ev) => {
    if (ev.submitter && ev.submitter.value === "save") { ev.preventDefault(); saveRobot(); }
  });

  const form = $("#dispatch-form");
  ["#d-robot", "#d-desk", "#d-name", "#d-task"].forEach((s) => $(s).addEventListener("input", () => schedulePreview()));
  $$('input[name="d-mode"]').forEach((el) => el.addEventListener("change", () => schedulePreview(0)));
  form.addEventListener("submit", (ev) => {
    if (ev.submitter && ev.submitter.value === "go") { ev.preventDefault(); submitDispatch(); }
  });

  $("#drawer-close").addEventListener("click", closeDrawer);
  $$("#drawer-tabs button").forEach((b) => b.addEventListener("click", () => {
    S.drawerTab = b.dataset.tab;
    S.drawerSub = null;
    S.convSig = "";
    $$("#drawer-tabs button").forEach((x) => x.classList.toggle("on", x === b));
    loadDrawerBody(true);
  }));
  $("#rename-form").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const name = $("#rename-input").value.trim();
    try {
      await api(`/api/agents/${encodeURIComponent(S.drawerKey)}/rename`, { method: "POST", body: { name } });
      toast(name ? `改名為「${name}」（只改這個 app 的顯示名字）` : "改回 CLI 的名字", "good");
      $("#rename-input").blur();
      poll(true);
    } catch (e) { toast(e.message, "bad"); }
  });
  $("#talk-form").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const text = $("#talk-text").value.trim();
    if (!text) return;
    const key = S.drawerKey;
    const btn = $('#talk-form button[type="submit"]');
    btn.disabled = true;
    try {
      await api(`/api/agents/${encodeURIComponent(key)}/talk`, { method: "POST", body: { message: text, stop_first: $("#stop-first").checked } });
      $("#talk-text").value = "";
      toast("送出了", "good");
      S.convSig = "";
      await poll(true);
      loadDrawerBody(true);
    } catch (e) { toast(e.message, "bad"); } finally { btn.disabled = false; }
  });
  $("#talk-text").addEventListener("keydown", (ev) => {
    if (ev.key === "Enter" && (ev.ctrlKey || ev.metaKey)) { ev.preventDefault(); $("#talk-form").requestSubmit(); }
  });
  $("#btn-handoff").addEventListener("click", () => startHandoff(S.drawerKey));
  $("#btn-stop").addEventListener("click", () => stopAgent(S.drawerKey));
  $("#btn-rm").addEventListener("click", () => removeAgent(S.drawerKey));
  $("#btn-hide").addEventListener("click", async () => {
    try {
      await api(`/api/agents/${encodeURIComponent(S.drawerKey)}/hide`, { method: "POST" });
      toast("收起來了（帳本照算）", "good");
      closeDrawer();
      poll(true);
    } catch (e) { toast(e.message, "bad"); }
  });
  document.addEventListener("keydown", (ev) => {
    if (ev.key === "Escape" && !document.querySelector("dialog[open]") && S.drawerKey) closeDrawer();
  });
  document.addEventListener("visibilitychange", () => { if (!document.hidden) poll(); });
}

async function main() {
  initTheme();
  wire();
  try {
    S.meta = await api("/api/meta");
    await loadShelf();
  } catch (e) {
    showBanner("讀不到設定：" + e.message);
  }
  poll();
}

main();
