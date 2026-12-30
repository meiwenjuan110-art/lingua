// 系列课程：把同一系列的多集课程聚合展示（如 Crash Course / BBC 6 Minute English）。
import { get, withMediaToken } from "./api.js";
import { icon, esc, fmtDuration } from "./ui.js";

// 课程难度分级索引：scripts/build_difficulty_index.py 生成 web/assets/data/difficulty.json
async function loadDifficultyIndex() {
  try {
    const r = await fetch(`/assets/data/difficulty.json?t=${Date.now()}`, { cache: "no-store" });
    if (!r.ok) return {};
    const d = await r.json();
    return d.items || {};
  } catch (e) { return {}; }
}
function diffBadgeHtml(diff) {
  if (!diff) return "";
  return `<span class="badge diff-${esc(diff.level)}" title="难度分 ${diff.score}/100（语速 ${diff.wpm} 词/分 · 平均句长 ${diff.sentence_len} 词 · 长词占比 ${Math.round((diff.long_ratio || 0) * 100)}%）">难度 ${diff.score} · ${esc(diff.label)}</span>`;
}

function hydrateIcons(root) {
  root.querySelectorAll("[data-ico]").forEach((el) => {
    if (!el.dataset.icoDone) { el.innerHTML = icon(el.dataset.ico); el.dataset.icoDone = "1"; }
  });
}

function groupSeries(videos) {
  const map = new Map();
  for (const v of videos) {
    if (!v.series_id) continue;
    let s = map.get(v.series_id);
    if (!s) {
      s = { id: v.series_id, title: v.series_title || v.series_id, episodes: [], cover: null, first: null, ready_count: 0, total_duration: 0 };
      map.set(v.series_id, s);
    }
    s.episodes.push(v);
  }
  const out = [...map.values()];
  for (const s of out) {
    s.episodes.sort((a, b) => (a.series_order ?? 9999) - (b.series_order ?? 9999) || String(a.created_at || "").localeCompare(String(b.created_at || "")));
    const ready = s.episodes.filter((e) => e.status === "ready");
    s.ready_count = ready.length;
    s.first = ready[0] || s.episodes[0];
    s.cover = s.first?.thumbnail_url || null;
    s.total_duration = s.episodes.reduce((n, e) => n + (e.duration_ms || 0), 0);
  }
  out.sort((a, b) => String(a.title).localeCompare(String(b.title)));
  return out;
}

function seriesCardHtml(s) {
  const cover = s.cover
    ? `<img src="${esc(withMediaToken(s.cover))}" alt="${esc(s.title)}" loading="lazy" />`
    : `<div style="width:100%;height:100%;display:grid;place-items:center;color:var(--green)">${icon("layers")}</div>`;
  const dots = s.episodes.slice(0, 12).map((e) => `<span class="${e.status === "ready" ? "done" : ""}"></span>`).join("");
  return `<div class="series-card" data-series="${esc(s.id)}" role="link" tabindex="0">
    <div class="series-cover">
      ${cover}
      <div class="series-cover-top">
        <span class="badge dark">${icon("layers")} 系列课程</span>
        <span class="badge dark">${s.episodes.length} 集</span>
      </div>
    </div>
    <div class="series-body">
      <h3>${esc(s.title)}</h3>
      <p>${s.episodes.length} 集 · 合计 ${fmtDuration(s.total_duration)}${s.first?.title ? ` · 第一集：${esc(s.first.title)}` : ""}</p>
      <div class="series-progress">${dots}</div>
      <div class="course-foot">
        <span class="small muted">${s.ready_count}/${s.episodes.length} 集已就绪</span>
        <span class="go">进入系列 ${icon("arrowRight")}</span>
      </div>
    </div>
  </div>`;
}

function episodeCardHtml(e, index, diff) {
  const cover = e.thumbnail_url
    ? `<img src="${esc(withMediaToken(e.thumbnail_url))}" alt="${esc(e.title)}" loading="lazy" />`
    : `<div style="width:100%;height:100%;display:grid;place-items:center;color:var(--green)">${icon("film")}</div>`;
  const done = e.last_session?.status === "completed" ? `<span class="badge lime">已精听</span>` : "";
  const order = e.series_order ?? index + 1;
  return `<div class="course-card series-ep-card" data-id="${esc(e.id)}" role="link" tabindex="0">
    <div class="course-cover">
      ${cover}
      <div class="course-cover-top">
        <span class="badge dark">第 ${order} 集</span>
        <span>${done}</span>
      </div>
      <span class="badge dark course-duration">${icon("clock")} ${fmtDuration(e.duration_ms)}</span>
    </div>
    <div class="course-body">
      <h3>${esc(e.title)}</h3>
      <p>${esc(e.badges?.subtitle || "精听课程")} · ${e.sentences_count} 句 · ${(e.words_count || 0) + (e.phrases_count || 0)} 个重点词/短语</p>
      <div class="course-foot">
        <div class="levels">
          ${diffBadgeHtml(diff)}
          ${e.cet4_count ? `<span class="badge cet4">四级 ${e.cet4_count}</span>` : ""}
          ${e.cet6_count ? `<span class="badge cet6">六级 ${e.cet6_count}</span>` : ""}
          <span class="badge phrase">短语 ${e.phrases_count}</span>
        </div>
        <span class="go">${e.status === "ready" ? "进入课程" : "查看进度"} ${icon("arrowRight")}</span>
      </div>
    </div>
  </div>`;
}

export async function renderSeries(view, ctx, seriesId) {
  document.title = "系列课程 · LINGUA 精听工坊";
  const resp = await get("/videos");
  const all = resp.items || [];
  const diffMap = await loadDifficultyIndex();
  const groups = groupSeries(all);

  if (!seriesId) {
    ctx.setCrumb(`<span>学习空间</span><span>/</span><strong>系列课程</strong>`);
    view.innerHTML = `<div class="page-enter">
      <div class="section-head">
        <div><h2>系列课程 <span class="badge">${groups.length} 个系列</span></h2><p>成套的主题课程：每集约 6~13 分钟，按集数顺序学习，一集一集完成精听。</p></div>
        <a class="link" href="#/home">${icon("arrowLeft")} 返回视频库</a>
      </div>
      ${groups.length
        ? `<div class="series-grid">${groups.map(seriesCardHtml).join("")}</div>`
        : `<div class="empty" style="margin-top:30px"><span style="display:contents;color:var(--muted-2)">${icon("layers")}</span><strong>还没有系列课程</strong><div class="small">把多集课程归入同一系列后，会在这里集中展示。</div><a class="btn sm soft" href="#/home">返回视频库</a></div>`}
    </div>`;
    hydrateIcons(view);
    view.querySelectorAll(".series-card").forEach((card) => {
      const go = () => ctx.navigate(`#/series/${encodeURIComponent(card.dataset.series)}`);
      card.addEventListener("click", go);
      card.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); go(); } });
    });
    return;
  }

  const s = groups.find((x) => x.id === seriesId);
  if (!s) {
    view.innerHTML = `<div class="page-enter"><div class="empty" style="margin-top:30px"><span style="display:contents;color:var(--muted-2)">${icon("alert")}</span><strong>没有找到这个系列</strong><div class="small">它可能已被删除，或暂未收录任何课程。</div><a class="btn sm soft" href="#/series">返回系列课程</a></div></div>`;
    hydrateIcons(view);
    return;
  }
  ctx.setCrumb(`<span>系列课程</span><span>/</span><strong>${esc(s.title)}</strong>`);
  document.title = `${s.title} · 系列课程 · LINGUA`;
  view.innerHTML = `<div class="page-enter">
    <div class="detail-top">
      <div class="detail-title">
        <a class="link" href="#/series" style="margin-bottom:4px;display:inline-flex">${icon("arrowLeft")} 全部系列</a>
        <h1>${esc(s.title)}</h1>
        <div class="detail-meta">
          <span class="badge lime">${icon("layers")} 系列课程</span>
          <span class="badge">共 ${s.episodes.length} 集</span>
          <span>${icon("clock")} 合计 ${fmtDuration(s.total_duration)}</span>
          <span>按集数顺序学习</span>
        </div>
      </div>
      <div class="detail-actions">
        ${s.first ? `<a class="btn lg" href="#/video/${esc(s.first.id)}">${icon("play")} 从第 1 集开始</a>` : ""}
      </div>
    </div>
    ${s.episodes.length
      ? `<div class="course-grid series-episodes">${s.episodes.map((e, i) => episodeCardHtml(e, i, diffMap[e.id])).join("")}</div>`
      : `<div class="empty" style="margin-top:24px"><strong>这个系列还没有课程</strong></div>`}
  </div>`;
  hydrateIcons(view);
  view.querySelectorAll(".series-ep-card").forEach((card) => {
    const go = () => ctx.navigate(`#/video/${card.dataset.id}`);
    card.addEventListener("click", go);
    card.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); go(); } });
  });
}
