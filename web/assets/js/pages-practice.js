// PROP-02 Practice page: #/practice (type picker) and #/practice/:sessionId (answer card & result).
// Lazy-loaded, with lazy CSS injection so the first screen pays 0 CSS bytes.
import { get, post, api } from "./api.js";
import { icon, esc, toast } from "./ui.js";

function ensurePracticeCss() {
  if (document.getElementById("practiceCss")) return;
  const css = `
.pz-wrap{max-width:920px;margin:0 auto;display:flex;flex-direction:column;gap:16px}
.pz-card{padding:18px 20px;border-radius:14px;background:var(--card);border:1px solid var(--line)}
.pz-progress{height:7px;border-radius:99px;background:var(--line);overflow:hidden;margin:10px 0}
.pz-progress span{display:block;height:100%;background:var(--green);transition:width .25s}
.pz-options{display:flex;flex-direction:column;gap:8px;margin:14px 0}
.pz-opt{width:100%;min-height:44px;text-align:left;padding:11px 14px;border:1px solid var(--line);border-radius:10px;background:var(--bg);color:var(--text);cursor:pointer;font-size:14px}
.pz-opt:hover{border-color:var(--green)}
.pz-opt:disabled{cursor:default;opacity:.72}
.pz-opt.correct{border-color:var(--green);background:var(--soft)}
.pz-opt.wrong{border-color:var(--danger,#e25555)}
.pz-passage{padding:12px 14px;border:1px solid var(--line);border-radius:10px;line-height:1.75;font-size:14px}
.pz-passage mark{background:rgba(120,210,140,.28);padding:1px 2px;border-radius:3px}
.pz-kind-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:12px}
.pz-entry-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:10px;margin-top:12px}
.pz-entry{border:1px solid var(--line);border-radius:10px;padding:12px;text-align:left;background:var(--card);color:var(--text);cursor:pointer;min-height:88px}
.pz-entry:hover{border-color:var(--green)}
.pz-entry.disabled{opacity:.5;cursor:not-allowed}
.pz-result-item{padding:12px;border:1px solid var(--line);border-radius:10px;line-height:1.6}
@media(max-width:420px){.pz-card{padding:14px}.pz-opt{min-height:48px}}
`;
  const style = document.createElement("style");
  style.id = "practiceCss";
  style.textContent = css;
  document.head.appendChild(style);
}

function hydrate(root) {
  root.querySelectorAll("[data-ico]").forEach((el) => {
    if (!el.dataset.icoDone) { el.innerHTML = icon(el.dataset.ico); el.dataset.icoDone = "1"; }
  });
}

function highlightEvidence(passage, ev) {
  if (!ev || !Number.isInteger(ev.start_char) || !Number.isInteger(ev.end_char)) return esc(passage || "");
  const p = String(passage || "");
  return esc(p.slice(0, ev.start_char)) + "<mark>" + esc(p.slice(ev.start_char, ev.end_char)) + "</mark>" + esc(p.slice(ev.end_char));
}

function questionHtml(current) {
  const prompt = current.prompt || {};
  if (current.kind === "sentence") {
    return `<div class="pz-card">
      <span class="badge ok">句型仿写</span>
      <h2 style="margin:8px 0 4px;font-size:19px">${esc(prompt.pattern || "")}</h2>
      <div class="small muted">${esc(prompt.meaning_zh || "")} · 建议 ${esc(prompt.min_words || 4)}–${esc(prompt.max_words || 60)} 词</div>
      ${prompt.example_en ? `<div class="pz-passage" style="margin-top:10px" lang="en">${esc(prompt.example_en)}</div>` : ""}
      <textarea class="field" id="pzText" rows="3" style="width:100%;margin-top:12px" placeholder="用这个句型写一句自己的英文…"></textarea>
      <div class="tiny muted" id="pzWordCount" style="margin-top:4px">0 词（仅提示，不拦截提交）</div>
      <div class="row" style="justify-content:flex-end;margin-top:10px"><button class="btn" id="pzSubmit" type="button">${icon("check")} 提交仿写</button></div>
    </div>`;
  }
  const isReading = current.kind === "reading";
  return `<div class="pz-card">
    ${isReading ? `<span class="badge ok">${esc(prompt.passage_title || "阅读理解")}</span>
      <div class="pz-passage" style="margin:10px 0" lang="en">${esc(prompt.passage || "")}</div>` : `<span class="badge ok">选搭配</span>`}
    <h2 style="margin:8px 0;font-size:18px">${esc(prompt.question || prompt.stem || "")}</h2>
    <div class="pz-options" id="pzOptions">
      ${(prompt.options || []).map((o) => `<button type="button" class="pz-opt" data-choice="${esc(o.key)}">${esc(o.key)}. ${esc(o.text)}</button>`).join("")}
    </div>
  </div>`;
}

function resultHtml(data) {
  const s = data.session || {};
  const stats = s.total ? `已答 ${s.answered_count}/${s.total} · 答对 ${s.correct_count}` : "";
  const ev = data.evidence || {};
  return `<div class="pz-card">
    <div class="row wrap" style="gap:8px"><span class="badge ${data.correct ? "ok" : "err"}">${data.correct ? "答对了" : "再巩固一下"}</span>
      <span class="badge">得分 ${Math.round((data.score || 0) * 100)}%</span><span class="small muted">${stats}</span></div>
    <div style="margin-top:10px;line-height:1.65"><strong>参考答案：</strong>${esc(data.answer?.key || data.answer?.reference || "")}</div>
    ${data.explanation ? `<div class="small muted" style="margin-top:6px">${esc(data.explanation)}</div>` : ""}
    ${(data.feedback || []).length ? `<div class="small" style="margin-top:8px">${data.feedback.map((f) => `• ${esc(f)}`).join("<br>")}</div>` : ""}
    ${ev.quote ? `<div class="pz-passage" style="margin-top:10px" lang="en"><strong>原文依据：</strong>${highlightEvidence((data.passage || ""), ev)}</div>` : ""}
    <div class="row" style="justify-content:flex-end;margin-top:12px">
      <button class="btn" id="pzNext" type="button">${data.completed ? "查看本轮结果" : "下一题"} ${icon("arrowRight")}</button>
    </div>
  </div>`;
}

export async function renderPractice(view, ctx, param = "", query = {}) {
  ensurePracticeCss();
  if (!param) {
    document.title = "输出练习 · LINGUA 精听工坊";
    view.innerHTML = `<div class="page-enter pz-wrap"><div class="pz-card"><span class="spinner"></span> 正在加载练习题库…</div></div>`;
    try {
      const meta = await get("/practice/meta");
      const kinds = meta.kinds || [];
      view.innerHTML = `<div class="page-enter pz-wrap">
        <div class="pz-card"><span class="eyebrow">${icon("zap")} OUTPUT PRACTICE</span>
          <h1 style="margin:4px 0">选搭配 · 写句子 · 读短文找依据</h1>
          <p class="small muted" style="margin:0">答案与证据只在提交后揭晓；仿写可先拿规则反馈，AI 点评按需开启。</p>
        </div>
        <div class="pz-kind-grid">${kinds.map((k) => `
          <button type="button" class="pz-entry ${k.available_count ? "" : "disabled"}" data-kind="${esc(k.key)}" ${k.available_count ? "" : "disabled"}>
            <div class="row" style="justify-content:space-between"><strong>${esc(k.label)}</strong><span class="badge">${k.available_count} 题</span></div>
            <div class="small muted" style="margin-top:6px">${esc(k.desc)}</div>
          </button>`).join("")}</div>
      </div>`;
      hydrate(view);
      view.querySelectorAll("[data-kind]").forEach((b) => b.addEventListener("click", () => {
        location.hash = `#/practice?kind=${encodeURIComponent(b.dataset.kind)}`;
      }));
      if (query.kind && kinds.some((k) => k.key === query.kind && k.available_count)) {
        const s = await post("/practice/sessions", { kind: query.kind, limit: 5 });
        location.hash = `#/practice/${s.session_id}`;
      }
    } catch (err) {
      view.innerHTML = `<div class="page-enter empty"><strong>题库加载失败</strong><div class="small">${esc(err.message || "")}</div></div>`;
    }
    return;
  }

  document.title = "练习中 · LINGUA 精听工坊";
  view.innerHTML = `<div class="page-enter pz-wrap"><div class="pz-card"><span class="spinner"></span> 正在加载题目…</div></div>`;
  let session;
  try {
    session = await get(`/practice/sessions/${encodeURIComponent(param)}`);
  } catch (err) {
    view.innerHTML = `<div class="page-enter empty"><strong>找不到练习会话</strong><div class="small">${esc(err.message || "")}</div><a class="btn sm" href="#/practice">返回练习类型</a></div>`;
    return;
  }
  let current = session.current;
  let busy = false;

  function renderQuestion() {
    if (!current) { renderSummary(); return; }
    const pct = session.total ? Math.round((session.answered_count / session.total) * 100) : 0;
    view.innerHTML = `<div class="page-enter pz-wrap">
      <div class="pz-card dg-head">
        <div><span class="eyebrow">${icon("zap")} PRACTICE</span><h2 style="margin:4px 0">第 ${session.answered_count + 1} / ${session.total} 题</h2></div>
        <a class="btn outline sm" href="#/practice">返回类型</a>
        <div style="width:100%"><div class="pz-progress"><span style="width:${pct}%"></span></div></div>
      </div>
      <div id="pzQuestion">${questionHtml(current)}</div>
      <div id="pzFeedback"></div>
    </div>`;
    hydrate(view);
    const ta = view.querySelector("#pzText");
    if (ta) {
      ta.addEventListener("input", () => {
        const n = (ta.value.match(/[A-Za-z']+/g) || []).length;
        const wc = view.querySelector("#pzWordCount");
        if (wc) wc.textContent = `${n} 词（仅提示，不拦截提交）`;
      });
      view.querySelector("#pzSubmit")?.addEventListener("click", () => submit({ text: ta.value }));
    }
    view.querySelectorAll("[data-choice]").forEach((btn) => btn.addEventListener("click", () => {
      submit({ choice: btn.dataset.choice });
    }));
  }

  async function submit(answer) {
    if (busy || !current) return;
    busy = true;
    view.querySelectorAll("button").forEach((b) => { b.disabled = true; });
    try {
      const idem = `${session.session_id}:${current.item_id}:${Date.now()}`;
      const data = await api(`/practice/sessions/${encodeURIComponent(session.session_id)}/answers`, {
        method: "POST", body: { item_id: current.item_id, ...answer },
        headers: { "Idempotency-Key": idem },
      });
      const prevPassage = (current.prompt || {}).passage || "";
      current = data.next;
      session.answered_count = data.session.answered_count;
      session.total = data.session.total;
      session.correct_count = data.session.correct_count;
      if (!current) { await renderSummary(); return; }
      view.querySelector("#pzQuestion").innerHTML = questionHtml(current);
      // 阅读证据必须连同 passage 一起交给高亮渲染，且不解析 HTML 原文
      const fb = view.querySelector("#pzFeedback");
      fb.innerHTML = resultHtml({ ...data, passage: (data.evidence || {}).start_char != null ? prevPassage : "" });
      hydrate(fb);
      fb.querySelector("#pzNext")?.addEventListener("click", () => { busy = false; renderQuestion(); });
    } catch (err) {
      toast(err.message || "提交失败，请重试", "err");
      busy = false;
      view.querySelectorAll("button").forEach((b) => { b.disabled = false; });
    }
  }

  async function renderSummary() {
    try {
      const res = await get(`/practice/sessions/${encodeURIComponent(session.session_id)}/result`);
      const stats = res.stats || {};
      view.innerHTML = `<div class="page-enter pz-wrap">
        <div class="pz-card"><span class="eyebrow">${icon("check")} DONE</span><h1 style="margin:4px 0">本轮练习完成</h1>
          <div class="small muted">答对 ${stats.correct || 0} / ${stats.answered || 0} · 平均分 ${Math.round((stats.answered ? stats.score_sum / stats.answered : 0) * 100)}%</div>
          <div class="row" style="margin-top:12px;gap:8px"><a class="btn" href="#/practice">再来一轮</a><a class="btn outline" href="#/review">${icon("refresh")} 去今日复习</a></div>
        </div>
        <div class="pz-three">${(res.items || []).map((it) => `
          <div class="pz-result-item"><div class="row" style="justify-content:space-between"><span class="badge ${it.correct ? "ok" : "err"}">${it.correct ? "答对" : "待巩固"}</span><span class="tiny muted">${esc(it.kind)}</span></div>
            <div style="margin-top:6px">${esc(it.prompt_summary?.stem || it.prompt_summary?.question || it.prompt_summary?.pattern || "")}</div>
            <div class="small">参考答案：${esc(it.answer?.key || it.answer?.reference || "")}</div>
            ${it.explanation ? `<div class="small muted">${esc(it.explanation)}</div>` : ""}
          </div>`).join("")}</div>
      </div>`;
      hydrate(view);
    } catch (err) {
      view.innerHTML = `<div class="page-enter empty"><strong>加载结果失败</strong><div class="small">${esc(err.message || "")}</div></div>`;
    }
  }

  renderQuestion();
}
