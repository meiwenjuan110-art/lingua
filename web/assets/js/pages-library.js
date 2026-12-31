// Home, Upload, Batch and Sources pages.
import { get, post, put, del, api, withMediaToken } from "./api.js";
import { icon, esc, fmtDuration, fmtMinutes, fmtDate, fmtTime, formatBytes, toast, confirmDialog } from "./ui.js";

const STAGE_LABEL = { listening: "听词认词", recognition: "逐句精听", video: "逐句精听", summary: "英文复述", done: "已完成" };
const MODE_ICON = { bilingual: "fileText", en: "fileText", none: "headphones", link: "link" };

// 课程难度分级：离线脚本 scripts/build_difficulty_index.py 生成 web/assets/data/difficulty.json
// （按语速 wpm、平均句长、长词占比算出 0-100 分，再分为 入门/基础/进阶/高阶 四档）。
const DIFF_FALLBACK_LEVELS = [
  { key: "l1", label: "入门", hint: "语速较慢、句子短，适合入门" },
  { key: "l2", label: "基础", hint: "常速偏慢，面向四级左右水平" },
  { key: "l3", label: "进阶", hint: "常速讲解，六级/考研水平较合适" },
  { key: "l4", label: "高阶", hint: "语速快、长句多，适合冲刺高阶听力" },
];
async function loadDifficultyIndex() {
  try {
    const r = await fetch(`/assets/data/difficulty.json?t=${Date.now()}`, { cache: "no-store" });
    if (!r.ok) return { levels: DIFF_FALLBACK_LEVELS, items: {} };
    const d = await r.json();
    return { levels: d.levels || DIFF_FALLBACK_LEVELS, items: d.items || {} };
  } catch (e) {
    return { levels: DIFF_FALLBACK_LEVELS, items: {} };
  }
}
function diffBadgeHtml(diff) {
  if (!diff) return "";
  return `<span class="badge diff-${esc(diff.level)}" title="难度分 ${diff.score}/100（语速 ${diff.wpm} 词/分 · 平均句长 ${diff.sentence_len} 词 · 长词占比 ${Math.round((diff.long_ratio || 0) * 100)}%）">难度 ${diff.score} · ${esc(diff.label)}</span>`;
}
// 系列的中文别名词（让搜「心理学」「地理」也能命中英文名系列的全部剧集）
const SERIES_SEARCH_ALIAS = {
  "crash-course-geography": "地理 地理学 地球",
  "crash-course-psychology": "心理学",
  "crash-course-cs": "计算机 计算机科学",
  "crash-course-study-skills": "学习方法 学习技巧",
  "bbc-6-minute-english": "BBC 英语 6分钟 六分钟",
  "discovering-psychology": "探索心理学 心理学 津巴多",
};

/* ============================================================ HOME ============================================================ */
export async function renderHome(view, ctx) {
  document.title = "LINGUA 精听工坊 · 看视频，练听力";
  const [videosResp, stats, home] = await Promise.all([
    get("/videos"),
    ctx.refreshStats() || ctx.getStats() || get("/stats"),
    (typeof ctx.refreshHomeSummary === "function" ? ctx.refreshHomeSummary() : get("/home/summary").catch(() => null)),
  ]);
  // fire-and-forget home view event (analytics); never blocks rendering
  post("/events", { events: [{ name: "home_view", screen: "home" }] }).catch(() => {});
  let videos = videosResp.items || [];
  const s = stats || (await get("/stats"));
  const diffIndex = await loadDifficultyIndex();
  const diffMap = diffIndex.items || {};
  const diffLevels = diffIndex.levels || DIFF_FALLBACK_LEVELS;
  const diffOf = (v) => diffMap[v.id] || null;
  // 首页「单词本速览」只需要前 3 条：优先用 /home/summary 自带的预览，缺省时用 /stats 的计数（不再拉整本 wordbook 62KB）。
  const wordbookPreview = Array.isArray(home?.wordbook_preview) ? home.wordbook_preview : [];

  const cont = home?.continue_learning || null;
  const contSession = cont?.session || s.continue_session;
  const contVideo = cont?.video || s.continue_video;
  const featured = contSession
    ? { href: `#/journey/${contSession.id}`, label: `继续精听 · ${STAGE_LABEL[contSession.stage] || "进行中"}`, video: contVideo, session: contSession }
    : s.continue_video
      ? { href: `#/video/${s.continue_video.id}?start=1`, label: "开始这一节精听", video: s.continue_video, session: null }
      : { href: "#/upload", label: "上传第一节视频", video: null, session: null };

  const heroVideo = featured.video;
  const nextIncomplete = videos.find((v) => v.status === "ready" && v.id !== heroVideo?.id);
  // PM-P0-5：首屏只保留 1 个主 CTA + 1 个次 CTA；Hero 主 CTA 指向与下方「推荐 / 继续」卡不同的另一节课
  const heroCta = nextIncomplete
    ? { href: `#/video/${nextIncomplete.id}?start=1`, label: "开始这一节精听" }
    : featured;
  // PM-P0-3：今日复习入口是否出现用 has_tasks（到期 ∪ 建议新词）判断，兼容旧字段 has_due；
  // today_total（今日任务总量）= 到期 + 建议新词，缺省时由前端按同一口径兜底计算。
  const tr = home?.today_review || null;
  const trDue = Number(tr?.due_total || 0);
  const trNew = Number(tr?.recommended_new_count || 0);
  const trTotal = tr ? Number(tr.today_total != null ? tr.today_total : trDue + trNew) : 0;
  const trHasTasks = tr ? (tr.has_tasks != null ? !!tr.has_tasks : !!(tr.has_due || trTotal > 0)) : false;
  // F-06：把同一口径（today_total / has_tasks）回写给侧栏与移动底栏角标，三处数字保持一致
  if (typeof ctx.setReviewBadge === "function") ctx.setReviewBadge(trHasTasks ? trTotal : 0, trHasTasks);
  const reviewCta = trHasTasks
    ? { href: "#/review", label: trTotal > 0 ? `今日复习 ${trTotal}` : "今日复习" }
    : { href: "#/review", label: "今日复习" };

  // 系列课程聚合（videos.series_id 相同的课程归为一个系列）
  const seriesMap = new Map();
  for (const v of videos) {
    if (!v.series_id) continue;
    let sr = seriesMap.get(v.series_id);
    if (!sr) { sr = { id: v.series_id, title: v.series_title || v.series_id, episodes: [] }; seriesMap.set(v.series_id, sr); }
    sr.episodes.push(v);
  }
  const seriesList = [...seriesMap.values()].map((sr) => {
    sr.episodes.sort((a, b) => (a.series_order ?? 9999) - (b.series_order ?? 9999));
    const ready = sr.episodes.filter((e) => e.status === "ready");
    const first = ready[0] || sr.episodes[0];
    sr.ready_count = ready.length;
    sr.cover = first?.thumbnail_url || null;
    sr.total_duration = sr.episodes.reduce((n, e) => n + (e.duration_ms || 0), 0);
    return sr;
  }).sort((a, b) => String(a.title).localeCompare(String(b.title)));

  view.innerHTML = `
    <div class="page-enter">
      <section class="hero-home">
        <div class="hero-copy">
          <span class="eyebrow light">${icon("sparkles")} LISTEN · SHADOW · SPEAK</span>
          <h1>把字幕关掉，<br/>让耳朵先醒过来。<em>Listen closer.</em></h1>
          <p>上传一段视频，自动生成双语逐句切片、四六级 / 专四专八重点词汇与发音。先听懂，再记牢，最后用英文讲出来——一节精听课，五步闭环。</p>
          <div class="hero-actions">
            <a class="btn lime lg" href="${heroCta.href}">${icon("play")} ${esc(heroCta.label)}</a>
            <a class="btn white lg" href="${reviewCta.href}">${icon("refresh")} ${esc(reviewCta.label)}</a>
          </div>
          <div class="hero-meta">
            <span>${icon("check")} B 站 / YouTube 链接导入</span>
            <span>${icon("check")} 无字幕 Whisper 听写</span>
            <span>${icon("check")} 初中 / 高中 / 四级 / 六级 / 专四 / 专八 / 进阶词汇分级</span>
          </div>
        </div>
        <div class="hero-art" aria-hidden="true">
          <div class="sound-wave">
            ${Array.from({ length: 30 }, (_, i) => `<span style="height:${18 + ((i * 37) % 54)}px;animation-delay:${(i * 0.07).toFixed(2)}s"></span>`).join("")}
          </div>
          <div class="hero-float">
            <div class="hf-icon">${icon("eyeOff")}</div>
            <div><strong>盲听模式已开启</strong><small>字幕关闭 · 先听 1.0×，再降到 0.75×</small></div>
            <span class="hf-pill">Step 03</span>
          </div>
          <div class="hero-float">
            <div class="hf-icon">${icon("mic")}</div>
            <div><strong>用英文复述一遍</strong><small>语音输入 · 自动转写 · 关键概念反馈</small></div>
            <span class="hf-pill">Step 04</span>
          </div>
        </div>
      </section>

      <section class="stat-grid">
        <div class="stat-card"><span class="stat-icon">${icon("film")}</span><div><strong>${s.videos}</strong><span>精听课程</span></div></div>
        <div class="stat-card"><span class="stat-icon coral">${icon("list")}</span><div><strong>${s.sentences}</strong><span>逐句切片</span></div></div>
        <div class="stat-card"><span class="stat-icon gold">${icon("sparkles")}</span><div><strong>${s.words}</strong><span>重点词汇</span></div></div>
        <div class="stat-card"><span class="stat-icon blue">${icon("book")}</span><div><strong>${s.wordbook?.mastered || 0}<small style="font-size:13px;color:var(--muted);font-weight:600"> / ${s.wordbook?.total || 0}</small></strong><span>单词本已掌握</span></div></div>
      </section>

      <a class="card panel quick-read-entry" href="#/read" aria-label="进入自适应阅读">
        <span class="qr-icon">${icon("book")}</span>
        <span class="grow"><strong>自适应阅读</strong><small>按你的词汇水平挑文章，行内注音与重点词汇随读随查</small></span>
        <span class="go">开始阅读 ${icon("arrowRight")}</span>
      </a>

      ${heroVideo ? `
      <div class="continue-card">
        <div class="continue-thumb">${heroVideo.thumbnail_url ? `<img src="${esc(withMediaToken(heroVideo.thumbnail_url))}" alt="" />` : ""}</div>
        <div class="continue-info">
          <div class="row" style="gap:7px;margin-bottom:4px">
            <span class="badge ${featured.session ? "lime" : "status-done"}">${featured.session ? "进行中 · " + esc(STAGE_LABEL[featured.session.stage] || "") : "推荐开始"}</span>
            <span class="badge cet4">四级 ${heroVideo.cet4_count}</span><span class="badge cet6">六级 ${heroVideo.cet6_count}</span>
          </div>
          <strong>${esc(heroVideo.title)}</strong>
          <small>${esc(heroVideo.subtitle || heroVideo.source_name || "精听课程")} · ${heroVideo.sentences_count} 句 · ${heroVideo.words_count + heroVideo.phrases_count} 个重点词/短语</small>
        </div>
        <div class="continue-side">
          <a class="btn" href="${featured.href}">${icon("play")} ${featured.session ? "继续学习" : "进入课程"}</a>
          ${nextIncomplete ? `<a class="link" href="#/video/${nextIncomplete.id}">换一节课 ${icon("arrowRight")}</a>` : `<a class="link" href="#/sources">单词语音从哪来？ ${icon("arrowRight")}</a>`}
        </div>
      </div>` : ""}

      <div class="catalog-bar" id="catalogBar">
        <div class="catalog-search">
          <span class="catalog-search-ico">${icon("search")}</span>
          <input id="courseSearch" type="search" placeholder="搜索全部课程：课程名 / 系列 / 关键词（如：地理、心理学、气候）" autocomplete="off" aria-label="搜索课程" />
        </div>
        <div class="catalog-filters">
          <div class="chip-row" id="levelChips" role="group" aria-label="按难度筛选">
            <button type="button" class="chip active" data-level="all">全部难度</button>
            ${diffLevels.map((lv) => `<button type="button" class="chip" data-level="${esc(lv.key)}" title="${esc(lv.hint || "")}">${esc(lv.label)}</button>`).join("")}
          </div>
          <select id="durFilter" class="catalog-select" aria-label="按时长筛选">
            <option value="all">任意时长</option>
            <option value="short">10 分钟以内</option>
            <option value="mid">10–20 分钟</option>
            <option value="long">20 分钟以上</option>
          </select>
          <span class="catalog-meta small muted" id="catalogMeta"></span>
        </div>
      </div>

      <div id="seriesWrap">
      ${seriesList.length ? `
      <div class="section-head">
        <div><h2>系列课程 <span class="badge">${seriesList.length} 个系列</span></h2><p>按主题成套的课程系列，按集数顺序一集一集精听。</p></div>
        <a class="link" href="#/series">查看全部系列 ${icon("arrowRight")}</a>
      </div>
      <div class="series-grid">
        ${seriesList.map((sr) => `
          <a class="series-card" href="#/series/${encodeURIComponent(sr.id)}" style="text-decoration:none;color:inherit">
            <div class="series-cover">
              ${sr.cover ? `<img src="${esc(withMediaToken(sr.cover))}" alt="${esc(sr.title)}" loading="lazy" />` : `<div style="width:100%;height:100%;display:grid;place-items:center;color:var(--green)">${icon("layers")}</div>`}
              <div class="series-cover-top"><span class="badge dark">${icon("layers")} 系列课程</span><span class="badge dark">${sr.episodes.length} 集</span></div>
            </div>
            <div class="series-body">
              <h3>${esc(sr.title)}</h3>
              <p>${sr.episodes.length} 集 · 合计 ${fmtDuration(sr.total_duration)} · ${sr.ready_count} 集已就绪</p>
              <div class="series-progress">${sr.episodes.slice(0, 12).map((e) => `<span class="${e.status === "ready" ? "done" : ""}"></span>`).join("")}</div>
              <div class="course-foot"><span class="small muted">第 ${sr.episodes[0]?.series_order || 1} 集起</span><span class="go">进入系列 ${icon("arrowRight")}</span></div>
            </div>
          </a>`).join("")}
      </div>` : ""}
      </div>

      <div class="section-head" id="courseLibHead">
        <div><h2>精听课程库 <span class="badge" id="courseCount">${videos.filter((v) => !v.series_id).length} 节</span></h2><p>每节课都已切成逐句视频，并按 7 个互不重叠的等级标注重点词汇与发音；上方可搜索全部课程（含系列）并按难度 / 时长筛选。</p></div>
      </div>
      <div id="courseGrid"></div>

      <div class="home-lower">
        <div id="digestHomeSlot"></div>
        <div class="card panel review-quick-card">
          <div class="panel-title"><h3>${icon("refresh")} 今日复习</h3><a class="link" href="#/review">进入复习 ${icon("arrowRight")}</a></div>
          ${tr ? `
            <div class="review-quick-grid">
              <div class="rq-num rq-total"><strong>${trTotal}</strong><span>今日任务（到期 ${trDue} + 建议新词 ${trNew}）</span></div>
              <div class="rq-num"><strong>${home.today_review.due_total}</strong><span>到期复习</span></div>
              <div class="rq-num"><strong>${home.today_review.overdue_count}</strong><span>过期</span></div>
              <div class="rq-num"><strong>${home.today_review.recommended_new_count}</strong><span>建议新词</span></div>
              <div class="rq-num"><strong>${home.today_review.estimated_minutes}</strong><span>预计分钟</span></div>
            </div>
            <div class="small muted" style="margin-top:10px">${esc(home.review_cta?.label || "今日复习")} · ${trHasTasks ? (trDue > 0 ? "到期词和过期词优先，学有余力再学新词。" : "今天没有到期词，先学建议新词。") : "暂无待复习，学完新词后会自动安排。"}</div>
            <div class="row" style="margin-top:12px"><a class="btn sm" href="#/review">${icon("play")} ${trHasTasks ? "开始复习" : "去学新词"}</a></div>` : `<div class="small muted">暂无复习计划</div>`}
        </div>
        <div class="card panel">
          <div class="panel-title"><h3>${icon("zap")} 本周学习节奏</h3><span class="small muted">已完成 ${s.journeys?.completed || 0} 次精听 · 累计 ${s.journeys?.minutes || 0} 分钟</span></div>
          <div class="activity-bars">
            ${(s.activity || []).map((d) => {
              const max = Math.max(1, ...s.activity.map((x) => x.count));
              const h = d.count ? Math.max(12, Math.round(d.count / max * 100)) : 6;
              return `<div class="activity-day ${d.is_today ? "today" : ""}"><div class="bar-track"><div class="bar-fill" style="height:${h}%"></div></div><span>${d.is_today ? "今天" : "周" + d.label}</span></div>`;
            }).join("")}
          </div>
          <div class="small muted" style="margin-top:12px">${s.journeys?.active ? `你有 ${s.journeys.active} 节进行中的精听课，完成后会点亮今天的学习记录。` : "完成一次完整精听旅程（听词认词 → 逐句精听 → 英文复述）就会计入这里。"}</div>
        </div>
        <div class="card panel">
          <div class="panel-title"><h3>${icon("book")} 单词本速览</h3><a class="link" href="#/wordbook">打开单词本 ${icon("arrowRight")}</a></div>
          ${(wordbookPreview.length) ? `
            <div class="insight-list">
              ${wordbookPreview.slice(0, 3).map((e) => `
                <div class="insight-row">
                  <span style="color:var(--green)">${icon("bookmark")}</span>
                  <div class="grow"><strong>${esc(e.term)} <span class="tiny muted" style="font-weight:500">${esc(e.ipa || "")}</span></strong><small>${esc(e.meaning_zh || "")}</small></div>
                  <span class="badge status-${e.status}">${{ new: "新加入", learning: "学习中", mastered: "已掌握" }[e.status] || e.status}</span>
                </div>`).join("")}
            </div>
            <div class="row wrap" style="margin-top:12px;gap:6px">
              <span class="badge status-new">新加入 ${s.wordbook?.new || 0}</span>
              <span class="badge status-learning">学习中 ${s.wordbook?.learning || 0}</span>
              <span class="badge status-mastered">已掌握 ${s.wordbook?.mastered || 0}</span>
              <span class="badge">录音 ${s.wordbook?.recordings || 0} 条</span>
            </div>` : `
            <div class="empty" style="padding:24px 14px"><span style="display:contents;color:var(--muted-2)">${icon("book")}</span><strong>单词本还是空的</strong><div class="small">在课程页挑选重点词汇加入，并录下你的发音。</div><a class="btn sm soft" href="#/home">去挑一节精听课</a></div>`}
        </div>
      </div>
    </div>`;

  hydrateIcons(view);
  // 今日精选轻卡：懒加载，不阻塞首屏；关闭或无内容时不渲染。
  get("/digests/today").then((d) => {
    const slot = view.querySelector("#digestHomeSlot");
    if (!slot) return;
    import("./pages-digests.js").then((m) => { slot.innerHTML = m.digestHomeCardHtml(d) || ""; }).catch(() => {});
  }).catch(() => {});
  ctx.onCleanup(() => { const s = view.querySelector("#digestHomeSlot"); if (s) s.innerHTML = ""; });

  const grid = view.querySelector("#courseGrid");
  const catalog = { q: "", level: "all", dur: "all" };
  const isFiltering = () => !!(catalog.q.trim() || catalog.level !== "all" || catalog.dur !== "all");
  const readyCount = () => videos.filter((v) => v.status === "ready").length;
  function renderGrid() {
    const filterOn = isFiltering();
    const seriesWrap = view.querySelector("#seriesWrap");
    if (seriesWrap) seriesWrap.style.display = filterOn ? "none" : "";
    let pool;
    if (filterOn) {
      const q = catalog.q.trim().toLowerCase();
      pool = videos.filter((v) => {
        if (v.status !== "ready") return false;
        const d = diffOf(v);
        if (catalog.level !== "all" && (!d || d.level !== catalog.level)) return false;
        if (catalog.dur !== "all") {
          const mins = (v.duration_ms || 0) / 60000;
          if (catalog.dur === "short" && mins > 10) return false;
          if (catalog.dur === "mid" && (mins <= 10 || mins > 20)) return false;
          if (catalog.dur === "long" && mins <= 20) return false;
        }
        if (q) {
          const hay = [v.title, v.subtitle, v.source_name, v.description, v.series_title, v.series_id, SERIES_SEARCH_ALIAS[v.series_id], d?.label].filter(Boolean).join(" ").toLowerCase();
          if (!hay.includes(q)) return false;
        }
        return true;
      });
    } else {
      pool = videos.filter((v) => !v.series_id);
    }
    const count = pool.length;
    const cards = pool.map((v, index) => {
      const cover = v.thumbnail_url
        ? `<img src="${esc(withMediaToken(v.thumbnail_url))}" alt="${esc(v.title)}" loading="lazy" />`
        : `<div style="width:100%;height:100%;display:grid;place-items:center;color:var(--green)">${icon("film")}</div>`;
      const stateOverlay = v.status === "processing" || v.status === "queued"
        ? `<div class="course-state"><span class="spinner light"></span><strong>${esc(v.stage || "处理中")}</strong><div class="bar"><span style="width:${v.progress || 3}%"></span></div><small>${v.progress || 0}% · 点击查看进度</small></div>`
        : v.status === "failed"
          ? `<div class="course-state failed"><span style="display:contents">${icon("alert")}</span><strong>生成失败</strong><small>${esc((v.error || "处理失败").slice(0, 44))}</small><small>点击查看原因并重试</small></div>`
          : "";
      const completeBadge = v.last_session?.status === "completed" ? `<span class="badge lime">已精听</span>` : "";
      const diff = diffOf(v);
      const topBadge = filterOn && v.series_id
        ? `<span class="badge dark">${icon("layers")} ${esc(v.series_title || v.series_id)}${v.series_order != null ? ` · 第 ${v.series_order} 集` : ""}</span>`
        : `<span class="badge dark">${icon(MODE_ICON[v.input_mode] || "film")} ${esc(v.mode_label || "精听课程")}</span>`;
      return `
      <div class="course-card" data-id="${esc(v.id)}" role="link" tabindex="0">
        <div class="course-cover">
          ${cover}
          <div class="course-cover-top">
            ${topBadge}
            <span>${completeBadge}</span>
          </div>
          ${filterOn ? "" : `<span class="course-index">Lesson ${String(count - index).padStart(2, "0")}</span>`}
          <span class="badge dark course-duration">${icon("clock")} ${fmtDuration(v.duration_ms)}</span>
          ${stateOverlay}
        </div>
        <div class="course-body">
          <h3>${esc(v.title)}</h3>
          <p>${esc(v.description || v.subtitle || "逐句切片 · 四六级 / 专四专八重点词汇 · 单词语音 · 五步精听旅程")}</p>
          <div class="course-foot">
            <div class="levels">
              ${diffBadgeHtml(diff)}
              ${v.cet4_count ? `<span class="badge cet4">四级 ${v.cet4_count}</span>` : ""}
              ${v.cet6_count ? `<span class="badge cet6">六级 ${v.cet6_count}</span>` : ""}
              <span class="badge phrase">短语 ${v.phrases_count}</span>
            </div>
            <span class="go">${v.status === "ready" ? "查看课程" : "查看详情"} ${icon("arrowRight")}</span>
          </div>
        </div>
      </div>`;
    }).join("");
    if (filterOn) {
      grid.innerHTML = count
        ? `<div class="catalog-result-head small muted">匹配到 <strong>${count}</strong> 节课程 <button type="button" class="link-btn" id="clearCatalogBtn">清除筛选</button></div><div class="course-grid">${cards}</div>`
        : `<div class="empty" style="margin-top:18px"><span style="display:contents;color:var(--muted-2)">${icon("search")}</span><strong>没有匹配的课程</strong><div class="small">换个关键词，或者放宽难度 / 时长筛选试试。</div><button type="button" class="btn sm soft" id="clearCatalogBtn">清除筛选</button></div>`;
    } else {
      grid.innerHTML = `<div class="course-grid">${cards}</div>`;
    }
    grid.querySelectorAll(".course-card").forEach((card) => {
      const go = () => ctx.navigate(`#/video/${card.dataset.id}`);
      card.addEventListener("click", go);
      card.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); go(); } });
    });
    const clearBtn = view.querySelector("#clearCatalogBtn");
    if (clearBtn) clearBtn.addEventListener("click", () => {
      catalog.q = ""; catalog.level = "all"; catalog.dur = "all";
      const si = view.querySelector("#courseSearch"); if (si) si.value = "";
      view.querySelectorAll("#levelChips .chip").forEach((c) => c.classList.toggle("active", c.dataset.level === "all"));
      const ds = view.querySelector("#durFilter"); if (ds) ds.value = "all";
      renderGrid();
    });
    const cc = view.querySelector("#courseCount");
    if (cc) cc.textContent = filterOn ? `${count} 条结果` : `${count} 节`;
    const meta = view.querySelector("#catalogMeta");
    if (meta) meta.textContent = filterOn
      ? `在 ${readyCount()} 节已就绪课程中匹配到 ${count} 节`
      : `共 ${readyCount()} 节已就绪课程（含系列），支持按难度与时长筛选`;
    hydrateIcons(grid);
  }
  const searchInput = view.querySelector("#courseSearch");
  let searchTimer = null;
  if (searchInput) searchInput.addEventListener("input", () => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => { catalog.q = searchInput.value || ""; renderGrid(); }, 120);
  });
  searchInput?.addEventListener("search", () => { catalog.q = searchInput.value || ""; renderGrid(); });
  view.querySelectorAll("#levelChips .chip").forEach((chip) => chip.addEventListener("click", () => {
    catalog.level = chip.dataset.level || "all";
    view.querySelectorAll("#levelChips .chip").forEach((c) => c.classList.toggle("active", c === chip));
    renderGrid();
  }));
  const durFilter = view.querySelector("#durFilter");
  if (durFilter) durFilter.addEventListener("change", () => { catalog.dur = durFilter.value || "all"; renderGrid(); });
  renderGrid();

  // Poll while any video is being generated.
  let timer = null, stopped = false;
  const schedule = () => {
    if (stopped) return;
    if (!videos.some((v) => v.status === "queued" || v.status === "processing")) return;
    timer = setTimeout(async () => {
      try {
        const resp = await get("/videos");
        if (stopped) return;
        const hadPending = videos.some((v) => v.status === "queued" || v.status === "processing");
        videos = resp.items || [];
        renderGrid();
        if (hadPending && !videos.some((v) => v.status === "queued" || v.status === "processing")) ctx.refreshStats();
      } catch (e) { /* keep old data */ }
      schedule();
    }, 2000);
  };
  schedule();
  ctx.onCleanup(() => { stopped = true; if (timer) clearTimeout(timer); });
}

/* ============================================================ UPLOAD ============================================================ */
const PIPELINE_STEPS = [
  { at: 4, label: "准备视频源 / 下载链接" },
  { at: 14, label: "转码并生成封面" },
  { at: 24, label: "解析字幕或本地 Whisper 听写" },
  { at: 38, label: "翻译逐句字幕" },
  { at: 48, label: "逐句切片视频" },
  { at: 72, label: "定位四六级 / 专四专八重点词汇与短语" },
  { at: 84, label: "生成单词语音（有道 / 本地语音）" },
  { at: 100, label: "精听课程已生成" },
];

function hydrateIcons(root) {
  root.querySelectorAll("[data-ico]").forEach((el) => { if (!el.dataset.icoDone) { el.innerHTML = icon(el.dataset.ico); el.dataset.icoDone = "1"; } });
}

export async function renderUpload(view, ctx) {
  document.title = "上传视频 · LINGUA 精听工坊";
  const meta = await get("/meta").catch(() => null);
  const uploadCfg = meta?.upload || {};
  const maxVideoMb = Number(uploadCfg.max_video_mb) || 2048;
  const maxSubMb = Number(uploadCfg.max_subtitle_mb) || 10;
  const VIDEO_EXTS = ["mp4", "mov", "mkv", "webm", "m4v", "avi", "flv", "ts"];
  const SUB_EXTS = ["srt", "vtt", "ass", "ssa"];
  const state = {
    tab: "file", mode: "bilingual", file: null, bilingual: null, enSub: null, zhSub: null,
    title: "", link: "", linkTitle: "", subOffset: "", shared: false, error: "", submitting: false, process: null, timer: null, stopped: false,
  };
  view.innerHTML = `
    <div class="page-enter">
      <div class="page-head">
        <div>
          <span class="eyebrow">CREATE A LESSON</span>
          <h1>上传视频，生成你的精听课</h1>
          <p>支持视频链接、视频 + 中英字幕、视频 + 英文字幕、视频无字幕四种方式；字幕支持 .srt / .vtt / .ass / .ssa，视频与字幕可以一起拖拽进页面自动识别。自动完成字幕、翻译、逐句切片、四六级词汇和单词语音。</p>
        </div>
      </div>
      <div class="upload-layout">
        <div id="uploadMain"></div>
        <aside class="upload-side">
          <div class="card tip-card">
            <div class="panel-title"><h3>${icon("zap")} 自动处理流水线</h3></div>
            <div class="flow-list">
              <div class="flow-step"><span class="flow-num">1</span><div><strong>获取视频与字幕</strong><small>链接由 yt-dlp 抓取；无字幕自动调用本地 Whisper 听写。</small></div></div>
              <div class="flow-step"><span class="flow-num">2</span><div><strong>逐句合并与翻译</strong><small>字幕对齐成完整句，缺中文时走 AI / 机器翻译 / 离线词库兜底。</small></div></div>
              <div class="flow-step"><span class="flow-num">3</span><div><strong>逐句切片</strong><small>每个句子切为独立小视频，可单句循环听、下载。</small></div></div>
              <div class="flow-step"><span class="flow-num">4</span><div><strong>四六级词汇定位</strong><small>基于内置 19k 分级词库（初中 / 高中 / 四级 / 六级 / 专四 / 专八 / 进阶），标注音标、等级、释义与语境。</small></div></div>
              <div class="flow-step"><span class="flow-num">5</span><div><strong>单词语音库</strong><small>自动拉取美音 / 英音并缓存到本地，失效时使用系统语音兜底。</small></div></div>
            </div>
          </div>
          <div class="card tip-card">
            <div class="panel-title"><h3>${icon("film")} 四种视频输入方式</h3></div>
            <div class="input-types">
              <div class="input-type">${icon("link")} 视频链接（B 站 / YouTube）<span class="badge ok">支持</span></div>
              <div class="input-type">${icon("fileText")} 视频 + 中英字幕<span class="badge ok">支持</span></div>
              <div class="input-type">${icon("fileText")} 视频 + 英文字幕<span class="badge ok">自动翻译</span></div>
              <div class="input-type">${icon("headphones")} 视频无字幕<span class="badge lime">AI 听写</span></div>
            </div>
            <div class="divider"></div>
            <p class="small muted" style="margin:0 0 8px">单词语音上哪里找？本项目用有道词典发音并缓存，正式上线可替换为讯飞 / Azure / 韦氏等授权服务。</p>
            <a class="link" href="#/sources">查看词库与发音来源 ${icon("arrowRight")}</a>
          </div>
        </aside>
      </div>
    </div>`;
  const main = view.querySelector("#uploadMain");
  const extOf = (name) => (String(name || "").split(".").pop() || "").toLowerCase();
  const isVideoFile = (f) => VIDEO_EXTS.includes(extOf(f?.name));
  const isSubFile = (f) => SUB_EXTS.includes(extOf(f?.name));

  async function readSubtitleScript(file) {
    try {
      const buf = await file.slice(0, 65536).arrayBuffer();
      let text = "";
      try { text = new TextDecoder("utf-8").decode(buf); } catch (e) { /* noop */ }
      if (text.includes("\uFFFD")) {
        try { text = new TextDecoder("gb18030").decode(buf); } catch (e) { /* noop */ }
      }
      const cjk = (text.match(/[\u3400-\u9fff]/g) || []).length;
      const latin = (text.match(/[A-Za-z]/g) || []).length;
      return { cjk, latin };
    } catch (e) { return { cjk: 0, latin: 0 }; }
  }

  async function classifySubtitleFiles(files) {
    const out = [];
    for (const f of files) {
      const name = String(f.name || "").toLowerCase();
      const { cjk, latin } = await readSubtitleScript(f);
      let lang = "unknown";
      if (/(^|[._\-\s])(zh|chs|cht|chi|cn|中文|中字|简体|繁体)([._\-\s]|$)/.test(name)) lang = "zh";
      else if (/(^|[._\-\s])(en|eng|english)([._\-\s]|$)/.test(name)) lang = "en";
      else if (cjk > 0 && cjk >= latin * 0.3) lang = "zh";
      else if (latin > 0) lang = "en";
      out.push({ file: f, lang });
    }
    return out;
  }

  // Unified drag-and-drop handling: supports a subtitle dropped onto the big video box, and
  // dropping a video + subtitle(s) together anywhere on the upload page (auto-routed by extension).
  async function handleDroppedFiles(fileList, zoneKind = null) {
    const files = Array.from(fileList || []).filter(Boolean);
    if (!files.length || state.submitting || state.process) return;
    captureInputs();
    state.error = "";
    const videos = files.filter(isVideoFile);
    const subs = files.filter(isSubFile);
    const unknown = files.filter((f) => !isVideoFile(f) && !isSubFile(f));
    let changed = false;
    const notes = [];

    // A subtitle dropped onto the big video box is treated as a subtitle, not as a bad video.
    if (zoneKind === "video" && !videos.length) zoneKind = null;

    if (videos.length) {
      const v = videos[0];
      if (v.size > maxVideoMb * 1024 * 1024) {
        state.error = `视频「${v.name}」超过 ${maxVideoMb} MB 上限，请压缩后再上传`;
      } else {
        state.file = v;
        changed = true;
        if (videos.length > 1) notes.push(`一次只使用第一个视频：${v.name}`);
      }
    }

    const validSubs = [];
    for (const f of subs) {
      if (f.size > maxSubMb * 1024 * 1024) state.error = `字幕「${f.name}」超过 ${maxSubMb} MB 上限`;
      else validSubs.push(f);
    }

    if (validSubs.length === 1) {
      const f = validSubs[0];
      let slot = ["bilingual", "enSub", "zhSub"].includes(zoneKind) ? zoneKind : null;
      if (!slot) {
        if (state.mode === "en") slot = "enSub";
        else {
          slot = "bilingual";
          if (state.mode === "none") { state.mode = "bilingual"; notes.push("已切换到「视频 + 中英字幕」"); }
        }
      }
      if (slot === "bilingual") { state.bilingual = f; state.enSub = null; state.zhSub = null; }
      else if (slot === "enSub") { state.enSub = f; state.bilingual = null; }
      else { state.zhSub = f; state.bilingual = null; }
      changed = true;
    } else if (validSubs.length >= 2) {
      const classified = await classifySubtitleFiles(validSubs);
      const zhFiles = classified.filter((x) => x.lang === "zh");
      const enFiles = classified.filter((x) => x.lang === "en");
      if (zhFiles.length && enFiles.length) {
        state.enSub = enFiles[0].file;
        state.zhSub = zhFiles[0].file;
        state.bilingual = null;
        if (state.mode !== "bilingual") { state.mode = "bilingual"; notes.push("已切换到「视频 + 中英字幕」"); }
        notes.push(`已识别英文字幕：${enFiles[0].file.name}，中文字幕：${zhFiles[0].file.name}`);
        changed = true;
      } else {
        state.error = "检测到多个字幕文件，但无法判断中英文：请把英文字幕拖到「英文字幕」、中文字幕拖到「中文字幕」";
      }
    }

    if (!videos.length && !subs.length && unknown.length) {
      const f = unknown[0];
      state.error = zoneKind === "video" || zoneKind === null
        ? `无法识别文件「${f.name}」：视频支持 MP4 / MOV / MKV / WebM / M4V / AVI，字幕支持 .srt / .vtt / .ass / .ssa`
        : `字幕仅支持 .srt / .vtt / .ass / .ssa 文件（拖入的是「${f.name}」）`;
    } else if (unknown.length && (videos.length || subs.length)) {
      notes.push(`已忽略无法识别的文件：${unknown.map((f) => f.name).join("、")}`);
    }

    if (notes.length) toast(notes.join("；"));
    if (changed || state.error) renderForm();
  }

  function dropzoneHtml(kind, file, { small = false, title = "", hint = "", accept = "" } = {}) {
    const has = !!file;
    return `<div class="dropzone ${small ? "sm" : ""} ${has ? "has-file" : ""}" data-drop="${kind}" role="button" tabindex="0">
      <input type="file" hidden data-file="${kind}" accept="${accept}" />
      ${has ? `<div class="dz-file"><span style="color:var(--green)">${icon("checkSquare")}</span><div><strong>${esc(file.name)}</strong><small>${formatBytes(file.size)} · 点击可更换</small></div></div>`
        : `<div class="dz-icon">${icon(kind === "video" ? "upload" : "fileText")}</div><strong>${esc(title)}</strong><small>${hint}</small>`}
    </div>`;
  }

  function sharedBoxHtml() {
    return `<label class="shared-opt" style="display:flex;gap:10px;align-items:flex-start;margin-top:16px;padding:12px 14px;border:1px solid var(--line);border-radius:12px;cursor:pointer">
      <input type="checkbox" id="uploadShared" ${state.shared ? "checked" : ""} style="margin-top:3px;width:16px;height:16px;flex:none" />
      <span><strong style="display:block;font-size:13.5px">共享给其他用户（可选）</strong><small class="muted" style="display:block;line-height:1.55;margin-top:2px">勾选后会提交给管理员审核，通过后这节课程会出现在所有用户的视频库中；不勾选则只有你自己（和管理员）可见。</small></span>
    </label>`;
  }

  function renderForm() {
    const linkMode = state.tab === "link";
    main.innerHTML = `
      <div class="card panel" style="padding:24px">
        <div class="seg-tabs" role="tablist">
          <button type="button" class="${!linkMode ? "active" : ""}" data-tab="file">${icon("upload")} 上传本地视频</button>
          <button type="button" class="${linkMode ? "active" : ""}" data-tab="link">${icon("link")} 粘贴视频链接</button>
        </div>
        <div id="errorSlot">${state.error ? `<div class="error-box" style="margin-bottom:14px">${icon("alert")}<div>${esc(state.error)}</div></div>` : ""}</div>
        ${linkMode ? `
          <label class="form-label" for="linkUrl">视频链接</label>
          <input class="field" id="linkUrl" type="url" value="${esc(state.link)}" placeholder="https://www.bilibili.com/video/BV… 或 https://www.youtube.com/watch?v=…" autocomplete="off" />
          <div class="form-hint">支持 B 站（bilibili.com / b23.tv）与 YouTube（youtube.com / youtu.be）单个视频链接。</div>
          <label class="form-label" style="margin-top:16px" for="linkTitle">课程标题（可选）</label>
          <input class="field" id="linkTitle" value="${esc(state.linkTitle)}" placeholder="默认使用视频原标题" maxlength="120" />
          <div class="notice-box" style="margin-top:16px">${icon("info")}<div>系统会自动下载视频与可用字幕：有双语字幕直接对齐；只有英文字幕自动翻译；没有独立字幕轨时调用本地 Whisper 听写。注意：B 站很多课程只提供弹幕，或把中英字幕直接压进画面（硬字幕），这类视频没有字幕文件可下载，只能听写英文（10 分钟视频约需几分钟，期间网页仍可正常使用）；如果你能找到 srt / vtt 字幕文件，改用「上传本地视频 → 视频 + 中英字幕」会快很多。若视频需要登录 Cookie 或当前网络不可达，会给出明确原因，不影响本地上传。</div></div>
          ${sharedBoxHtml()}
          <div class="row" style="margin-top:18px;justify-content:space-between;gap:12px;flex-wrap:wrap">
            <span class="small muted">${icon("clock")} 下载与生成通常需要 1–5 分钟，取决于视频长度与网速。</span>
            <button class="btn lg" id="submitLink" type="button" ${state.submitting ? "disabled" : ""}>${state.submitting ? '<span class="spinner light"></span> 正在创建…' : `${icon("sparkles")} 抓取并生成精听课`}</button>
          </div>
        ` : `
          ${dropzoneHtml("video", state.file, { title: "点击选择或拖拽视频到这里", hint: `支持 MP4 / MOV / MKV / WebM / M4V / AVI，单个不超过 ${maxVideoMb} MB`, accept: "video/*,.mp4,.mov,.mkv,.webm,.m4v,.avi" })}
          <div class="form-hint" style="margin-top:8px">${icon("layers")} 也可以把<strong>视频和字幕文件一起拖进页面</strong>：系统会按扩展名与内容自动识别视频、双语字幕、英文字幕与中文字幕；只拖字幕文件时也会自动放进对应字幕槽位。</div>
          <label class="form-label" style="margin-top:16px" for="videoTitle">课程标题（可选）</label>
          <input class="field" id="videoTitle" value="${esc(state.title)}" placeholder="默认使用文件名，例如：AI 教父 Hinton：我最担心的风险" maxlength="120" />

          <label class="form-label" style="margin-top:18px">字幕情况</label>
          <div class="mode-grid" id="modeGrid">
            <button class="mode-card ${state.mode === "bilingual" ? "active" : ""}" type="button" data-mode="bilingual">
              <span class="mode-ico">${icon("fileText")}</span><strong>视频 + 中英字幕</strong><small>双语字幕文件，或英文字幕 + 中文字幕</small><span class="mode-check">${icon("check")}</span>
            </button>
            <button class="mode-card ${state.mode === "en" ? "active" : ""}" type="button" data-mode="en">
              <span class="mode-ico">${icon("globe")}</span><strong>视频 + 英文字幕</strong><small>只有英文，自动翻译为中文</small><span class="mode-check">${icon("check")}</span>
            </button>
            <button class="mode-card ${state.mode === "none" ? "active" : ""}" type="button" data-mode="none">
              <span class="mode-ico">${icon("headphones")}</span><strong>视频无字幕</strong><small>本地 Whisper 听写英文 + 自动翻译</small><span class="mode-check">${icon("check")}</span>
            </button>
          </div>
          <div class="sub-area">
            ${state.mode === "bilingual" ? `
              ${dropzoneHtml("bilingual", state.bilingual, { small: true, title: "上传双语字幕文件（单文件）", hint: "支持 .srt / .vtt / .ass / .ssa；英文与中文在同一份字幕中，或按时间交替排列" })}
              <div class="sub-or">或分别上传两个文件</div>
              <div class="sub-grid">
                ${dropzoneHtml("enSub", state.enSub, { small: true, title: "英文字幕", hint: ".srt / .vtt / .ass / .ssa" })}
                ${dropzoneHtml("zhSub", state.zhSub, { small: true, title: "中文字幕", hint: ".srt / .vtt / .ass / .ssa" })}
              </div>
              <div class="form-hint">任选一种方式：① 一个双语文件；② 同时上传英文与中文两个字幕文件。系统会按时间轴自动对齐成逐句中英文本；中文字幕整体偏移或帧率不同（时间轴被拉伸/压缩）时会自动估算偏移与缩放后再逐句匹配。</div>
            ` : state.mode === "en" ? `
              ${dropzoneHtml("enSub", state.enSub, { small: true, title: "上传英文字幕文件", hint: ".srt / .vtt / .ass / .ssa；系统会自动翻译成中文" })}
              <div class="form-hint">缺中文时会优先调用已配置的 AI 模型，其次 MyMemory 机器翻译，最后使用离线词库直译兜底。</div>
            ` : `
              <div class="notice-box">${icon("headphones")}<div><strong>无需字幕文件。</strong>系统先用本地 faster-whisper 模型识别英文语音并生成时间轴（base.en 模型），再自动翻译为中文。短视频约 10–30 秒，长视频按音频时长递增。</div></div>
            `}
          </div>
          ${state.mode !== "none" ? `
          <details class="sub-sync-box">
            <summary>${icon("sliders")} 字幕和视频对不齐？设置时间偏移（可选）</summary>
            <div class="sub-sync-row">
              <label for="subOffset">字幕整体偏移（毫秒）</label>
              <input class="field" id="subOffset" type="number" step="100" min="-120000" max="120000" value="${esc(state.subOffset || "")}" placeholder="0" />
              <span class="small muted">正数 = 字幕延后出现；负数 = 字幕提前出现</span>
            </div>
            <div class="form-hint">中英文字幕之间的时间差（整体偏移 / fps 缩放）会自动对齐，无需填写；只有整份字幕相对视频音频整体偏早或偏晚时才需要手动填写。超出视频时长的字幕会自动裁剪或丢弃，字幕缺失的句子会自动回退到 Whisper 听写。</div>
          </details>` : ""}
          ${sharedBoxHtml()}
          <div class="row" style="margin-top:18px;justify-content:space-between;gap:12px;flex-wrap:wrap">
            <span class="small muted">${icon("volume")} 上传即表示你有权将该视频用于个人学习。</span>
            <button class="btn lg" id="submitFile" type="button" ${state.submitting ? "disabled" : ""}>${state.submitting ? '<span class="spinner light"></span> 正在上传…' : `${icon("sparkles")} 生成精听课程`}</button>
          </div>
        `}
      </div>`;

    // Tab switching
    main.querySelectorAll("[data-tab]").forEach((btn) => btn.addEventListener("click", () => {
      captureInputs();
      state.tab = btn.dataset.tab; state.error = ""; renderForm();
    }));
    // Mode cards
    main.querySelectorAll("[data-mode]").forEach((btn) => btn.addEventListener("click", () => {
      captureInputs();
      state.mode = btn.dataset.mode; state.error = ""; renderForm();
    }));
    // Inputs
    const titleInput = main.querySelector("#videoTitle");
    if (titleInput) titleInput.addEventListener("input", () => { state.title = titleInput.value; });
    const linkInput = main.querySelector("#linkUrl");
    if (linkInput) linkInput.addEventListener("input", () => { state.link = linkInput.value.trim(); });
    const linkTitle = main.querySelector("#linkTitle");
    if (linkTitle) linkTitle.addEventListener("input", () => { state.linkTitle = linkTitle.value; });
    const subOffset = main.querySelector("#subOffset");
    if (subOffset) subOffset.addEventListener("input", () => { state.subOffset = subOffset.value.trim(); });
    const sharedCb = main.querySelector("#uploadShared");
    if (sharedCb) sharedCb.addEventListener("change", () => { state.shared = sharedCb.checked; });
    // Dropzones
    main.querySelectorAll("[data-drop]").forEach((zone) => {
      const kind = zone.dataset.drop;
      const input = zone.querySelector("input[type=file]");
      const applyPicked = (file) => {
        if (!file) return;
        captureInputs();
        state.error = "";
        setDropFile(kind, file);
        renderForm();
      };
      zone.addEventListener("click", () => input.click());
      input.addEventListener("click", (e) => e.stopPropagation());
      zone.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); input.click(); } });
      input.addEventListener("change", () => { const f = input.files[0]; input.value = ""; applyPicked(f); });
      zone.addEventListener("dragover", (e) => {
        e.preventDefault();
        if (e.dataTransfer) e.dataTransfer.dropEffect = "copy";
        zone.classList.add("drag");
      });
      zone.addEventListener("dragleave", (e) => { if (!zone.contains(e.relatedTarget)) zone.classList.remove("drag"); });
      zone.addEventListener("drop", (e) => {
        e.preventDefault();
        e.stopPropagation();
        zone.classList.remove("drag");
        if (e.dataTransfer?.files?.length) handleDroppedFiles(e.dataTransfer.files, kind);
      });
    });
    const sf = main.querySelector("#submitFile");
    if (sf) sf.addEventListener("click", submitFile);
    const sl = main.querySelector("#submitLink");
    if (sl) sl.addEventListener("click", submitLink);
  }

  function captureInputs() {
    const v = main.querySelector("#videoTitle"); if (v) state.title = v.value;
    const l = main.querySelector("#linkUrl"); if (l) state.link = l.value.trim();
    const lt = main.querySelector("#linkTitle"); if (lt) state.linkTitle = lt.value;
    const so = main.querySelector("#subOffset"); if (so) state.subOffset = so.value.trim();
    const sh = main.querySelector("#uploadShared"); if (sh) state.shared = !!sh.checked;
  }

  function setDropFile(kind, file) {
    const ext = extOf(file.name);
    if (kind === "video") {
      if (!VIDEO_EXTS.includes(ext)) { state.error = `视频格式不支持（.${ext || "?"}），请选择 MP4 / MOV / MKV / WebM / M4V / AVI 文件`; return; }
      if (file.size > maxVideoMb * 1024 * 1024) { state.error = `视频超过 ${maxVideoMb} MB 上限，请压缩后再上传`; return; }
      state.file = file;
    } else {
      if (!SUB_EXTS.includes(ext)) { state.error = `字幕仅支持 .srt / .vtt / .ass / .ssa 文件（当前是 .${ext || "?"}）`; return; }
      if (file.size > maxSubMb * 1024 * 1024) { state.error = `字幕文件不能超过 ${maxSubMb} MB`; return; }
      if (kind === "bilingual") { state.bilingual = file; state.enSub = null; state.zhSub = null; }
      if (kind === "enSub") { state.enSub = file; state.bilingual = null; }
      if (kind === "zhSub") { state.zhSub = file; state.bilingual = null; }
    }
  }

  function showError(msg) {
    state.error = msg;
    const slot = main.querySelector("#errorSlot");
    if (slot) slot.innerHTML = msg ? `<div class="error-box" style="margin-bottom:14px">${icon("alert")}<div>${esc(msg)}</div></div>` : "";
  }

  async function submitFile() {
    captureInputs();
    if (!state.file) return showError("请先选择一个视频文件");
    if (state.mode === "en" && !state.enSub) return showError("「视频 + 英文字幕」需要上传英文字幕文件（.srt / .vtt / .ass / .ssa）");
    if (state.mode === "bilingual" && !state.bilingual && !(state.enSub && state.zhSub)) return showError("「视频 + 中英字幕」需要上传一个双语字幕文件，或同时上传英文与中文字幕文件（.srt / .vtt / .ass / .ssa）");
    state.error = ""; state.submitting = true; renderForm();
    try {
      const fd = new FormData();
      fd.append("file", state.file, state.file.name);
      fd.append("subtitle_mode", state.mode);
      fd.append("title", state.title || "");
      fd.append("shared", state.shared ? "1" : "0");
      if (state.mode !== "none") {
        const offsetNum = Number(state.subOffset || 0);
        fd.append("subtitle_offset_ms", String(Number.isFinite(offsetNum) ? Math.max(-120000, Math.min(120000, Math.round(offsetNum))) : 0));
      }
      if (state.bilingual) fd.append("subtitles_bilingual", state.bilingual, state.bilingual.name);
      if (state.enSub) fd.append("subtitles_en", state.enSub, state.enSub.name);
      if (state.zhSub) fd.append("subtitles_zh", state.zhSub, state.zhSub.name);
      const resp = await api("/videos/upload", { method: "POST", formData: fd, timeout: 0 });
      startProcess(resp.video_id);
    } catch (err) {
      state.submitting = false; renderForm(); showError(err.message || "上传失败");
    }
  }

  async function submitLink() {
    captureInputs();
    if (!/^https?:\/\//i.test(state.link)) return showError("请输入完整的 B 站或 YouTube 视频链接（以 http(s):// 开头）");
    if (!/(bilibili\.com|b23\.tv|youtube\.com|youtu\.be)/i.test(state.link)) return showError("仅支持 B 站（bilibili.com / b23.tv）与 YouTube（youtube.com / youtu.be）链接");
    state.error = ""; state.submitting = true; renderForm();
    try {
      const resp = await post("/videos/from-url", { url: state.link, title: state.linkTitle || null, shared: !!state.shared });
      startProcess(resp.video_id);
    } catch (err) {
      state.submitting = false; renderForm(); showError(err.message || "创建失败");
    }
  }

  function startProcess(videoId) {
    state.submitting = false; state.error = "";
    state.process = { id: videoId, video: { status: "queued", progress: 0, stage: "排队中", title: state.title || state.linkTitle || "新精听课" }, readyHandled: false };
    renderProcess();
    schedulePoll();
  }

  function renderProcess() {
    const p = state.process;
    if (!p) { renderForm(); return; }
    const v = p.video;
    const failed = v.status === "failed";
    const ready = v.status === "ready";
    let activeIdx = PIPELINE_STEPS.findIndex((st) => st.at > (v.progress || 0));
    if (activeIdx === -1) activeIdx = PIPELINE_STEPS.length - 1;
    main.innerHTML = `
      <div class="card process-panel">
        <div class="row between" style="align-items:flex-start;margin-bottom:6px">
          <div>
            <span class="eyebrow">${failed ? "FAILED" : ready ? "READY" : "PROCESSING"}</span>
            <h2 style="margin:7px 0 4px;font-size:22px;letter-spacing:-.3px">${failed ? "生成遇到问题" : ready ? "精听课程已生成" : "正在生成精听课…"}</h2>
            <p class="muted small" style="margin:0">${esc(v.title || "新精听课")}</p>
          </div>
          <span class="badge ${failed ? "err" : ready ? "ok" : "processing"}">${failed ? "失败" : ready ? "已完成" : `${v.progress || 0}%`}</span>
        </div>
        ${failed ? `
          <div class="error-box" style="margin:14px 0 16px">${icon("alert")}<div><strong>失败原因：</strong>${esc(v.error || "处理失败")}</div></div>
          <div class="row wrap">
            <button class="btn" id="retryProcess" type="button">${icon("refresh")} 重试生成</button>
            <a class="btn outline" href="#/video/${esc(p.id)}">查看详情</a>
            <button class="btn ghost" id="resetProcess" type="button">重新选择文件</button>
          </div>` : `
          <div class="progress-lg" style="margin:16px 0 8px"><span id="procBar" style="width:${Math.max(3, v.progress || 0)}%"></span></div>
          <div class="row between small muted" style="margin-bottom:14px"><span id="procStage">${esc(v.stage || "排队中")}</span><span id="procPct">${v.progress || 0}%</span></div>
          ${v.subtitle_note ? `<div class="notice-box" id="asrNote" style="margin-bottom:14px">${icon("info")}<div>${esc(v.subtitle_note)}</div></div>` : ""}
          <div class="process-steps" id="procSteps">
            ${PIPELINE_STEPS.map((st, i) => `<div class="pstep ${i < activeIdx || ready ? "done" : ""} ${i === activeIdx && !ready ? "active" : ""}">
              <span class="ps-dot">${i < activeIdx || ready ? icon("check") : i + 1}</span><span>${esc(st.label)}</span>
            </div>`).join("")}
          </div>
          <div class="notice-box">${icon("info")}<div>${ready ? "即将打开课程页…" : "视频正在后台处理。你可以先切换到其他页面，处理完成后它会出现在「视频库」里；也可以留在这里等待自动跳转。"}</div></div>
          <div class="row" style="margin-top:16px;justify-content:space-between;flex-wrap:wrap;gap:10px">
            <a class="link" href="#/home">← 返回视频库（后台继续处理）</a>
            ${ready ? `<a class="btn" href="#/video/${esc(p.id)}">立即查看课程 ${icon("arrowRight")}</a>` : `<button class="btn ghost sm" id="resetProcess" type="button">再上传一个</button>`}
          </div>`}
      </div>`;
    hydrateIcons(main);
    const retryBtn = main.querySelector("#retryProcess");
    if (retryBtn) retryBtn.addEventListener("click", async () => {
      retryBtn.disabled = true; retryBtn.innerHTML = `<span class="spinner light"></span> 重试中…`;
      try {
        const resp = await post(`/videos/${p.id}/retry`, {});
        p.video = resp.video; p.readyHandled = false; renderProcess(); schedulePoll();
      } catch (err) { showError(err.message); toast(err.message, "err"); renderProcess(); }
    });
    main.querySelectorAll("#resetProcess").forEach((b) => b.addEventListener("click", () => {
      stopPoll(); state.process = null; state.submitting = false; state.title = ""; state.link = ""; state.linkTitle = "";
      ctx.refreshStats(); renderForm();
    }));
  }

  function updateProcessDom() {
    const p = state.process;
    if (!p) return;
    const v = p.video;
    if (v.status === "failed" || v.status === "ready") { renderProcess(); return; }
    if (v.subtitle_note && !main.querySelector("#asrNote")) { renderProcess(); return; }
    const bar = main.querySelector("#procBar"), stage = main.querySelector("#procStage"), pct = main.querySelector("#procPct");
    if (bar) bar.style.width = `${Math.max(3, v.progress || 0)}%`;
    if (stage) stage.textContent = v.stage || "处理中";
    if (pct) pct.textContent = `${v.progress || 0}%`;
    const steps = main.querySelectorAll("#procSteps .pstep");
    let activeIdx = PIPELINE_STEPS.findIndex((st) => st.at > (v.progress || 0));
    if (activeIdx === -1) activeIdx = PIPELINE_STEPS.length - 1;
    steps.forEach((el, i) => {
      el.classList.toggle("done", i < activeIdx);
      el.classList.toggle("active", i === activeIdx);
    });
  }

  function stopPoll() { if (state.timer) { clearTimeout(state.timer); state.timer = null; } }
  function schedulePoll() {
    stopPoll();
    if (state.stopped || !state.process) return;
    state.timer = setTimeout(async () => {
      if (state.stopped || !state.process) return;
      try {
        const data = await get(`/videos/${state.process.id}`);
        if (state.stopped) return;
        const prevStatus = state.process.video.status;
        state.process.video = data.video;
        if (data.video.status === "failed") {
          renderProcess();
          return;
        }
        if (data.video.status === "ready") {
          renderProcess();
          if (!state.process.readyHandled) {
            state.process.readyHandled = true;
            ctx.refreshStats();
            toast("精听课程已生成！", "ok");
            const id = state.process.id;
            setTimeout(() => { if (!state.stopped) ctx.navigate(`#/video/${id}`); }, 650);
          }
          return;
        }
        updateProcessDom();
        schedulePoll();
      } catch (e) {
        schedulePoll();
      }
    }, 1300);
  }

  // Dropping anywhere on the page (not only precisely on a dropzone) is captured here, and the
  // browser is prevented from navigating away to the dropped file.
  const onDocDragOver = (e) => {
    if (!e.dataTransfer || !Array.from(e.dataTransfer.types || []).includes("Files")) return;
    e.preventDefault();
    if (state.tab === "file" && !state.submitting && !state.process) e.dataTransfer.dropEffect = "copy";
  };
  const onDocDrop = (e) => {
    if (!e.dataTransfer?.files?.length) return;
    e.preventDefault();
    if (state.tab !== "file" || state.submitting || state.process) return;
    handleDroppedFiles(e.dataTransfer.files, null);
  };
  document.addEventListener("dragover", onDocDragOver);
  document.addEventListener("drop", onDocDrop);
  ctx.onCleanup(() => {
    state.stopped = true;
    stopPoll();
    document.removeEventListener("dragover", onDocDragOver);
    document.removeEventListener("drop", onDocDrop);
  });
  renderForm();
}

/* ============================================================ BATCH ============================================================ */
const BATCH_STATUS = {
  queued: ["status-queued", "排队中"], processing: ["status-processing", "生成中"],
  completed: ["status-done", "全部完成"], partial: ["status-learning", "部分完成"], failed: ["status-failed", "生成失败"],
};
export async function renderBatch(view, ctx) {
  document.title = "批量生成 · LINGUA 精听工坊";
  const meta = await get("/meta").catch(() => ({ levels: [] }));
  const levels = meta.levels?.length ? meta.levels : [
    { id: "zk", label: "初中", name: "初中" }, { id: "gk", label: "高中", name: "高中" },
    { id: "cet4", label: "四级", name: "CET-4" }, { id: "cet6", label: "六级", name: "CET-6" }, { id: "tem4", label: "专四", name: "TEM-4" }, { id: "tem8", label: "专八", name: "TEM-8" }, { id: "advanced", label: "进阶", name: "考研 / 雅思" },
  ];
  let jobs = (await get("/batch/jobs")).items || [];
  let stopped = false, timer = null, submitting = false;

  view.innerHTML = `
    <div class="page-enter">
      <div class="page-head">
        <div>
          <span class="eyebrow">${icon("layers")} ADVANCED · BATCH GENERATION</span>
          <h1>批量生成精听视频 <span class="badge advanced" style="vertical-align:middle">进阶</span></h1>
          <p>一次粘贴多个 B 站 / YouTube 链接，系统会排队依次完成下载、字幕 / 听写、翻译、逐句切片、四六级词汇和发音生成，每个链接生成一节完整精听课。</p>
        </div>
      </div>
      <div class="batch-layout">
        <div>
          <div class="card batch-form">
            <div class="panel-title"><h3>${icon("list")} 新建批量任务</h3><span class="badge">最多 10 条链接</span></div>
            <label class="form-label" for="batchUrls">视频链接（每行一个）</label>
            <textarea class="field" id="batchUrls" spellcheck="false" placeholder="https://www.bilibili.com/video/BV1xxxxxxxxx&#10;https://www.youtube.com/watch?v=xxxxxxxxxxx&#10;https://www.bilibili.com/video/BV1yyyyyyyyy"></textarea>
            <div id="batchError" style="margin-top:10px"></div>
            <div class="row wrap" style="margin-top:14px;gap:12px">
              <div style="min-width:170px">
                <label class="form-label" for="batchLevel">默认学习等级</label>
                <select class="field" id="batchLevel">
                  ${levels.map((l) => `<option value="${esc(l.id)}" ${l.id === "cet6" ? "selected" : ""}>${esc(l.name)} · ${esc(l.label)}</option>`).join("")}
                </select>
              </div>
              <div class="grow" style="align-self:flex-end;text-align:right">
                <button class="btn lg" id="batchSubmit" type="button">${icon("layers")} 创建批量任务</button>
              </div>
            </div>
            <div class="notice-box" style="margin-top:16px">${icon("info")}<div>服务器需要能够访问对应视频站点；需要登录 Cookie 或地区受限的视频会在该条目上显示失败原因，不影响同批次其他链接。默认等级只作为打开课程时的推荐等级，你仍可在课程内重新选择。</div></div>
          </div>
          <div class="card tip-card" style="margin-top:15px">
            <div class="panel-title"><h3>${icon("zap")} 批量生成是怎样工作的</h3></div>
            <div class="flow-list">
              <div class="flow-step"><span class="flow-num">1</span><div><strong>顺序排队</strong><small>任务进入后台队列，逐条处理，避免同时下载和转码占满资源。</small></div></div>
              <div class="flow-step"><span class="flow-num">2</span><div><strong>复用的精听流水线</strong><small>与单个链接导入完全相同的字幕、翻译、切片、词汇与语音流程。</small></div></div>
              <div class="flow-step"><span class="flow-num">3</span><div><strong>结果直达课程库</strong><small>成功条目可直接进入课程；失败条目保留视频记录与错误原因，可单独重试。</small></div></div>
            </div>
          </div>
        </div>
        <div>
          <div class="section-head" style="margin-top:0"><div><h2>批量任务记录</h2><p id="batchSummary">共 ${jobs.length} 个任务</p></div><button class="icon-btn" id="batchRefresh" type="button" title="刷新">${icon("refresh")}</button></div>
          <div id="jobList" class="job-list"></div>
        </div>
      </div>
    </div>`;
  hydrateIcons(view);
  const jobList = view.querySelector("#jobList");

  function renderJobs() {
    if (!jobs.length) {
      jobList.innerHTML = `<div class="empty"><span style="display:contents;color:var(--muted-2)">${icon("layers")}</span><strong>还没有批量任务</strong><div class="small" style="max-width:340px">在左侧粘贴多条 B 站或 YouTube 链接，创建第一个批量生成任务。</div></div>`;
      return;
    }
    jobList.innerHTML = jobs.map((job) => {
      const [badgeCls, badgeLabel] = BATCH_STATUS[job.status] || ["status-queued", job.status];
      const pct = job.total ? Math.round((job.completed + job.failed * 0.4) / job.total * 100) : 0;
      const active = job.status === "queued" || job.status === "processing";
      return `<div class="job-card">
        <div class="job-head">
          <strong>${icon("layers")} 批量任务 · ${esc(job.id.slice(0, 10))} <small>${fmtDate(job.created_at)} · 默认 ${esc((levels.find((l) => l.id === job.default_level) || {}).name || job.default_level)}</small></strong>
          <span class="badge ${badgeCls}">${active ? '<span class="spinner" style="width:11px;height:11px;border-width:1.5px"></span>' : ""}${badgeLabel}</span>
        </div>
        <div class="job-progress"><span style="width:${job.status === "completed" ? 100 : Math.max(4, pct)}%"></span></div>
        <div class="row between small muted" style="margin:-4px 0 10px"><span>成功 ${job.completed} / ${job.total}${job.failed ? ` · 失败 ${job.failed}` : ""}</span><span>${pct}%</span></div>
        <div class="job-items">
          ${(job.items || []).map((item) => {
            const st = item.status || "queued";
            const iconName = st === "done" ? "checkSquare" : st === "failed" ? "x" : st === "processing" ? "rotate" : "clock";
            const link = item.video_id && (st === "done" || item.error) ? `<a class="ji-link" href="#/video/${esc(item.video_id)}">${st === "done" ? "查看课程" : "查看详情"} ${icon("arrowRight")}</a>` : "";
            return `<div class="job-item ${esc(st)}">
              <span class="ji-icon">${st === "processing" ? '<span class="spinner" style="width:14px;height:14px;border-width:1.6px"></span>' : icon(iconName)}</span>
              <div class="ji-body">
                <b>${esc(item.title || item.url)}</b>
                <small>${st === "done" ? "精听课程已生成" : st === "processing" ? "正在下载、识别与切分…" : st === "failed" ? esc(item.error || "生成失败") : esc(item.url)}</small>
              </div>
              ${link}
            </div>`;
          }).join("")}
        </div>
      </div>`;
    }).join("");
    const sum = view.querySelector("#batchSummary");
    if (sum) sum.textContent = `共 ${jobs.length} 个任务 · 进行中 ${jobs.filter((j) => j.status === "queued" || j.status === "processing").length} 个`;
    hydrateIcons(jobList);
  }
  renderJobs();

  function schedule() {
    if (stopped) return;
    if (timer) clearTimeout(timer);
    if (!jobs.some((j) => j.status === "queued" || j.status === "processing")) return;
    timer = setTimeout(async () => {
      try {
        const resp = await get("/batch/jobs");
        if (stopped) return;
        jobs = resp.items || [];
        renderJobs();
        ctx.refreshStats();
      } catch (e) { /* noop */ }
      schedule();
    }, 2500);
  }
  schedule();

  const submit = view.querySelector("#batchSubmit");
  const errorBox = view.querySelector("#batchError");
  submit.addEventListener("click", async () => {
    if (submitting) return;
    const raw = view.querySelector("#batchUrls").value;
    const urls = [...new Set(raw.split(/\n+/).map((s) => s.trim()).filter(Boolean))];
    const level = view.querySelector("#batchLevel").value;
    errorBox.innerHTML = "";
    const showErr = (msg) => { errorBox.innerHTML = `<div class="error-box">${icon("alert")}<div>${esc(msg)}</div></div>`; hydrateIcons(errorBox); };
    if (!urls.length) return showErr("请至少输入一条 B 站或 YouTube 视频链接");
    if (urls.length > 10) return showErr("一次最多创建 10 条链接的批量任务，请分批提交");
    for (const u of urls) {
      if (!/^https?:\/\//i.test(u) || !/(bilibili\.com|b23\.tv|youtube\.com|youtu\.be)/i.test(u)) return showErr(`链接不受支持：${u.slice(0, 70)}（仅支持 B 站 / YouTube）`);
    }
    submitting = true; submit.disabled = true; submit.innerHTML = `<span class="spinner light"></span> 正在创建…`;
    try {
      await post("/batch/jobs", { items: urls.map((url) => ({ url })), level });
      view.querySelector("#batchUrls").value = "";
      jobs = (await get("/batch/jobs")).items || [];
      renderJobs(); schedule(); ctx.refreshStats(); toast("批量任务已创建，开始后台生成");
    } catch (err) { showErr(err.message || "创建失败"); }
    finally { submitting = false; submit.disabled = false; submit.innerHTML = `${icon("layers")} 创建批量任务`; }
  });
  view.querySelector("#batchRefresh").addEventListener("click", async () => {
    try { jobs = (await get("/batch/jobs")).items || []; renderJobs(); schedule(); } catch (e) { toast(e.message, "err"); }
  });
  ctx.onCleanup(() => { stopped = true; if (timer) clearTimeout(timer); });
}

/* ============================================================ SOURCES ============================================================ */
export async function renderSources(view, ctx) {
  document.title = "词库与来源 · LINGUA 精听工坊";
  const meta = await get("/meta");
  const e = meta.engines || {};
  const engines = [
    { ico: "headphones", title: "语音识别 ASR", ok: e.asr?.ready, label: e.asr?.label || "未配置", note: "无字幕视频用它生成英文字幕时间轴；复述录音也用它转写。" },
    { ico: "bookOpen", title: "离线词典与分级", ok: e.dictionary?.ready, label: e.dictionary?.label || "未就绪", note: `内置 ${e.dictionary?.phrases || 0} 条常见短语；缺词自动从有道词典补齐并缓存。` },
    { ico: "volume", title: "单词语音库", ok: true, label: e.word_audio?.label || "系统语音", note: "每个重点词 / 短语生成美音 US 与英音 UK，缓存在服务器本地；美音优先韦氏官方音频，其余走有道。" },
    { ico: "globe", title: "逐句翻译", ok: true, label: e.translation?.label || "机器翻译", note: "有原中文字幕直接对齐；缺失时按 AI 大模型 → MyMemory → Google 公共接口 → 离线关键词 依次兜底，离线关键词可在课程页点「重新翻译」。" },
    { ico: "message", title: "复述点评", ok: true, label: e.summary_eval?.label || "启发式评分", note: "未配置大模型时按关键概念覆盖、长度与英文表达启发式给分；配置 AI 后由大模型给分并写中文点评，失败自动回退。" },
    { ico: "film", title: "视频处理", ok: !!e.ffmpeg, label: e.ffmpeg ? "ffmpeg 已就绪" : "ffmpeg 未安装", note: "负责转码、生成封面、切分逐句小视频与提取音频。" },
    { ico: "link", title: "链接导入", ok: !!e.yt_dlp && !!e.url_import_enabled, label: e.yt_dlp ? (e.url_import_enabled ? "yt-dlp 已就绪 · 支持 B 站 / YouTube" : "链接导入已关闭") : "yt-dlp 未安装", note: "链接导入还要求服务器网络能访问对应站点；受限时请改用本地上传。" },
  ];
  const guide = meta.audio_library_guide || [];
  view.innerHTML = `
    <div class="page-enter">
      <div class="page-head">
        <div>
          <span class="eyebrow">${icon("info")} LEXICON · AUDIO · ENGINES</span>
          <h1>词库、发音与生成引擎</h1>
          <p>这节课的词汇等级、音标、中文释义和单词发音从哪里来？这里给出完整说明与「单词语音库上哪里找」的落地建议。</p>
        </div>
        <a class="btn soft" href="#/upload">${icon("upload")} 去试一节视频</a>
      </div>

      <div class="section-head" style="margin-top:6px"><div><h2>当前引擎状态</h2><p>数据来自后端 <code style="font-family:var(--font-mono);font-size:12px">/api/v1/meta</code> 实时探测。</p></div></div>
      <div class="engine-grid">
        ${engines.map((x) => `<div class="engine-card">
          <div class="ec-top"><span class="ec-icon">${icon(x.ico)}</span><span class="${x.ok ? "dot-ok" : "dot-off"}" title="${x.ok ? "就绪" : "未就绪"}"></span></div>
          <strong>${esc(x.title)}</strong>
          <small style="color:var(--ink-2);font-weight:650">${esc(x.label)}</small>
          <small>${esc(x.note)}</small>
        </div>`).join("")}
      </div>

      <div class="section-head"><div><h2>一节课的生成流程</h2><p>从视频源到可学习的精听课，全部由 Python 后端自动完成。</p></div></div>
      <div class="pipeline-row">
        ${[
          ["1", "视频源", "本地上传 / B 站 / YouTube 链接"],
          ["2", "字幕 / 听写", "SRT / VTT 解析，或 Whisper 听写"],
          ["3", "逐句对齐", "英中字幕 DP 对齐 + 机器翻译兜底"],
          ["4", "逐句切片", "ffmpeg 按时间轴切出每句独立视频"],
          ["5", "四六级词汇", "分词、词形还原、词频与考纲分级"],
          ["6", "释义与发音", "韦氏英文释义 + 官方美音 / 有道英音缓存"],
        ].map(([n, t, d]) => `<div class="pipe-card"><b><span class="flow-num" style="display:inline-grid;margin:0">${n}</span>${esc(t)}</b><span>${esc(d)}</span></div>`).join("")}
      </div>

      <div class="section-head"><div><h2>单词语音库上哪里找？</h2><p>不同阶段的推荐选择：原型验证用公开发音接口，正式上线用授权 TTS 或词典 API。</p></div></div>
      <div class="guide-list">
        ${guide.map((g) => `<div class="guide-card ${g.recommended ? "recommended" : ""}">
          <span class="guide-ico">${icon(g.recommended ? "sparkles" : "volume")}</span>
          <div class="guide-body">
            <h4>${esc(g.name)} ${g.recommended ? '<span class="badge lime">本项目采用</span>' : ""}</h4>
            <span class="g-type">${esc(g.type)}</span>
            <p>${esc(g.note)}</p>
            <div class="g-license">${icon("info")} 许可提示：${esc(g.license)}</div>
            ${g.url ? `<a href="${esc(g.url)}" target="_blank" rel="noopener">${esc(g.url.replace(/^https?:\/\//, "").slice(0, 64))} ${icon("external")}</a>` : ""}
          </div>
        </div>`).join("")}
      </div>

      <div class="sources-grid" style="margin-top:22px">
        <div class="card prose-card">
          <h3>7 个等级如何判定（差集，互不重叠）</h3>
          <p>后端把每句英文分词后做词形还原（<code>started → start</code>、<code>presciently → prescient</code>），去掉停用词与过于基础的高频词，再查询离线词典（四六级、专四专八、考研、雅思、托福、GRE 词书 + 初中 / 高中词表合并，约 1.9 万词）得到音标、中文释义与等级。</p>
          <ul>
            <li><strong>差集规则：</strong>每个单词只保留它所在的<strong>最低</strong>等级，优先级为 <code>初中(zk) &lt; 高中(gk) &lt; 四级(cet4) &lt; 六级(cet6) &lt; 专四(tem4) &lt; 专八(tem8) &lt; 考研(ky) &lt; 托福(toefl) &lt; 雅思(ielts) &lt; GRE(gre)</code>。例如 sustainable 同时是高中 / 四级 / 六级 / 托福 / 雅思词，只算高中；deliberate 同时属于四六级 / 专四专八 / 考研 / 托福 / 雅思 / GRE，只算四级。因此 7 个类别互不重叠，弹窗里各卡片计数相加 = 合并后的单词数。</li>
            <li><strong>初中 / 高中：</strong>来自 <code>resources/k12_wordlists.json</code> 的初中（1,985 词）与高中（3,740 词）词表，匹配离线词典后：初中 1,951 词、高中 1,898 词。</li>
            <li><strong>四级 / 六级：</strong>词表中最低等级为 <code>cet4</code>（1,237 词）/ <code>cet6</code>（1,161 词）的词。</li>
            <li><strong>专四 / 专八：</strong>最低等级为 <code>tem4</code>（1,923 词）/ <code>tem8</code>（4,815 词）的词。</li>
            <li><strong>进阶：</strong>最低等级为考研 / 托福 / 雅思 / GRE 的词（合计 6,171 词），标签仍显示具体考试；不再包含专四 / 专八。</li>
            <li><strong>重点短语：</strong>人工整理的 480+ 高频短语与搭配，再补充 50,000+ 词书短语中在文本里出现的搭配（如 side effect、artificial intelligence、neural network）。</li>
            <li><strong>数量控制：</strong>每节课最多约 36 个重点词 + 12 个短语，按出现次数、考纲权重与词频稀有度排序。</li>
            <li><strong>多类别精听：</strong>开始旅程时可以同时勾选多个类别（如六级 + 专四），系统按各类别优先级合并选词并去重。</li>
            <li><strong>短语用法搭配：</strong>常见短语内置人工整理的搭配模板（如 <code>be used to + doing/n.</code>、<code>take over (sth)</code>）；未收录的短语在配置大模型后由模型批量生成「结构 + 中文说明」并缓存，离线时自动跳过。</li>
            <li><strong>近似音 / 近似形辨析：</strong>近似音来自 CMU Pronouncing Dictionary（BSD 风格许可）的音素比对，包含完全同音（whole / hole、site / sight / cite）和只差一个音素的近音（want / won't、quiet / quite、ship / sheep、went / want）；近似形来自内置词书的拼写距离（Damerau-Levenshtein）比对（deliberate / delicate、diary / dairy、desert / dessert 等），并排除词形变化与英美拼写变体；一词多音（present、record、lead、read…）由音素重音差异检测 + 人工校订表提供；一词多义来自离线词书。更常用的词按 Google 10k 词频与考试词表权重标注「更常用」，以上全部离线计算。</li>
            <li><strong>单词 / 短语扩展页：</strong>课程词汇、单词本与答案揭示卡上的「扩展」按钮会打开扇贝式扩展页：多义项、语体（日常口语 / 中性 / 书面正式）与语气（积极 / 消极 / 冒犯 / 视语境而定）、潜台词与使用提醒、日常用法、词组搭配、大字例句（目标词高亮）、同根词 / 派生词、近反义词（标注常用）与词源记忆。离线词书兜底，配置 AI 后由模型按统一 JSON 结构生成并按词缓存（<code>data/cache/word_details.json</code>）。</li>
            <li><strong>专四 / 专八 / 托福 / GRE 独有词不限量 + 每轮词量可调：</strong>带专四 / 专八 / 托福 / GRE 标签且不在四级、六级、考研里的单词全部抽取，不设上限也不占 36 个常规重点词名额；开始精听弹窗可以选择本轮 12 / 20 / 30 / 50 个词或「全部单词」，选择会被记住。</li>
            <li><strong>听写核对：</strong>听力考试点「听出来了」后先显示这个单词的拼写、音标、发音、释义、例句与近似词，再由你选择「听对了，下一个」或「听错了（稍后再考）」；听错会记为没听清并在本轮末尾再考一次，然后进入下一个单词。</li>
            <li><strong>本地语音缺口统计与按等级预下载：</strong>离线词库 19,235 个单词逐一检查本地美音 / 英音文件，管理端「本地语音覆盖」面板可按等级查看分布、列出并搜索缺语音的单词，报告保存在 <code>data/reports/audio_coverage.json</code> 与 <code>audio_missing_words.csv</code>。面板里还可以一键「按等级预下载」：按 初中 → 高中 → 四级 → 六级 → 专四 → 专八 → 进阶 → 未分级 的顺序，逐批并行补齐缺失的美音 + 英音，实时显示总进度、各等级完成数、当前等级与失败清单；任务在后台独立进程运行，可关闭页面，中断后继续只处理仍缺失的词。</li>
            <li><strong>双口音喇叭与音频预加载：</strong>所有喇叭（单词、短语、近似音 / 近似形、一词多音、扩展页关联词、揭示卡、听写核对页等）都是 US + UK 两个；某个口音没有音频时对应喇叭会变灰、加斜杠并禁用。解析视频时并行预下载目标词、短语、近似词与扩展页关联词的英美音频，本地已有音频直接复用；来源包括韦氏美音、有道（US / UK，WAV 自动转 MP3）、DictionaryAPI.dev 与本机 say。</li>
            <li><strong>句子标注与播放控制：</strong>每句英文自动标出难听懂的重点词并内联音标（无音标不标）；围绕重点词的语境词组（如 computational → computational cognitive scientist）整体高亮并附短语音标，译文对应词（计算认知科学家）同步高亮，可一键重听该短语或把它加入单词本，并会作为短语进入听写候选。逐句列表可选「跟随字幕」（播放时不跳动）或「跟随视频」（自动滚到当前句），播放器上的中英 / 仅英文 / 仅中文 / 关闭按钮同时对下方句子生效。解析视频时会并发预生成单词 / 短语扩展内容并写入数据库，跨课程复用。</li>
            <li><strong>全界面点词：</strong>近似音 / 近似形 chips、扩展页派生词与近反义词、课程词汇、字幕/例句中的每个英文单词、句子重点词 chips、单词本词条都可点击。每个关联词都标音标并带独立喇叭按钮；点词弹出快捷词卡（音标、美/英发音、多义项、英文释义、语气提示、例句，优先包含你点击时所在的句子），可一键「加入单词本」或「查看完整扩展页」。</li>
            <li><strong>AI 模型与管理端：</strong>左侧「管理端」实时拉取 <code>/models</code> 列表，可选择或手动输入模型、修改 Base URL / API Key、启用或暂停 AI、测试连接；保存到 <code>data/ai_config.json</code> 后立即生效，无需重启服务。</li>
          </ul>
        </div>
        <div class="card prose-card">
          <h3>字幕、翻译与语音策略</h3>
          <ul>
            <li><strong>已有中英字幕：</strong>按时间戳与顺序用动态规划（DP）把英文 cue 与中文 cue 单调对齐，再合并成完整句，避免逐句硬切导致译文串行。</li>
            <li><strong>只有英文字幕：</strong>按 <code>AI 大模型（已配置时）→ MyMemory → Google 翻译公共接口 → 离线关键词</code> 依次兜底；真实译文会缓存，离线关键词不缓存且句子卡片会标注「非完整翻译」，可点「重新翻译」再做一次。</li>
            <li><strong>无字幕视频：</strong>ffmpeg 抽出 16k 单声道音频，本地 faster-whisper（base.en，CTranslate2 int8）生成带时间戳的英文句子，再翻译。</li>
            <li><strong>单词发音：</strong>美音优先取韦氏学习者词典官方真人发音（Merriam-Webster API），其次有道词典发音接口；英音走有道。音频本地按内容哈希缓存，仍不可用时用 macOS 系统语音转 MP3 兜底，前端最终退化为浏览器 SpeechSynthesis。</li>
            <li><strong>英文释义：</strong>每个重点词 / 短语同时从韦氏学习者词典取 1–3 条浅显英文释义（<code>en_def</code>），与离线词书的中文释义一起展示；短语或韦氏未收录的词自动跳过。</li>
            <li><strong>语音复述：</strong>浏览器 MediaRecorder 录音 → 后端 Whisper 转写 → 提交后评分：未配置大模型时用「关键词覆盖度 + 长度 + 英文质量」启发式；在左侧「管理端」配置任意 OpenAI 兼容模型（或 <code>.env</code> 的 <code>AI_BASE_URL / AI_API_KEY / AI_MODEL</code>）后，由大模型给出得分、评级与逐条中文点评，调用失败自动回退启发式。</li>
            <li><strong>盲听防字幕：</strong>有些视频画面本身就带硬字幕（甚至出现在画面中央），盲听步骤默认用几乎不透明的模糊遮罩盖住<strong>整个画面</strong>、只留声音，因此无论字幕在底部还是中间都不会泄露答案；需要看画面时可在视频下方点「显示画面（关闭遮挡）」。</li>
            <li><strong>长视频分段：</strong>超过 5 分钟的视频会自动切成 2–5 分钟的分段（按句子边界对齐，不截断句子）：课程页可切换「分段观看」并只看本段句子，开始精听时可以只选某一段，练习句子与词汇都限定在该段。</li>
            <li><strong>单词本：</strong>可在课程页词汇面板多选、句子里的词 chips、完成页「全部加入单词本」加入；听写（听力考试 / 单词背诵）中选择「没听清 / 不认识」时会自动把该词加入单词本。</li>
          </ul>
        </div>
        <div class="card prose-card">
          <h3>数据来源与版权提醒</h3>
          <ul>
            <li>内置词书：CET-4 / CET-6 / 专四（核心 + 真题高频）/ 专八（核心 + 真题高频）/ 考研 / 雅思 / 托福 / GRE 共 10 本合并为约 19,000 个词条、50,000+ 短语，来自开源整理的词书数据，仅用于本地学习原型；正式上线建议采购授权词典（如牛津、朗文、柯林斯或韦氏 API）。</li>
            <li>近似音 / 近似形与一词多音：CMU Pronouncing Dictionary（卡内基梅隆大学发音词典，BSD 风格开源许可）+ 离线词书 + 人工校订易混词表；常用度参考 Google 10k 英语词频表与考试词表；短语用法搭配与单词 / 短语扩展页为人工整理模板 + 可选大模型（管理端可切换）生成缓存（保存在本地，不随代码分发）。</li>
            <li>缺词查询与发音：有道词典公开页面接口，只适合开发验证，请勿直接用于商业产品。</li>
            <li>演示视频：TED 演讲节选与字幕（CC BY-NC-ND），仅作本地学习演示；对外提供服务需获得授权或替换为自有 / 公版内容。</li>
            <li>词频表：Google 10k 英语词频表，用于识别过于基础的词并提升重点词质量。</li>
          </ul>
        </div>
        <div class="card prose-card">
          <h3>上线前替换清单</h3>
          <ul>
            <li><strong>词典：</strong>接入授权英汉词典 API 或完整开源词库（如 ECDICT 全量），把标签与释义放到独立词典服务。</li>
            <li><strong>发音：</strong>用讯飞 / Azure Speech / 有道智云 TTS 批量预生成重点词音频，放入对象存储与 CDN。</li>
            <li><strong>ASR：</strong>长视频或高并发场景可将本地 Whisper 切换为云端转写任务，并保留本地模型做降级。</li>
            <li><strong>翻译：</strong>配置任意 OpenAI 兼容模型（<code>AI_BASE_URL / AI_API_KEY / AI_MODEL</code>）即可自动启用 LLM 翻译与更细致的复述评价。</li>
            <li><strong>存储与队列：</strong>将 SQLite + 本地媒体目录替换为 PostgreSQL 与对象存储，把后台线程替换为独立 worker 队列。</li>
          </ul>
        </div>
      </div>
    </div>`;
  hydrateIcons(view);
}
