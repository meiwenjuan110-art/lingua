// AI 英语助手：聊天框（多轮问答 + 选中文字加入备忘录）+ flomo 式每日定期回顾。
import { get, post, put, patch, del } from "./api.js";
import { icon, esc, toast, confirmDialog } from "./ui.js";

function hydrate(root) {
  root.querySelectorAll("[data-ico]").forEach((el) => {
    if (el.dataset.icoDone) return;
    el.innerHTML = icon(el.dataset.ico);
    el.dataset.icoDone = "1";
  });
}

/* ---------------- dependency-free safe Markdown renderer ----------------
 * Supports what chat models actually emit: headings (#..######), bold/italic, both * and _
 * emphasis, inline code (incl. multi-backtick spans), fenced code blocks (with optional info
 * string), ordered/unordered/task lists (2-space nesting), blockquotes, horizontal rules,
 * simple tables, auto links, and hard line breaks. Input is escaped first, so raw HTML in the
 * model output is rendered as text (XSS-safe).
 */
const MD_ESC = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
function mdEscape(value) {
  return String(value ?? "").replace(/[&<>"']/g, (ch) => MD_ESC[ch]);
}

function mdInline(text) {
  const codes = [];
  let out = mdEscape(text);
  // inline code spans: `x`, ``x``, ```x``` (protect them from later emphasis/escaping passes)
  out = out.replace(/(`+)([^`\n][\s\S]*?)\1(?!`)/g, (m, ticks, inner) => {
    codes.push(inner);
    return `\u0000C${codes.length - 1}\u0000`;
  });
  out = out.replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>");
  out = out.replace(/\*\*(.+?)\*$/g, "<strong>$1</strong>");
  out = out.replace(/\*\*$/, "");
  out = out.replace(/__(.+?)__/g, "<strong>$1</strong>");
  out = out.replace(/(^|[^\w*])_(.+?)_(?=$|[^\w])/g, "$1<em>$2</em>");
  out = out.replace(/~~(.+?)~~/g, "<del>$1</del>");
  // *italic*: require a non-space after the opening star so "a * b" or "1 * 2" is untouched
  out = out.replace(/(^|[^*])\*([^\s*](?:[^*\n]*?[^\s*])?)\*(?!\*)/g, "$1<em>$2</em>");
  out = out.replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g, '<a href="$2" target="_blank" rel="noopener noreferrer">$1</a>');
  out = out.replace(/(^|[\s(])(https?:\/\/[^\s<>()]+)/g, '$1<a href="$2" target="_blank" rel="noopener noreferrer">$2</a>');
  out = out.replace(/\u0000C(\d+)\u0000/g, (_, idx) => `<code>${codes[Number(idx)]}</code>`);
  return out;
}

function mdIsTableSep(line) {
  return /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)+\|?\s*$/.test(line);
}

export function renderMarkdown(text) {
  const src = String(text ?? "").replace(/\r\n?/g, "\n");
  const lines = src.split("\n");
  const out = [];
  let i = 0;
  let para = [];
  const flushPara = () => {
    if (!para.length) return;
    out.push(`<p>${para.map((l) => mdInline(l)).join("<br/>")}</p>`);
    para = [];
  };

  while (i < lines.length) {
    const line = lines[i];

    // fenced code block ```lang ... ```
    const fence = line.match(/^\s*(```+|~~~+)\s*([\w+-]*)\s*$/);
    if (fence) {
      flushPara();
      const marker = fence[1].slice(0, 3);
      const lang = fence[2] || "";
      const buf = [];
      i += 1;
      while (i < lines.length && !lines[i].trim().startsWith(marker)) { buf.push(lines[i]); i += 1; }
      if (i < lines.length) i += 1; // closing fence
      out.push(`<pre class="ai-code${lang ? " lang-" + mdEscape(lang) : ""}"><code>${mdEscape(buf.join("\n"))}</code></pre>`);
      continue;
    }

    if (!line.trim()) { flushPara(); i += 1; continue; }

    // horizontal rule
    if (/^\s*([-*_])(\s*\1){2,}\s*$/.test(line)) { flushPara(); out.push("<hr/>"); i += 1; continue; }

    // heading #..######
    const heading = line.match(/^\s{0,3}(#{1,6})\s+(.+?)\s*#*\s*$/);
    if (heading) {
      flushPara();
      const level = heading[1].length;
      out.push(`<h${level} class="ai-h${level}">${mdInline(heading[2])}</h${level}>`);
      i += 1;
      continue;
    }

    // simple pipe table (header + separator + rows)
    if (line.includes("|") && i + 1 < lines.length && mdIsTableSep(lines[i + 1])) {
      flushPara();
      const splitRow = (row) => row.trim().replace(/^\|/, "").replace(/\|$/, "").split("|").map((c) => c.trim());
      const header = splitRow(line);
      i += 2;
      const rows = [];
      while (i < lines.length && lines[i].includes("|") && lines[i].trim()) { rows.push(splitRow(lines[i])); i += 1; }
      out.push(`<div class="ai-table-wrap"><table class="ai-table"><thead><tr>${header.map((c) => `<th>${mdInline(c)}</th>`).join("")}</tr></thead><tbody>${rows.map((r) => `<tr>${r.map((c) => `<td>${mdInline(c)}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`);
      continue;
    }

    // blockquote (collect consecutive > lines)
    if (/^\s{0,3}>\s?/.test(line)) {
      flushPara();
      const buf = [];
      while (i < lines.length && /^\s{0,3}>\s?/.test(lines[i])) { buf.push(lines[i].replace(/^\s{0,3}>\s?/, "")); i += 1; }
      out.push(`<blockquote class="ai-quote">${buf.map((l) => mdInline(l)).join("<br/>")}</blockquote>`);
      continue;
    }

    // lists (unordered / ordered / task, 2-space nesting)
    if (/^\s*([-*+]|\d+[.)])\s+/.test(line)) {
      flushPara();
      const items = [];
      const listRe = /^(\s*)([-*+]|\d+[.)])\s+(.*)$/;
      while (i < lines.length) {
        const m = lines[i].match(listRe);
        if (!m) break;
        const indent = Math.min(m[1].length, 6);
        const ordered = /\d/.test(m[2]);
        let body = m[3];
        const task = body.match(/^\[([ xX])\]\s+(.*)$/);
        let prefix = "";
        if (task) prefix = task[1].toLowerCase() === "x" ? "☑ " : "☐ ";
        items.push({ indent, ordered, html: `${prefix}${mdInline(task ? task[2] : body)}` });
        i += 1;
        // continuation lines (indented, not a new list item)
        while (i < lines.length && /^\s{2,}\S/.test(lines[i]) && !listRe.test(lines[i])) {
          items[items.length - 1].html += "<br/>" + mdInline(lines[i].trim());
          i += 1;
        }
      }
      // build nested <ul>/<ol> by indent level
      let html = "";
      const stack = [];
      for (const it of items) {
        const tag = it.ordered ? "ol" : "ul";
        while (stack.length && it.indent < stack[stack.length - 1].indent) { html += `</li></${stack.pop().tag}>`; }
        if (!stack.length || it.indent > stack[stack.length - 1].indent) {
          html += `<${tag}>`;
          stack.push({ indent: it.indent, tag });
          html += `<li>${it.html}`;
        } else {
          html += `</li><li>${it.html}`;
        }
      }
      while (stack.length) { html += `</li></${stack.pop().tag}>`; }
      out.push(`<div class="ai-list">${html}</div>`);
      continue;
    }

    para.push(line);
    i += 1;
  }
  flushPara();
  return out.join("");
}

/* ============================================================ TUTOR (chat + recap) ============================================================ */

export async function renderTutor(view, ctx) {
  document.title = "AI 英语助手 · LINGUA 精听工坊";
  const [settings, sessions, recap, stats] = await Promise.all([
    get("/ai/settings").catch(() => ({ refuse_non_english: false })),
    get("/ai/chat/sessions").catch(() => ({ items: [] })),
    get("/memos/daily-review").catch(() => null),
    get("/memos/stats").catch(() => null),
  ]);

  const state = {
    sessionId: null,
    messages: [],
    sessions: sessions.items || [],
    refuse: !!settings.refuse_non_english,
    sending: false,
    recap: recap,
    stats: stats,
    selection: "",   // selected text from an assistant answer
    selectionMsgId: null,
  };
  if (state.sessions.length) {
    // resume the most recent conversation
    try {
      const detail = await get(`/ai/chat/sessions/${state.sessions[0].id}`);
      state.sessionId = detail.id;
      state.messages = detail.messages || [];
    } catch (e) { /* start fresh */ }
  }

  view.innerHTML = `
    <div class="page-enter tutor-page">
      <div class="page-head">
        <div>
          <span class="eyebrow">${icon("sparkles")} AI ENGLISH TUTOR</span>
          <h1>AI 英语助手</h1>
          <p>输入一个单词、一个句子，或者请我修改你的英文写作——我会解释意思、纠正错误并给出反馈。从我的回答里选中喜欢的词组和句子，就能存进备忘录。</p>
        </div>
        <div class="row wrap">
          <button class="btn outline" id="newChatBtn">${icon("plus")} 新对话</button>
        </div>
      </div>

      <div class="tutor-layout">
        <aside class="tutor-side">
          <div class="tutor-side-title">${icon("message")} 最近对话</div>
          <div id="tutorSessionList" class="tutor-sessions"></div>
          <div class="tutor-refuse-box">
            <div class="tutor-refuse-head">
              <strong>${icon("lock")} 拒绝回答</strong>
              <label class="switch"><input type="checkbox" id="refuseToggle" ${state.refuse ? "checked" : ""} /><span></span></label>
            </div>
            <p class="small muted">开启后，我只能回答英语学习相关的问题（单词、句子意思、用法、语法、翻译、写作修改）；范围外的问题会被拒绝回答。默认关闭。</p>
          </div>

          <div class="tutor-help-box">
            <div class="tutor-help-head">
              <strong>${icon("info")} 怎么用这个界面</strong>
              <button type="button" class="tutor-help-toggle" id="tutorHelpToggle" aria-expanded="true">收起</button>
            </div>
            <ol class="tutor-help-steps" id="tutorHelpSteps">
              <li><b>提问</b>：在下方输入框输入单词、短语或句子（如 <code>architecture 是什么意思</code>），按 <b>Enter</b> 或点 <b>「发送」</b>。也可以点输入框上方的 <b>快捷示例</b>。</li>
              <li><b>让它纠错</b>：输入 <code>Please correct: 你的英文句子</code>，我会<b>指出问题</b>并给出<b>修改后的句子</b>与原因。</li>
              <li><b>多轮追问</b>：同一个对话里可以继续问「再来个例句」「和它相近的词」，我会记住上下文；左侧 <b>「最近对话」</b> 可随时切回历史，点 <b>「新对话」</b> 重新开始。</li>
              <li><b>存进备忘录</b>：用鼠标<b>选中</b>我回答里的词组或句子，会弹出 <b>「加入备忘录」</b>；也可以点回答下方的 <b>「整条存入备忘录」</b>。可补充<b>备注和标签</b>（如 <code>写作 例句</code>）。</li>
              <li><b>备忘录页</b>：侧栏 <b>「备忘录」</b> 里可以<b>搜索</b>、按<b>标签筛选</b>、<b>编辑</b>或<b>删除</b>已保存的内容。</li>
              <li><b>每日回顾</b>：页面底部每天会挑一批旧备忘录让你回看，看完点 <b>「回顾完了」</b>，全部看完即今日完成。</li>
              <li><b>拒绝回答</b>：打开左侧<b>开关</b>后，我只回答英语学习相关问题，其他问题会礼貌拒绝；再关掉即可恢复正常。</li>
            </ol>
          </div>
        </aside>

        <section class="tutor-chat">
          <div id="tutorMessages" class="tutor-messages"></div>
          <div id="tutorComposer" class="tutor-composer">
            <textarea id="tutorInput" rows="2" placeholder="输入单词或句子，例如：architecture 是什么意思 / 帮我把这段英文改得更地道…"></textarea>
            <div class="tutor-composer-foot">
              <div class="tutor-quick">
                ${["architecture 是什么意思", "请帮我纠正这句话的语法", "take into account 怎么用"].map((t) => `<button type="button" class="chip soft tutor-quick-chip" data-quick="${esc(t)}">${esc(t)}</button>`).join("")}
              </div>
              <button class="btn" id="tutorSendBtn" type="button">${icon("arrowRight")} 发送</button>
            </div>
          </div>
        </section>
      </div>

      <section class="tutor-recap" id="tutorRecapCard"></section>
    </div>`;
  hydrate(view);

  const messagesEl = view.querySelector("#tutorMessages");
  const inputEl = view.querySelector("#tutorInput");
  const sessionListEl = view.querySelector("#tutorSessionList");
  const recapEl = view.querySelector("#tutorRecapCard");

  /* ---------- session list ---------- */
  function renderSessions() {
    if (!state.sessions.length) {
      sessionListEl.innerHTML = `<div class="small muted" style="padding:6px 2px">还没有对话，直接提问就会自动保存。</div>`;
      return;
    }
    sessionListEl.innerHTML = state.sessions.map((s) => `
      <button type="button" class="tutor-session ${s.id === state.sessionId ? "active" : ""}" data-sid="${esc(s.id)}">
        <span class="ts-title">${esc(s.title || "新的对话")}</span>
        <span class="ts-meta">${s.message_count || 0} 条 · ${esc((s.updated_at || "").slice(5, 16).replace("T", " "))}</span>
      </button>`).join("");
    sessionListEl.querySelectorAll("[data-sid]").forEach((btn) => btn.addEventListener("click", async () => {
      await loadSession(btn.dataset.sid);
    }));
  }

  async function loadSession(sid) {
    try {
      const detail = await get(`/ai/chat/sessions/${sid}`);
      state.sessionId = detail.id;
      state.messages = detail.messages || [];
      renderSessions();
      renderMessages();
    } catch (err) { toast(err.message || "加载对话失败", "error"); }
  }

  /* ---------- messages ---------- */
  function renderMessages() {
    if (!state.messages.length) {
      messagesEl.innerHTML = `
        <div class="tutor-empty">
          <div class="tutor-empty-ico">${icon("sparkles")}</div>
          <strong>想从哪句话开始？</strong>
          <p>问单词意思、问句子翻译、让我纠正语法，或者贴一段英文让我给修改意见。</p>
        </div>`;
      return;
    }
    const renderOne = (m) => {
      if (m.role === "user") {
        return `<div class="tutor-msg user"><div class="bubble">${esc(m.content)}</div></div>`;
      }
      if (m.error && !m.content) {
        return `<div class="tutor-msg assistant"><div class="bubble error">${esc(m.error)}</div></div>`;
      }
      const body = m.refused
        ? `<div class="bubble ai refused">${esc(m.content)}</div>`
        : `<div class="bubble ai">${renderMarkdown(m.content)}
            <div class="msg-tools"><span class="ai-hint">选中文字即可加入备忘录</span><button type="button" class="btn ghost sm" data-memo-msg="${m.id}">${icon("bookmark")} 整条存入备忘录</button></div>
          </div>`;
      return `<div class="tutor-msg assistant">${body}</div>`;
    };
    messagesEl.innerHTML = state.messages.map(renderOne).join("")
      + (state.sending ? `<div class="tutor-msg assistant"><div class="bubble ai typing"><span class="spinner" style="width:14px;height:14px"></span> 正在思考…</div></div>` : "");
    messagesEl.scrollTop = messagesEl.scrollHeight;
    messagesEl.querySelectorAll("[data-memo-msg]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const msg = state.messages.find((x) => String(x.id) === btn.dataset.memoMsg);
        if (msg) openMemoDialog(msg.content, msg.id);
      });
    });
  }

  /* ---------- selection capture → floating "add to memo" ---------- */
  let floatBtn = null;
  function clearFloat() { if (floatBtn) { floatBtn.remove(); floatBtn = null; } }
  function selectionInsideAssistant() {
    const sel = window.getSelection();
    if (!sel || sel.isCollapsed) return null;
    const text = sel.toString().trim();
    if (!text) return null;
    let node = sel.anchorNode;
    if (!node) return null;
    const el = node.nodeType === 3 ? node.parentElement : node;
    const bubble = el && el.closest && el.closest(".tutor-msg.assistant .bubble.ai");
    if (!bubble) return null;
    const holder = bubble.closest(".tutor-msg.assistant");
    const idx = [...messagesEl.querySelectorAll(".tutor-msg.assistant")].indexOf(holder);
    const assistantMsgs = state.messages.filter((m) => m.role === "assistant");
    const msg = assistantMsgs[idx] || null;
    return { text: text.slice(0, 2000), msgId: msg ? msg.id : null, rect: sel.getRangeAt(0).getBoundingClientRect() };
  }
  messagesEl.addEventListener("mouseup", () => {
    setTimeout(() => {
      const info = selectionInsideAssistant();
      if (!info) { clearFloat(); return; }
      clearFloat();
      floatBtn = document.createElement("button");
      floatBtn.type = "button";
      floatBtn.className = "tutor-float-memo";
      floatBtn.innerHTML = `${icon("bookmark")} 加入备忘录`;
      floatBtn.style.top = `${Math.max(8, info.rect.top - 40)}px`;
      floatBtn.style.left = `${Math.max(8, Math.min(window.innerWidth - 150, info.rect.left + info.rect.width / 2 - 50))}px`;
      floatBtn.addEventListener("mousedown", (e) => e.preventDefault());
      floatBtn.addEventListener("click", () => {
        const cur = selectionInsideAssistant() || info;
        clearFloat();
        window.getSelection()?.removeAllRanges();
        openMemoDialog(cur.text, cur.msgId);
      });
      document.body.appendChild(floatBtn);
    }, 10);
  });
  document.addEventListener("mousedown", (e) => { if (floatBtn && !floatBtn.contains(e.target)) clearFloat(); });

  /* ---------- memo dialog ---------- */
  function openMemoDialog(content, msgId) {
    const root = document.getElementById("modalRoot") || document.body;
    const wrap = document.createElement("div");
    wrap.className = "modal-backdrop open tutor-memo-modal";
    wrap.innerHTML = `
      <div class="modal-panel" style="width:min(560px,100%)">
        <div class="row" style="justify-content:space-between;align-items:center;margin-bottom:10px">
          <strong>${icon("bookmark")} 加入备忘录</strong>
          <button type="button" class="icon-btn" data-close="1">${icon("x")}</button>
        </div>
        <label class="small muted">内容（可编辑）</label>
        <textarea id="memoContent" rows="3">${esc(content || "")}</textarea>
        <label class="small muted">备注 / 你的理解（可选）</label>
        <input id="memoNote" type="text" placeholder="例如：这个词在句子里是「结构」的意思" maxlength="1000" />
        <label class="small muted">标签（空格分隔，例如：写作 例句）</label>
        <input id="memoTags" type="text" placeholder="写作 例句" />
        <div class="row" style="justify-content:flex-end;gap:8px;margin-top:6px">
          <button type="button" class="btn ghost" data-close="1">取消</button>
          <button type="button" class="btn" id="memoSaveBtn">${icon("check")} 保存备忘录</button>
        </div>
      </div>`;
    root.appendChild(wrap);
    hydrate(wrap);
    wrap.querySelectorAll("[data-close]").forEach((b) => b.addEventListener("click", () => wrap.remove()));
    wrap.addEventListener("click", (e) => { if (e.target === wrap) wrap.remove(); });
    wrap.querySelector("#memoSaveBtn").addEventListener("click", async () => {
      const text = wrap.querySelector("#memoContent").value.trim();
      if (!text) { toast("内容不能为空", "error"); return; }
      const tags = wrap.querySelector("#memoTags").value.split(/\s+/).map((t) => t.trim()).filter(Boolean);
      try {
        await post("/memos", {
          content: text,
          note: wrap.querySelector("#memoNote").value.trim() || undefined,
          tags,
          source_message_id: msgId || undefined,
        });
        wrap.remove();
        toast("已加入备忘录，可在「备忘录」页回顾");
        state.stats = await get("/memos/stats").catch(() => state.stats);
        loadRecap();
      } catch (err) { toast(err.message || "保存失败", "error"); }
    });
  }

  /* ---------- send ---------- */
  async function sendMessage(text) {
    const msg = (text || "").trim();
    if (!msg || state.sending) return;
    state.sending = true;
    state.messages.push({ id: "tmp", role: "user", content: msg });
    inputEl.value = "";
    renderMessages();
    try {
      const resp = await post("/ai/chat/ask", { message: msg, session_id: state.sessionId || undefined }, { timeout: 60000 });
      state.sessionId = resp.session_id;
      // replace optimistic message with persisted ones
      state.messages.pop();
      state.messages.push(resp.user_message, resp.assistant_message);
      if (resp.assistant_message?.refused) toast("已按「拒绝回答」设置拒绝：只回答英语学习相关的问题", "info", 3200);
      else if (resp.assistant_message?.error) toast(resp.assistant_message.error, "error", 3600);
      const fresh = await get("/ai/chat/sessions").catch(() => null);
      if (fresh) { state.sessions = fresh.items || []; renderSessions(); }
    } catch (err) {
      state.messages.pop();
      toast(err.message || "发送失败", "error");
    } finally {
      state.sending = false;
      renderMessages();
      inputEl?.focus();
    }
  }

  /* ---------- recap (flomo style) ---------- */
  async function loadRecap() {
    state.recap = await get("/memos/daily-review").catch(() => state.recap);
    renderRecap();
  }
  function renderRecap() {
    const r = state.recap;
    if (!r) { recapEl.innerHTML = ""; return; }
    const reviewed = new Set(r.reviewed_ids || []);
    if (!r.total) {
      recapEl.innerHTML = `
        <div class="recap-head"><div><h2>${icon("refresh")} 每日回顾</h2><p>每天定期回顾一批以前记下的备忘录，像 flomo 一样，帮你把看过的东西真正记住。</p></div></div>
        <div class="recap-empty"><p>还没有可回顾的备忘录。先去上方问几个单词或句子，把喜欢的表达存进来吧。</p></div>`;
      return;
    }
    recapEl.innerHTML = `
      <div class="recap-head">
        <div><h2>${icon("refresh")} 每日回顾 <span class="badge">${esc(r.review_date)}</span></h2>
          <p>每天定期回顾一批以前记下的备忘录（flomo 风格）。已复习 ${r.reviewed_count} / ${r.total}${r.completed ? " · 今日已完成" : ""}</p></div>
        <div class="recap-progress"><div class="rs-progress-track"><span style="width:${Math.round((r.reviewed_count / r.total) * 100)}%"></span></div></div>
      </div>
      <div class="recap-grid">
        ${r.items.map((m) => `
          <article class="recap-card ${reviewed.has(m.id) ? "done" : ""}">
            <div class="recap-card-body">${esc(m.content)}</div>
            ${m.note ? `<div class="recap-note">${esc(m.note)}</div>` : ""}
            <div class="recap-card-foot">
              <div class="recap-tags">${(m.tags || []).map((t) => `<span class="tag-chip">#${esc(t)}</span>`).join("")}</div>
              <button type="button" class="btn sm ${reviewed.has(m.id) ? "ghost" : "soft"}" data-mark="${m.id}" ${reviewed.has(m.id) ? "disabled" : ""}>
                ${reviewed.has(m.id) ? `${icon("check")} 已回顾` : icon("refresh") + " 回顾完了"}</button>
            </div>
            <div class="recap-meta small muted">${esc((m.created_at || "").slice(0, 10))} · 第 ${(m.review_count || 0) + 1} 次回顾</div>
          </article>`).join("")}
      </div>`;
    hydrate(recapEl);
    recapEl.querySelectorAll("[data-mark]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        try {
          state.recap = await post(`/memos/${btn.dataset.mark}/review-marked`, {});
          renderRecap();
        } catch (err) { toast(err.message || "操作失败", "error"); }
      });
    });
  }

  /* ---------- bind ---------- */
  view.querySelector("#tutorSendBtn")?.addEventListener("click", () => sendMessage(inputEl.value));
  inputEl?.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); sendMessage(inputEl.value); }
  });
  view.querySelectorAll("[data-quick]").forEach((b) => b.addEventListener("click", () => sendMessage(b.dataset.quick)));
  view.querySelector("#newChatBtn")?.addEventListener("click", async () => {
    state.sessionId = null;
    state.messages = [];
    renderMessages();
    inputEl?.focus();
  });
  view.querySelector("#refuseToggle")?.addEventListener("change", async (e) => {
    try {
      const resp = await put("/ai/settings", { refuse_non_english: e.target.checked });
      state.refuse = !!resp.refuse_non_english;
      toast(state.refuse ? "已开启「拒绝回答」：只回答英语学习相关的问题" : "已关闭「拒绝回答」");
    } catch (err) { e.target.checked = !e.target.checked; toast(err.message || "保存失败", "error"); }
  });

  const helpToggle = view.querySelector("#tutorHelpToggle");
  helpToggle?.addEventListener("click", () => {
    const steps = view.querySelector("#tutorHelpSteps");
    const box = view.querySelector(".tutor-help-box");
    const open = box.classList.toggle("collapsed");
    helpToggle.textContent = open ? "展开" : "收起";
    helpToggle.setAttribute("aria-expanded", open ? "false" : "true");
    if (steps) steps.style.display = open ? "none" : "";
  });

  renderSessions();
  renderMessages();
  renderRecap(); // 初始数据已在 Promise.all 里加载，无需再重复请求 /memos/daily-review
}

/* ============================================================ MEMOS page (flomo style) ============================================================ */

export async function renderMemos(view, ctx) {
  document.title = "备忘录 · LINGUA 精听工坊";
  let data = await get("/memos");
  let tags = data.tags || [];
  const state = { q: "", tag: "", editing: null };

  view.innerHTML = `
    <div class="page-enter memos-page">
      <div class="page-head">
        <div>
          <span class="eyebrow">${icon("bookmark")} MY MEMOS · FLOMO STYLE</span>
          <h1>备忘录</h1>
          <p>从 AI 回答里选中的词组、句子，或者自己随手记下的表达。按 flomo 的方式：随时记、按标签归类、每天回顾一批。</p>
        </div>
        <div class="row wrap">
          <a class="btn" href="#/tutor">${icon("sparkles")} 去问 AI</a>
          <button class="btn outline" id="newMemoBtn">${icon("plus")} 写一条</button>
        </div>
      </div>
      <div class="memo-toolbar">
        <div class="input-wrap">${icon("search")}<input id="memoSearch" class="field" type="search" placeholder="搜索备忘录内容或备注…" autocomplete="off" /></div>
        <div class="memo-tag-chips" id="memoTagChips"></div>
      </div>
      <div id="memoList" class="memo-list"></div>
    </div>`;
  hydrate(view);

  const listEl = view.querySelector("#memoList");
  const chipsEl = view.querySelector("#memoTagChips");
  const searchEl = view.querySelector("#memoSearch");

  function renderChips() {
    chipsEl.innerHTML = `
      <button type="button" class="chip soft ${!state.tag ? "active" : ""}" data-tag="">全部 ${data.all_total || 0}</button>
      ${tags.map((t) => `<button type="button" class="chip soft ${state.tag === t.tag ? "active" : ""}" data-tag="${esc(t.tag)}">#${esc(t.tag)} ${t.count}</button>`).join("")}`;
    chipsEl.querySelectorAll("[data-tag]").forEach((c) => c.addEventListener("click", async () => {
      state.tag = c.dataset.tag;
      await reload();
    }));
  }

  function renderList() {
    const items = data.items || [];
    if (!items.length) {
      listEl.innerHTML = `<div class="empty"><span style="display:contents;color:var(--muted-2)">${icon("bookmark")}</span><strong>还没有备忘录</strong><p>在 AI 回答里选中喜欢的词组或句子，点「加入备忘录」；也可以点右上角「写一条」。</p><a class="btn soft" href="#/tutor">去问 AI</a></div>`;
      return;
    }
    listEl.innerHTML = items.map((m) => `
      <article class="memo-card" data-id="${m.id}">
        <div class="memo-card-main">
          <div class="memo-content">${esc(m.content)}</div>
          ${m.note ? `<div class="memo-note">${icon("edit")} ${esc(m.note)}</div>` : ""}
          <div class="memo-meta">
            <div class="memo-tags">${(m.tags || []).map((t) => `<span class="tag-chip">#${esc(t)}</span>`).join("")}</div>
            <span class="small muted">${esc((m.created_at || "").slice(0, 16).replace("T", " "))}${m.source === "chat" ? " · 来自 AI 回答" : ""}${m.review_count ? ` · 已回顾 ${m.review_count} 次` : ""}</span>
          </div>
        </div>
        <div class="memo-actions">
          <button type="button" class="btn ghost sm" data-edit="${m.id}">${icon("edit")} 编辑</button>
          <button type="button" class="btn ghost sm" data-del="${m.id}" style="color:#b2523c">${icon("trash")} 删除</button>
        </div>
      </article>`).join("");
    listEl.querySelectorAll("[data-edit]").forEach((b) => b.addEventListener("click", () => {
      const memo = items.find((x) => String(x.id) === b.dataset.edit);
      if (memo) openMemoForm(memo);
    }));
    listEl.querySelectorAll("[data-del]").forEach((b) => b.addEventListener("click", async () => {
      const ok = await confirmDialog({ title: "删除这条备忘录？", message: "删除后不可恢复。", confirmText: "删除", danger: true });
      if (!ok) return;
      try { await del(`/memos/${b.dataset.del}`); toast("已删除"); await reload(); } catch (err) { toast(err.message || "删除失败", "error"); }
    }));
  }

  async function reload() {
    const params = new URLSearchParams();
    if (state.q) params.set("q", state.q);
    if (state.tag) params.set("tag", state.tag);
    data = await get(`/memos${params.toString() ? `?${params}` : ""}`);
    tags = data.tags || [];
    renderChips();
    renderList();
  }

  function openMemoForm(memo) {
    const isEdit = !!(memo && memo.id);
    const root = document.getElementById("modalRoot") || document.body;
    const wrap = document.createElement("div");
    wrap.className = "modal-backdrop open tutor-memo-modal";
    wrap.innerHTML = `
      <div class="modal-panel" style="width:min(560px,100%)">
        <div class="row" style="justify-content:space-between;align-items:center;margin-bottom:10px">
          <strong>${isEdit ? icon("edit") + " 编辑备忘录" : icon("plus") + " 写一条备忘录"}</strong>
          <button type="button" class="icon-btn" data-close="1">${icon("x")}</button>
        </div>
        <label class="small muted">内容</label>
        <textarea id="mfContent" rows="3" placeholder="一个单词、短语、句子，或任何你想记住的表达">${esc(memo ? memo.content : "")}</textarea>
        <label class="small muted">备注 / 你的理解</label>
        <input id="mfNote" type="text" value="${esc(memo ? (memo.note || "") : "")}" placeholder="你的理解或例句（可选）" maxlength="1000" />
        <label class="small muted">标签（空格分隔，例如：写作 例句）</label>
        <input id="mfTags" type="text" value="${esc(memo ? (memo.tags || []).join(" ") : "")}" placeholder="写作 例句" />
        <div class="row" style="justify-content:flex-end;gap:8px;margin-top:6px">
          <button type="button" class="btn ghost" data-close="1">取消</button>
          <button type="button" class="btn" id="mfSaveBtn">${icon("check")} 保存</button>
        </div>
      </div>`;
    root.appendChild(wrap);
    hydrate(wrap);
    wrap.querySelectorAll("[data-close]").forEach((b) => b.addEventListener("click", () => wrap.remove()));
    wrap.addEventListener("click", (e) => { if (e.target === wrap) wrap.remove(); });
    wrap.querySelector("#mfSaveBtn").addEventListener("click", async () => {
      const content = wrap.querySelector("#mfContent").value.trim();
      if (!content) { toast("内容不能为空", "error"); return; }
      const body = {
        content,
        note: wrap.querySelector("#mfNote").value.trim(),
        tags: wrap.querySelector("#mfTags").value.split(/\s+/).filter(Boolean),
      };
      try {
        if (isEdit) await patch(`/memos/${memo.id}`, body);
        else await post("/memos", body);
        wrap.remove();
        toast("已保存");
        await reload();
      } catch (err) { toast(err.message || "保存失败", "error"); }
    });
  }

  view.querySelector("#newMemoBtn")?.addEventListener("click", () => openMemoForm(null));

  let timer = null;
  searchEl?.addEventListener("input", () => {
    clearTimeout(timer);
    timer = setTimeout(() => { state.q = searchEl.value.trim(); reload(); }, 180);
  });

  renderChips();
  renderList();
}
