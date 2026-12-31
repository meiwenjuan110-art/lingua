// Daily Digest pages (PROP-03 v2): #/digest/today, #/digest/:id, #/digest history.
// Styles are injected lazily on first visit so the first screen pays 0 CSS bytes.
import { get, post } from "./api.js";
import { icon, esc, toast, audioButtons, highlightTerm, fmtDate } from "./ui.js";

function ensureDigestCss() {
  if (document.getElementById("digestCss")) return;
  const css = `
.dg-wrap{max-width:920px;margin:0 auto;display:flex;flex-direction:column;gap:16px}
.dg-card{padding:18px 20px;border-radius:14px;background:var(--card);border:1px solid var(--line)}
.dg-head{display:flex;align-items:flex-start;justify-content:space-between;gap:12px;flex-wrap:wrap}
.dg-three{display:flex;flex-direction:column;gap:14px}
.dg-word{display:flex;flex-wrap:wrap;align-items:center;gap:8px;padding:10px 12px;border:1px solid var(--line);border-radius:10px}
.dg-word .dg-w-main{flex:1;min-width:180px}
.dg-word .dg-w-ctx{width:100%;font-size:12px;color:var(--muted);line-height:1.5}
.dg-actions{display:flex;flex-wrap:wrap;gap:8px;margin-top:10px}
.dg-actions button,.dg-actions a{min-height:44px}
.dg-history-item{display:flex;align-items:center;justify-content:space-between;gap:10px;padding:12px 14px;border:1px solid var(--line);border-radius:10px;text-decoration:none;color:inherit}
.dg-history-item:hover{border-color:var(--green)}
.dg-home-card{margin-bottom:14px}
@media (max-width:420px){.dg-card{padding:14px}.dg-head h1{font-size:20px}}
`;
  const style = document.createElement("style");
  style.id = "digestCss";
  style.textContent = css;
  document.head.appendChild(style);
}

function hydrate(root) {
  root.querySelectorAll("[data-ico]").forEach((el) => {
    if (!el.dataset.icoDone) { el.innerHTML = icon(el.dataset.ico); el.dataset.icoDone = "1"; }
  });
}

function segmentHtml(seg) {
  if (!seg) return "";
  const link = seg.kind === "video" && seg.video_id
    ? `<a class="btn sm" href="#/video/${esc(seg.video_id)}">${icon("play")} 去精听</a>`
    : seg.url
      ? `<a class="btn sm" href="${esc(seg.url)}" target="_blank" rel="noopener">${icon("bookOpen")} 开始阅读</a>`
      : `<a class="btn sm" href="#/read">${icon("bookOpen")} 去自适应阅读</a>`;
  return `<div class="dg-card">
    <div class="row wrap" style="gap:6px;margin-bottom:8px">
      <span class="badge ok">1 · 今日片段</span>
      <span class="badge">约 ${esc(seg.reading_minutes || 3)} 分钟</span>
      ${seg.difficulty ? `<span class="badge">${esc(seg.difficulty)}</span>` : ""}
      <span class="badge soft">${esc(seg.topic || "精选")}</span>
    </div>
    <h2 style="margin:0 0 6px;font-size:19px">${esc(seg.title || "今日精选片段")}</h2>
    ${seg.summary ? `<p style="margin:0;color:var(--muted);line-height:1.65">${esc(seg.summary)}</p>` : ""}
    <div class="small muted" style="margin-top:8px">${icon("fileText")} 来源：${esc(seg.source || "LINGUA 内容库")}</div>
    <div class="dg-actions">${link}</div>
  </div>`;
}

function wordsHtml(words) {
  const list = Array.isArray(words) ? words : [];
  return `<div class="dg-card">
    <div class="row wrap" style="gap:6px;margin-bottom:10px"><span class="badge ok">2 · 3 个词</span><span class="small muted">来自片段 / 单词本，点击喇叭听发音</span></div>
    ${list.length ? list.map((w) => `
      <div class="dg-word">
        <div class="dg-w-main">
          <strong style="font-size:16px">${esc(w.term)}</strong>
          <span class="tiny muted" style="margin-left:6px">${esc(w.ipa || "")}</span>
          <div class="small" style="margin-top:2px">${esc(w.meaning_zh || "")}</div>
        </div>
        ${audioButtons(w)}
        ${w.source_video_id ? `<a class="btn sm soft" href="#/video/${esc(w.source_video_id)}">${icon("film")} 回听</a>` : ""}
        ${w.context ? `<div class="dg-w-ctx">“${highlightTerm(w.context, w.term)}”${w.source_title ? ` · ${esc(w.source_title)}` : ""}</div>` : ""}
      </div>`).join("") : `<div class="small muted">今天的词库还没有可推荐的词条。</div>`}
  </div>`;
}

function reviewHtml(card) {
  if (!card) return "";
  return `<div class="dg-card">
    <div class="row wrap" style="gap:6px;margin-bottom:8px"><span class="badge ok">3 · 1 张复习卡</span><span class="badge soft">${esc(card.due_label || "今日复习")}</span></div>
    <strong style="font-size:17px">${esc(card.term || "")}</strong>
    <div class="dg-actions"><a class="btn" href="#/review">${icon("refresh")} 开始复习</a></div>
  </div>`;
}

function feedbackHtml(feedback) {
  return `<div class="dg-card" aria-live="polite">
    <div class="row wrap" style="justify-content:space-between;gap:10px">
      <span class="small muted">今天的精选合胃口吗？</span>
      <div class="row" style="gap:8px">
        <button type="button" class="btn sm soft" data-fb="like" aria-pressed="${feedback === "like"}">${icon("check")} 喜欢</button>
        <button type="button" class="btn sm soft" data-fb="dislike" aria-pressed="${feedback === "dislike"}">${icon("x")} 不喜欢</button>
      </div>
    </div>
  </div>`;
}

function detailHtml(d, { date, id, feedback }) {
  const digest = d.digest || {};
  return `<div class="page-enter dg-wrap">
    <div class="dg-card dg-head">
      <div>
        <span class="eyebrow">${icon("sparkles")} DAILY DIGEST</span>
        <h1 style="margin:4px 0">每日精选 · ${esc(date)}</h1>
        <p class="small muted" style="margin:0">1 个 3–5 分钟片段 + 3 个词 + 1 张复习卡 · 纯规则生成，零外发</p>
      </div>
      <div class="row wrap" style="gap:8px">
        <a class="btn outline sm" href="#/digest">${icon("clock")} 历史精选</a>
        <a class="btn outline sm" href="#/subscriptions">${icon("sliders")} 订阅设置</a>
      </div>
    </div>
    ${d.status === "ready" ? `<div class="dg-three">${segmentHtml(digest.segment)}${wordsHtml(digest.words)}${reviewHtml(digest.review_card)}</div>${feedbackHtml(feedback)}`
      : `<div class="dg-card empty"><strong>今日精选暂未生成</strong><div class="small">${esc(d.empty_reason || "还没有匹配的订阅或内容")}</div><a class="btn sm" href="#/subscriptions">去订阅中心设置</a></div>`}
  </div>`;
}

export async function renderDigest(view, ctx, param = "", query = {}) {
  ensureDigestCss();
  if (!param || param === "today") {
    document.title = "每日精选 · LINGUA 精听工坊";
    view.innerHTML = `<div class="page-enter dg-wrap"><div class="dg-card"><span class="spinner"></span> 正在加载今日精选…</div></div>`;
    try {
      const d = await get("/digests/today");
      view.innerHTML = detailHtml(d, { date: d.date, id: d.id, feedback: d.feedback });
      hydrate(view);
      bindFeedback(view, d.id);
    } catch (err) {
      view.innerHTML = `<div class="page-enter empty"><strong>加载失败</strong><div class="small">${esc(err.message || "")}</div></div>`;
    }
    return;
  }
  if (param === "history") param = "";
  if (param) {
    document.title = "每日精选详情 · LINGUA 精听工坊";
    view.innerHTML = `<div class="page-enter dg-wrap"><div class="dg-card"><span class="spinner"></span> 正在加载…</div></div>`;
    try {
      const d = await get(`/digests/${encodeURIComponent(param)}`);
      view.innerHTML = detailHtml(d, { date: d.date, id: d.id, feedback: d.feedback });
      hydrate(view);
      bindFeedback(view, d.id);
    } catch (err) {
      view.innerHTML = `<div class="page-enter empty"><strong>找不到这份精选</strong><div class="small">${esc(err.message || "")}</div><a class="btn sm" href="#/digest">返回历史</a></div>`;
    }
    return;
  }
  document.title = "历史精选 · LINGUA 精听工坊";
  view.innerHTML = `<div class="page-enter dg-wrap">
    <div class="dg-card dg-head"><div><span class="eyebrow">${icon("clock")} DIGEST ARCHIVE</span><h1 style="margin:4px 0">历史精选</h1></div>
      <div class="row" style="gap:8px"><a class="btn sm" href="#/digest/today">${icon("sparkles")} 看今日</a><a class="btn outline sm" href="#/subscriptions">订阅设置</a></div></div>
    <div id="dgHistory"></div>
  </div>`;
  hydrate(view);
  try {
    const h = await get("/digests?page=1&page_size=20");
    const box = view.querySelector("#dgHistory");
    box.innerHTML = (h.items || []).length
      ? `<div class="dg-three">${h.items.map((it) => `<a class="dg-history-item" href="#/digest/${esc(it.id)}">
          <div><strong>${esc(it.date)} · ${esc(it.title)}</strong><div class="small muted">${it.read_at ? "已读" : "未读"}${it.feedback ? ` · ${it.feedback === "like" ? "喜欢" : "不喜欢"}` : ""}</div></div>
          ${icon("arrowRight")}
        </a>`).join("")}</div>`
      : `<div class="dg-card empty"><strong>还没有历史精选</strong><div class="small">设置订阅后，每天会生成一份站内精选。</div><a class="btn sm" href="#/subscriptions">去订阅中心</a></div>`;
    hydrate(box);
  } catch (err) {
    view.querySelector("#dgHistory").innerHTML = `<div class="dg-card empty"><strong>加载失败</strong><div class="small">${esc(err.message || "")}</div></div>`;
  }
}

function bindFeedback(view, digestId) {
  view.querySelectorAll("[data-fb]").forEach((btn) => btn.addEventListener("click", async () => {
    const next = btn.dataset.fb === "like" ? "like" : "dislike";
    try {
      await post(`/digests/${encodeURIComponent(digestId)}/feedback`, { feedback: next });
      view.querySelectorAll("[data-fb]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.fb === next)));
      toast("已记录你的偏好");
    } catch (err) { toast(err.message || "反馈失败", "err"); }
  }));
}

export function digestHomeCardHtml(d) {
  if (!d || !d.enabled || d.status !== "ready" || !d.digest?.segment) return "";
  const seg = d.digest.segment;
  const wordCount = (d.digest.words || []).length;
  return `<a class="card panel dg-home-card" href="#/digest/today" style="display:block;text-decoration:none;color:inherit">
    <div class="panel-title"><h3>${icon("sparkles")} 今日精选</h3><span class="small muted">${esc(d.date)} · 1 片段 + ${wordCount} 词${d.digest.review_card ? " + 1 复习卡" : ""}</span></div>
    <div style="font-weight:650;margin:4px 0">${esc(seg.title)}</div>
    <div class="small muted">约 ${esc(seg.reading_minutes || 3)} 分钟 · ${esc(seg.source || "LINGUA 内容库")}</div>
  </a>`;
}
