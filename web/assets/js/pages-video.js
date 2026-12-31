// Video detail page: player, sentence clips, vocabulary panel & wordbook selection, level modal.
import { get, post, del, withMediaToken } from "./api.js";
import { openWordDetail } from "./word-detail.js";
import {
  icon, esc, fmtDuration, fmtTime, fmtDate, toast, confirmDialog, openModal, closeModal,
  audioButtons, wordBadges, stopPronunciation, highlightTerm, clickableEnglish, confusableHtml, usageHtml,
} from "./ui.js";
import { annotatedEnglishHtml, zhLineHtml, termChipHtml } from "./sentence-view.js";

function hydrate(root) {
  root.querySelectorAll("[data-ico]").forEach((el) => { if (!el.dataset.icoDone) { el.innerHTML = icon(el.dataset.ico); el.dataset.icoDone = "1"; } });
}
const STAGE_LABEL = { listening: "听词认词", recognition: "逐句精听", video: "逐句精听", summary: "英文复述", done: "已完成" };
const ADV_TAGS = ["ky", "toefl", "ielts", "gre"];

// 课程难度分级索引（scripts/build_difficulty_index.py → web/assets/data/difficulty.json）
let DIFF_ITEMS = {};
let diffLoaded = false;
async function ensureDiffLoaded() {
  if (diffLoaded) return;
  try {
    const r = await fetch(`/assets/data/difficulty.json?t=${Date.now()}`, { cache: "no-store" });
    if (r.ok) { const d = await r.json(); DIFF_ITEMS = d.items || {}; }
  } catch (e) { /* noop */ }
  diffLoaded = true;
}
function diffBadgeHtml(diff) {
  if (!diff) return "";
  return `<span class="badge diff-${esc(diff.level)}" title="难度分 ${diff.score}/100（语速 ${diff.wpm} 词/分 · 平均句长 ${diff.sentence_len} 词 · 长词占比 ${Math.round((diff.long_ratio || 0) * 100)}%）">难度 ${diff.score} · ${esc(diff.label)}</span>`;
}
const LEVEL_ORDER = ["zk", "gk", "cet4", "cet6", "tem4", "tem8", "advanced"];

function savedLevels() {
  try {
    const raw = JSON.parse(localStorage.getItem("lingua_levels") || "null");
    if (Array.isArray(raw)) {
      const ok = raw.filter((x) => LEVEL_ORDER.includes(x));
      if (ok.length) return ok;
    }
  } catch (e) { /* ignore */ }
  const single = localStorage.getItem("lingua_level") || "cet6";
  return LEVEL_ORDER.includes(single) ? [single] : ["cet6"];
}
// 用户是否明确保存过类别偏好（用于「默认等级」的说明文案：沿用上次 / 按本视频推荐）
function savedLevelsInfo() {
  try {
    const raw = JSON.parse(localStorage.getItem("lingua_levels") || "null");
    if (Array.isArray(raw)) {
      const ok = raw.filter((x) => LEVEL_ORDER.includes(x));
      if (ok.length) return { levels: ok, fromUser: true };
    }
  } catch (e) { /* ignore */ }
  try {
    const single = localStorage.getItem("lingua_level");
    if (single && LEVEL_ORDER.includes(single)) return { levels: [single], fromUser: true };
  } catch (e) { /* ignore */ }
  return { levels: [], fromUser: false };
}
const ROUND_LIMITS = [["12", "12 个"], ["20", "20 个"], ["30", "30 个"], ["50", "50 个"], ["all", "全部单词"]];
function savedRoundLimit() {
  try {
    const raw = String(localStorage.getItem("lingua_round_limit") || "12");
    return ROUND_LIMITS.some(([v]) => v === raw) ? raw : "12";
  } catch (e) { return "12"; }
}
// 沉浸模式下的词汇上下文：只高亮目标词，不把每个单词渲染成可点按钮（PM-P0-2）
function plainCtxHtml(text, term) {
  const raw = String(text || "");
  const t = String(term || "").trim();
  if (!t) return esc(raw);
  try {
    const re = new RegExp(`(${t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")})`, "gi");
    return raw.split(re).map((part, i) => (i % 2 ? `<mark class="ctx-mark">${esc(part)}</mark>` : esc(part))).join("");
  } catch (e) { return esc(raw); }
}
function sameLevelSet(a, b) {
  if (!a || !b || a.length !== b.length) return false;
  const set = new Set(a);
  return b.every((x) => set.has(x));
}

// Levels are mutually exclusive (差集): every word carries only its lowest level tag, so each word
// belongs to exactly one of 初中(zk) / 高中(gk) / 四级(cet4) / 六级(cet6) / 专四(tem4) / 专八(tem8) / 进阶(advanced).
function levelMatches(item, level) {
  const tags = item.cet_tags || [];
  if (item.item_type !== "word") return false;
  if (level === "advanced") return tags.some((t) => ADV_TAGS.includes(t));
  return LEVEL_ORDER.includes(level) && tags.includes(level);
}

export async function renderVideo(view, ctx, videoId, query = {}) {
  let stopped = false;
  let data = null;
  let pollTimer = null;
  const state = {
    selected: new Set(), vocabFilter: "all", subMode: "both", speed: 1, currentIdx: -1,
    followMode: (() => { try { return localStorage.getItem("lingua_follow_mode") === "video" ? "video" : "caption"; } catch (e) { return "caption"; } })(),
    // 句子交互模式（PM-P0-2）：默认 immersion（沉浸）= 句子纯文本 + 重点词高亮，不渲染逐词按钮；"word"（逐词）= 每个单词可点查词
    wordMode: (() => { try { return localStorage.getItem("lingua_word_mode") === "word" ? "word" : "immersive"; } catch (e) { return "immersive"; } })(),
    clipAudio: null, clipIdx: null, clipPool: new Map(), clipLoading: false, modalLevels: new Set(["cet6"]), modalSegment: null,
    modalLimit: savedRoundLimit(),
    starting: false, modalOpen: false, activeSegment: null, segLoopDone: false,
  };
  // 硬字幕（压进画面里的字幕）遮挡条：开关与高度跨页面记住
  const hardSub = {
    on: (() => { try { return localStorage.getItem("lingua_hardsub_mask") === "1"; } catch (e) { return false; } })(),
    h: (() => { try { const n = Number(localStorage.getItem("lingua_hardsub_h")); return Number.isFinite(n) && n >= 6 && n <= 40 ? n : 10; } catch (e) { return 10; } })(),
  };

  function registerCleanup() {
    ctx.onCleanup(() => {
      stopped = true;
      if (pollTimer) clearTimeout(pollTimer);
      if (state.clipAudio) { try { state.clipAudio.pause(); } catch (e) { /* noop */ } }
      const v = view.querySelector("#mainVideo");
      if (v) { try { v.pause(); } catch (e) { /* noop */ } }
    });
  }
  registerCleanup();
  // 登录用户的「类别 + 本轮词量」偏好保存在服务端，跨设备/浏览器保持一致（本地 localStorage 仅作缓存）。
  (async () => {
    try {
      const prefs = await get("/journey/prefs");
      if (!prefs) return;
      if (Array.isArray(prefs.levels) && prefs.levels.length) {
        const clean = prefs.levels.filter((x) => LEVEL_ORDER.includes(x));
        if (clean.length) {
          localStorage.setItem("lingua_levels", JSON.stringify(clean));
          localStorage.setItem("lingua_level", clean[0]);
        }
      }
      if (prefs.round_limit != null) {
        const rl = String(prefs.round_limit);
        if (ROUND_LIMITS.some(([v]) => v === rl)) {
          localStorage.setItem("lingua_round_limit", rl);
          if (!state.modalOpen) state.modalLimit = rl;
        }
      }
    } catch (e) { /* offline / old server: fall back to localStorage */ }
  })();
  const onWordbookAdded = (e) => {
    if (!data) return;
    const d = e.detail || {};
    const entry = d.entry || {};
    const keys = new Set([d.term_key, entry.lemma_key, d.term, d.lemma, entry.term].filter(Boolean).map((x) => String(x).toLowerCase()));
    const kind = d.item_type || entry.item_type || "word";
    const hit = (item) => item && (item.item_type || "word") === kind && (
      keys.has(String(item.term_key || "").toLowerCase())
      || keys.has(String(item.term || "").toLowerCase())
      || keys.has(String(item.lemma || "").toLowerCase())
    );
    for (const item of allItems()) if (hit(item)) item.in_wordbook = true;
    for (const s of data.sentences || []) for (const t of s.terms || []) if (hit(t)) t.in_wordbook = true;
    for (const s of data.sentences || []) {
      for (const p of (s.annotations && s.annotations.phrases) || []) {
        if (hit({ term: p.term, term_key: p.term_key || p.term, item_type: "phrase" })) p.in_wordbook = true;
      }
    }
    view.querySelectorAll("[data-phrase-add]").forEach((btn) => {
      const key = String(btn.dataset.phraseAdd || "").toLowerCase();
      if (keys.has(key)) {
        btn.classList.add("done");
        btn.disabled = true;
        btn.innerHTML = icon("check");
        btn.title = "已在单词本";
      }
    });
    renderVocabList();
    // update sentence term chips in place
    for (const s of data.sentences || []) {
      const card = view.querySelector(`.sentence-card[data-sidx="${s.idx}"]`);
      const termsWrap = card?.querySelector(".s-terms");
      if (termsWrap) termsWrap.innerHTML = (s.terms || []).map((t) => termChipHtml(t, { videoId })).join("");
    }
  };
  window.addEventListener("lingua:wordbook-added", onWordbookAdded);
  ctx.onCleanup(() => window.removeEventListener("lingua:wordbook-added", onWordbookAdded));

  view.innerHTML = `<div class="page-enter"><div class="skeleton" style="height:34px;width:46%;margin-bottom:14px"></div><div class="skeleton" style="height:18px;width:30%;margin-bottom:26px"></div><div class="detail-grid"><div class="skeleton" style="height:480px;border-radius:22px"></div><div class="skeleton" style="height:520px;border-radius:22px"></div></div></div>`;

  async function load(resetSegment = true) {
    try {
      data = await get(`/videos/${videoId}`);
      if (resetSegment) state.activeSegment = null;
      await ensureDiffLoaded();
    } catch (err) {
      view.innerHTML = `<div class="empty" style="margin-top:40px"><span style="display:contents;color:var(--muted-2)">${icon("alert")}</span><strong>课程加载失败</strong><div>${esc(err.message || "视频不存在或已删除")}</div><a class="btn soft" href="#/home">返回视频库</a></div>`;
      hydrate(view);
      return;
    }
    if (stopped) return;
    if (state.activeSegment !== null) {
      const seg = (data.segments || []).find((x) => x.index === state.activeSegment);
      if (!seg) state.activeSegment = null;
    }
    render();
  }

  function schedulePoll() {
    if (pollTimer) { clearTimeout(pollTimer); pollTimer = null; }
    if (stopped) return;
    const v = data?.video;
    if (!v || !["queued", "processing"].includes(v.status)) return;
    pollTimer = setTimeout(async () => {
      if (stopped) return;
      try {
        const fresh = await get(`/videos/${videoId}`);
        if (stopped) return;
        data = fresh;
        render();
      } catch (e) { schedulePoll(); }
    }, 1500);
  }

  function renderProcessing() {
    const v = data.video;
    const steps = [
      [4, "准备视频源 / 下载链接"], [14, "转码并生成封面"], [24, "解析字幕或本地 Whisper 听写"],
      [38, "翻译逐句字幕"], [48, "逐句切片视频"], [72, "定位四六级 / 专四专八重点词汇与短语"], [84, "生成单词语音"], [100, "完成"],
    ];
    let ai = steps.findIndex((s) => s[0] > (v.progress || 0));
    if (ai < 0) ai = steps.length - 1;
    view.innerHTML = `
      <div class="page-enter" style="max-width:760px;margin:20px auto 0">
        <a class="link" href="#/home" style="margin-bottom:16px;display:inline-flex">${icon("arrowLeft")} 返回视频库</a>
        <div class="card process-panel">
          <span class="eyebrow">${icon("sparkles")} GENERATING</span>
          <h1 style="font-size:26px;letter-spacing:-.4px;margin:8px 0 4px">${esc(v.title)}</h1>
          <p class="muted small" style="margin:0 0 16px">${esc(v.mode_label || "精听课程")} · 正在后台生成，页面会自动刷新。</p>
          <div class="progress-lg"><span style="width:${Math.max(3, v.progress || 0)}%"></span></div>
          <div class="row between small muted" style="margin:8px 0 14px"><span>${esc(v.stage || "排队中")}</span><span>${v.progress || 0}%</span></div>
          <div class="process-steps">
            ${steps.map(([at, label], i) => `<div class="pstep ${i < ai ? "done" : ""} ${i === ai ? "active" : ""}"><span class="ps-dot">${i < ai ? icon("check") : i + 1}</span><span>${esc(label)}</span></div>`).join("")}
          </div>
          <div class="notice-box">${icon("info")}<div>可以离开本页，处理完成后课程会出现在视频库里。若处理失败，这里会显示失败原因与重试按钮。</div></div>
        </div>
      </div>`;
    hydrate(view);
    schedulePoll();
  }

  function renderFailed() {
    const v = data.video;
    view.innerHTML = `
      <div class="page-enter" style="max-width:680px;margin:24px auto 0">
        <a class="link" href="#/home" style="margin-bottom:16px;display:inline-flex">${icon("arrowLeft")} 返回视频库</a>
        <div class="card process-panel">
          <span class="eyebrow" style="color:var(--danger)">${icon("alert")} FAILED</span>
          <h1 style="font-size:25px;letter-spacing:-.4px;margin:8px 0 6px">${esc(v.title)}</h1>
          <div class="error-box" style="margin:10px 0 18px">${icon("alert")}<div><strong>生成失败：</strong>${esc(v.error || "处理视频时出错")}${v.error_stage === "download" ? "<br/>提示：需要登录 Cookie 的链接可配置 <code>YT_DLP_COOKIES_FILE</code>，或改用「上传本地视频」。" : ""}</div></div>
          <div class="row wrap">
            <button class="btn" id="retryVideo" type="button">${icon("refresh")} 重试生成</button>
            <a class="btn outline" href="#/upload">重新上传</a>
            <button class="btn danger" id="deleteVideo" type="button">${icon("trash")} 删除记录</button>
          </div>
        </div>
      </div>`;
    hydrate(view);
    view.querySelector("#retryVideo").addEventListener("click", async () => {
      const btn = view.querySelector("#retryVideo"); btn.disabled = true; btn.innerHTML = `<span class="spinner light"></span> 重试中…`;
      try { await post(`/videos/${videoId}/retry`, {}); await load(); }
      catch (err) { toast(err.message || "重试失败", "err"); btn.disabled = false; btn.innerHTML = `${icon("refresh")} 重试生成`; }
    });
    view.querySelector("#deleteVideo").addEventListener("click", deleteCurrentVideo);
  }

  async function deleteCurrentVideo() {
    const ok = await confirmDialog({ title: "删除这节精听课？", message: "视频、逐句切片、词汇与学习进度会一并删除，单词本里已收藏的词会保留。此操作不可恢复。", confirmText: "删除", danger: true });
    if (!ok) return;
    try { await del(`/videos/${videoId}`); toast("已删除课程"); ctx.navigate("#/home"); ctx.refreshStats(); }
    catch (err) { toast(err.message || "删除失败", "err"); }
  }

  function allItems() { return [...(data.words || []), ...(data.phrases || [])]; }
  function itemById(id) { return allItems().find((w) => w.id === Number(id)); }

  function filterCounts() {
    const items = allItems();
    return {
      all: items.length,
      zk: levelCounts("zk"),
      gk: levelCounts("gk"),
      cet4: levelCounts("cet4"),
      cet6: levelCounts("cet6"),
      tem4: levelCounts("tem4"),
      tem8: levelCounts("tem8"),
      advanced: levelCounts("advanced"),
      phrase: (data.phrases || []).length,
    };
  }
  function filteredVocab() {
    const f = state.vocabFilter;
    if (f === "phrase") return data.phrases || [];
    if (f === "all") return allItems();
    return (data.words || []).filter((w) => levelMatches(w, f));
  }

  function currentSeg() {
    if (state.activeSegment === null) return null;
    return (data.segments || []).find((x) => x.index === state.activeSegment) || null;
  }
  function segmentSentenceList() {
    const all = data.sentences || [];
    const seg = currentSeg();
    if (!seg) return all;
    return all.filter((s) => s.start_ms >= seg.start_ms - 200 && s.start_ms < seg.end_ms - 120);
  }
  function applySegmentView({ seek = false } = {}) {
    const seg = currentSeg();
    const visible = new Set(segmentSentenceList().map((s) => s.idx));
    view.querySelectorAll(".sentence-card").forEach((card) => {
      card.style.display = visible.has(Number(card.dataset.sidx)) ? "" : "none";
    });
    view.querySelectorAll(".seg-btn").forEach((b) => {
      const active = b.dataset.seg === "all" ? state.activeSegment === null : Number(b.dataset.seg) === state.activeSegment;
      b.classList.toggle("active", active);
    });
    const badge = view.querySelector("#sentCountBadge");
    if (badge) badge.textContent = `${visible.size} 句${seg ? ` / 全片 ${(data.sentences || []).length} 句` : ""}`;
    const notice = view.querySelector("#segNotice");
    if (notice) {
      notice.innerHTML = seg
        ? `${icon("info")}<div>正在看 <strong>${esc(seg.label)}</strong>（${esc(seg.range_label)}）：播放到本段结尾会自动暂停，逐句列表只显示本段；想只精听这一段，可在「开始精听之旅」弹窗里选择「${esc(seg.label)}」。</div>`
        : "";
    }
    if (seek && seg) {
      const video = view.querySelector("#mainVideo");
      if (video) {
        stopClip();
        video.currentTime = Math.max(0, seg.start_ms / 1000);
        state.currentIdx = -1;
        updateCaption();
      }
    }
  }

  function render() {
    const v = data.video;
    if (v.status === "queued" || v.status === "processing") { renderProcessing(); return; }
    if (v.status === "failed") { renderFailed(); return; }
    state.currentIdx = -1;
    ctx.setCrumb(`<span>视频库</span><span>/</span><strong>${esc(v.title)}</strong>`);
    document.title = `${v.title} · LINGUA 精听工坊`;
    const sentences = data.sentences || [];
    const segments = data.segments || [];
    const displaySentences = segmentSentenceList();
    const active = data.active_session;
    const counts = filterCounts();
    const sync = v.subtitle_sync || {};
    const syncShift = Number(sync.zh_shift_ms || 0);
    const syncScale = Number(sync.zh_scale || 1);
    const syncAdjusted = Math.abs(syncShift) >= 80 || Math.abs(syncScale - 1) > 0.004;
    const subtitleNote = v.subtitle_note
      ? `<div class="notice-box" style="margin-bottom:14px">${icon("info")}<div>${esc(v.subtitle_note)}</div></div>`
      : "";
    const syncNote = syncAdjusted
      ? `<div class="notice-box" style="margin-bottom:14px">${icon("info")}<div>检测到中文字幕与英文字幕时间轴不一致，已自动对齐：${Math.abs(syncShift) >= 80 ? `整体偏移 ${(Math.abs(syncShift) / 1000).toFixed(2)} 秒（${syncShift > 0 ? "中文字幕更晚" : "中文字幕更早"}）` : ""}${Math.abs(syncShift) >= 80 && Math.abs(syncScale - 1) > 0.004 ? " · " : ""}${Math.abs(syncScale - 1) > 0.004 ? `时间轴缩放 ×${syncScale.toFixed(3)}` : ""}${sync.zh_matched_sentences != null ? ` · 已对齐 ${sync.zh_matched_sentences} 句` : ""}</div></div>`
      : "";
    view.innerHTML = `
      <div class="page-enter">
        <div id="seriesBar"></div>
        <div class="detail-top">
          <div class="detail-title">
            <a class="link" href="#/home" style="margin-bottom:4px;display:inline-flex">${icon("arrowLeft")} 视频库</a>
            <h1>${esc(v.title)}</h1>
            <div class="detail-meta">
              <span class="badge ${v.input_mode === "none" ? "advanced" : "cet4"}">${esc(v.mode_label || "精听课程")}</span>
              ${diffBadgeHtml(DIFF_ITEMS[v.id])}
              <span class="badge">${esc(v.badges?.subtitle || "")}</span>
              <span class="badge">${esc(v.badges?.translation || "")}</span>
              <span>${icon("clock")} ${fmtDuration(v.duration_ms)}</span>
              <span>${icon("list")} ${v.sentences_count} 句</span>
              <span>${icon("sparkles")} ${v.words_count} 词 · ${v.phrases_count} 短语</span>
              ${v.source_name ? `<span>· ${esc(v.source_name)}</span>` : ""}
              ${v.asr_provider === "yt-dlp subtitles" ? "" : v.asr_provider ? `<span class="badge lime">${esc(v.asr_provider)} 听写</span>` : ""}
            </div>
          </div>
          <div class="detail-actions">
            ${active
              ? `<a class="btn lg" href="#/journey/${esc(active.id)}">${icon("play")} 继续精听 · ${esc(STAGE_LABEL[active.stage] || "")}${active.total_words ? `（${active.total_words} 词）` : ""}</a><button class="btn soft lg" id="pickLevelBtn" type="button">切换等级 / 词量</button>`
              : `<button class="btn lg" id="startJourneyBtn" type="button">${icon("headphones")} 开始精听之旅</button>`}
            <button class="icon-btn" id="deleteVideoBtn" type="button" title="删除课程" aria-label="删除课程">${icon("trash")}</button>
          </div>
        </div>

        <div class="detail-grid">
          <div>
            <div class="card player-card">
              <div class="video-shell">
                <video id="mainVideo" controls playsinline preload="metadata" ${v.thumbnail_url ? `poster="${esc(withMediaToken(v.thumbnail_url))}"` : ""}>
                  <source src="${esc(withMediaToken(v.video_url || ""))}" type="video/mp4" />
                </video>
                <div class="hardsub-mask ${hardSub.on ? "show" : ""}" id="hardSubMask" style="--hs-h:${hardSub.h}%" aria-hidden="true"></div>
              </div>
              <div class="video-caption">
                <div class="cap-text" id="capText">
                  <div class="cap-en" style="color:var(--muted);font-family:var(--font-ui);font-size:13.5px">点击播放视频，或点击下方任意句子从该句开始听。</div>
                </div>
                <button class="btn sm soft" id="replaySentenceBtn" type="button" style="flex:none">${icon("rotate")} 重听本句</button>
              </div>
              <div class="video-tools">
                <div class="tool-group" id="subModes">
                  <span class="tool-label">字幕</span>
                  <button class="sub-btn active" type="button" data-sub="both">中英</button>
                  <button class="sub-btn" type="button" data-sub="en">仅英文</button>
                  <button class="sub-btn" type="button" data-sub="zh">仅中文</button>
                  <button class="sub-btn" type="button" data-sub="off">关闭</button>
                </div>
                <div class="tool-group" id="wordModes" role="group" aria-label="句子交互模式">
                  <span class="tool-label">句子</span>
                  <button class="sub-btn ${state.wordMode === "immersive" ? "active" : ""}" type="button" data-wordmode="immersive" title="沉浸模式：句子只保留高亮与句子级播放，不显示逐词按钮，减少误触">沉浸</button>
                  <button class="sub-btn ${state.wordMode === "word" ? "active" : ""}" type="button" data-wordmode="word" title="逐词模式：每个单词都能点击查词、看音标、加单词本">逐词</button>
                </div>
                <div class="tool-group" id="hardSubTools" title="有些视频的中英字幕直接压进了画面（硬字幕），关闭字幕也去不掉。开启后会在画面底部盖一条模糊遮挡，只听不看。">
                  <span class="tool-label">硬字幕</span>
                  <button class="sub-btn ${hardSub.on ? "active" : ""}" id="hardMaskToggle" type="button">遮挡字幕条</button>
                  <input type="range" id="hardMaskRange" min="6" max="40" step="1" value="${hardSub.h}" aria-label="遮挡高度（画面高度百分比）" style="width:58px" />
                </div>
                <div class="tool-group" id="speeds">
                  <span class="tool-label">倍速</span>
                  <button class="speed-btn" type="button" data-speed="0.75">0.75×</button>
                  <button class="speed-btn active" type="button" data-speed="1">1.0×</button>
                  <button class="speed-btn" type="button" data-speed="1.25">1.25×</button>
                </div>
              </div>
            </div>

            ${segments.length ? `<div class="card seg-card" id="segBar">
              <div class="seg-head">
                <div><strong>${icon("layers")} 分段观看</strong><span class="small muted">这段视频超过 5 分钟，已切成 ${segments.length} 个 2–5 分钟的片段。点选片段后播放器只播这一段，逐句列表也只看本段。</span></div>
              </div>
              <div class="seg-buttons">
                <button type="button" class="seg-btn ${state.activeSegment === null ? "active" : ""}" data-seg="all"><b>全片</b><span>${fmtDuration(v.duration_ms)}</span><em>${sentences.length} 句</em></button>
                ${segments.map((sg) => `<button type="button" class="seg-btn ${state.activeSegment === sg.index ? "active" : ""}" data-seg="${sg.index}"><b>${esc(sg.label)}</b><span>${esc(sg.range_label)}</span><em>${sg.sentence_count} 句</em></button>`).join("")}
              </div>
              <div class="seg-notice" id="segNotice"></div>
            </div>` : ""}

            <div class="section-head" style="margin-top:24px">
              <div><h2>${icon("list")} 逐句切片 <span class="badge" id="sentCountBadge">${displaySentences.length} 句${currentSeg() ? ` / 全片 ${sentences.length} 句` : ""}</span></h2><p>每个句子都已切成独立小视频，点击句子可在主播放器定位，点击 ▶ 直接播放切片。字幕按钮同时控制下方句子；列表可选择「跟随字幕」（不跳动）或「跟随视频」（自动滚动到当前句）。</p></div>
              <div class="sentence-head-tools">
                <div class="tool-group" id="followModes" role="group" aria-label="句子列表跟随方式">
                  <span class="tool-label">列表</span>
                  <button type="button" class="sub-btn ${state.followMode === "caption" ? "active" : ""}" data-follow="caption" title="跟随字幕：播放时句子列表不自动跳动，点哪句听哪句">跟随字幕</button>
                  <button type="button" class="sub-btn ${state.followMode === "video" ? "active" : ""}" data-follow="video" title="跟随视频：播放时句子列表自动高亮并滚动到当前句">跟随视频</button>
                </div>
                <span class="small muted">${icon("headphones")} 共 ${fmtDuration(v.duration_ms)}</span>
              </div>
            </div>
            ${data.gloss_count ? `<div class="gloss-notice" id="glossNotice">
              ${icon("info")}<div class="grow">有 <strong>${data.gloss_count}</strong> 句在生成时没有拿到完整机器翻译，目前只显示「离线关键词」。可以重新尝试翻译（配置大模型后效果最好）。</div>
              <button class="btn sm soft" id="retranslateBtn" type="button">${icon("refresh")} 重新翻译 ${data.gloss_count} 句</button>
            </div>` : ""}
            ${subtitleNote}
            ${syncNote}
            <div class="sentence-list" id="sentenceList">
              ${displaySentences.map((s) => sentenceCardHtml(s)).join("")}
            </div>
          </div>

          <aside class="card vocab-panel" id="vocabPanel">
            <div class="vocab-head">
              <h3>${icon("sparkles")} 重点词汇与短语</h3>
              <p>勾选本视频的初中 / 高中 / 四级 / 六级 / 专四 / 专八 / 进阶词或短语，加入单词本并录下你的发音。</p>
            </div>
            <div class="vocab-tabs" id="vocabTabs">
              <button type="button" data-vfilter="all" class="${state.vocabFilter === "all" ? "active" : ""}">全部 ${counts.all}</button>
              <button type="button" data-vfilter="zk" class="${state.vocabFilter === "zk" ? "active" : ""}">初中 ${counts.zk}</button>
              <button type="button" data-vfilter="gk" class="${state.vocabFilter === "gk" ? "active" : ""}">高中 ${counts.gk}</button>
              <button type="button" data-vfilter="cet4" class="${state.vocabFilter === "cet4" ? "active" : ""}">四级 ${counts.cet4}</button>
              <button type="button" data-vfilter="cet6" class="${state.vocabFilter === "cet6" ? "active" : ""}">六级 ${counts.cet6}</button>
              <button type="button" data-vfilter="tem4" class="${state.vocabFilter === "tem4" ? "active" : ""}">专四 ${counts.tem4}</button>
              <button type="button" data-vfilter="tem8" class="${state.vocabFilter === "tem8" ? "active" : ""}">专八 ${counts.tem8}</button>
              <button type="button" data-vfilter="advanced" class="${state.vocabFilter === "advanced" ? "active" : ""}">进阶 ${counts.advanced}</button>
              <button type="button" data-vfilter="phrase" class="${state.vocabFilter === "phrase" ? "active" : ""}">短语 ${counts.phrase}</button>
            </div>
            <div class="vocab-list" id="vocabList"></div>
            <div class="vocab-foot">
              <div class="sel-info" id="selInfo">勾选单词后加入单词本</div>
              <button class="btn sm" id="addSelectedBtn" type="button" disabled>${icon("bookmark")} 加入单词本</button>
            </div>
          </aside>
        </div>
      </div>`;

    hydrate(view);
    renderVocabList();
    bindPlayer();
    bindSentences();
    bindVocabPanel();
    loadSeriesBar(v);
    view.querySelectorAll(".seg-btn").forEach((btn) => btn.addEventListener("click", () => {
      state.activeSegment = btn.dataset.seg === "all" ? null : Number(btn.dataset.seg);
      applySegmentView({ seek: true });
    }));
    applySegmentView({ seek: false });
    view.querySelectorAll("[data-follow]").forEach((btn) => btn.addEventListener("click", () => {
      state.followMode = btn.dataset.follow === "video" ? "video" : "caption";
      try { localStorage.setItem("lingua_follow_mode", state.followMode); } catch (e) { /* noop */ }
      view.querySelectorAll("[data-follow]").forEach((b) => b.classList.toggle("active", b === btn));
      toast(state.followMode === "video" ? "跟随视频：播放时句子列表会自动滚动到当前句" : "跟随字幕：播放时句子列表不再跳动，点击句子可定位播放");
    }));
    const retranslateBtn = view.querySelector("#retranslateBtn");
    if (retranslateBtn) retranslateBtn.addEventListener("click", async () => {
      retranslateBtn.disabled = true;
      retranslateBtn.innerHTML = `<span class="spinner"></span> 翻译中…`;
      try {
        const resp = await post(`/videos/${videoId}/retranslate`, {});
        if (resp.updated) toast(`已重新翻译 ${resp.updated} 句${resp.remaining ? `，仍有 ${resp.remaining} 句只有离线关键词` : ""}`);
        else toast(resp.remaining ? "翻译服务暂时不可用，仍显示离线关键词；稍后可以再试" : "没有需要重新翻译的句子");
        await load();
      } catch (err) {
        toast(err.message || "重新翻译失败", "err");
        retranslateBtn.disabled = false;
        retranslateBtn.innerHTML = `${icon("refresh")} 重试翻译`;
      }
    });
    const startBtn = view.querySelector("#startJourneyBtn");
    if (startBtn) startBtn.addEventListener("click", () => openLevelModal(savedLevels()));
    const pickBtn = view.querySelector("#pickLevelBtn");
    if (pickBtn) pickBtn.addEventListener("click", () => openLevelModal(levelsOfSession(active).length ? levelsOfSession(active) : savedLevels()));
    view.querySelector("#deleteVideoBtn").addEventListener("click", deleteCurrentVideo);
    if (query.start === "1" && !active) {
      query.start = "";
      openLevelModal(savedLevels());
    }
  }

  function sentenceCardHtml(s) {
    const mode = state.subMode || "both";
    const imm = state.wordMode !== "word";
    const showEn = mode === "both" || mode === "en";
    const showZh = mode === "both" || mode === "zh";
    const content = mode === "off"
      ? `<div class="s-sub-off">${icon("eyeOff")} 字幕已关闭 · 只保留声音与时间轴，点击本句可从该句播放</div>`
      : `${showEn ? `<div class="s-en" lang="en">${annotatedEnglishHtml(s, { videoId, withTools: !imm, wordMode: !imm })}</div>` : ""}${showZh ? zhLineHtml(s, { videoId, wordMode: !imm }) : ""}${showEn && !imm && (s.terms || []).length ? `<div class="s-terms">${s.terms.map((t) => termChipHtml(t, { videoId })).join("")}</div>` : ""}`;
    return `<div class="sentence-card ${imm ? "mode-immersive" : "mode-word"}" data-sidx="${s.idx}">
      <div class="s-idx">${String(s.idx + 1).padStart(2, "0")}</div>
      <div>
        <div class="s-head">
          <span class="s-time">${fmtTime(s.start_ms)} – ${fmtTime(s.end_ms)}</span>
          <span class="s-clip-tag">${s.clip_url ? "切片 " + fmtDuration(s.end_ms - s.start_ms, true) : "整片定位"}</span>
          <div class="s-actions">
            <button class="s-action" type="button" data-clip="${s.idx}" title="播放本句切片" aria-label="播放本句切片">${icon("play")}</button>
            ${s.clip_url ? `<a class="s-action" href="${esc(withMediaToken(s.clip_url))}" download title="下载切片" aria-label="下载切片" data-nostop="1">${icon("download")}</a>` : ""}
            <button class="s-action" type="button" data-seek="${s.idx}" title="在主播放器中定位" aria-label="在主播放器中定位">${icon("film")}</button>
          </div>
        </div>
        ${content}
      </div>
    </div>`;
  }
  function refreshSentenceView() {
    const listEl = view.querySelector("#sentenceList");
    if (!listEl) return;
    listEl.innerHTML = segmentSentenceList().map(sentenceCardHtml).join("");
    applySegmentView({ seek: false });
    if (state.currentIdx >= 0) {
      const cur = view.querySelector(`.sentence-card[data-sidx="${state.currentIdx}"]`);
      if (cur) cur.classList.add("current");
    }
    updateCaption();
  }

  /* ---------- player ---------- */
  function currentSentenceAt(timeMs) {
    const sentences = data.sentences || [];
    let found = null;
    for (const s of sentences) {
      if (timeMs >= s.start_ms - 80 && timeMs <= s.end_ms + 260) { found = s; break; }
    }
    return found;
  }
  function updateCaption() {
    const video = view.querySelector("#mainVideo");
    const cap = view.querySelector("#capText");
    if (!video || !cap) return;
    const t = video.currentTime * 1000;
    const s = currentSentenceAt(t);
    if (!s) {
      const idx = state.currentIdx;
      if (idx >= 0 && t - (data.sentences[idx]?.end_ms || 0) < 1800) return; // keep last caption briefly
      cap.innerHTML = `<div class="cap-en" style="color:var(--muted);font-family:var(--font-ui);font-size:13.5px">${state.subMode === "off" ? "字幕已关闭 · 专注听声音" : "点击播放视频，或点击下方任意句子从该句开始听。"}</div>`;
      return;
    }
    setCurrentSentence(s.idx);
    let html = "";
    const wordModeCap = state.wordMode === "word";
    if (state.subMode === "both" || state.subMode === "en") html += `<div class="cap-en" lang="en">${annotatedEnglishHtml(s, { videoId, withTools: false, wordMode: wordModeCap })}</div>`;
    if (state.subMode === "both" || state.subMode === "zh") {
      const zh = s.text_zh || "";
      const gloss = zh.startsWith("离线关键词：") || zh.startsWith("（离线直译）") || s.zh_source === "lexicon";
      html += `<div class="cap-zh ${gloss ? "is-gloss" : ""}">${zhLineHtml(s, { videoId, inline: true, wordMode: wordModeCap })}</div>`;
    }
    if (state.subMode === "off") html = `<div class="cap-en" style="color:var(--muted);font-family:var(--font-ui);font-size:13.5px">字幕已关闭 · 专注听声音（当前 ${fmtTime(s.start_ms)}）</div>`;
    cap.innerHTML = html || `<div class="cap-en" style="color:var(--muted);font-family:var(--font-ui);font-size:13.5px">字幕已关闭 · 专注听声音</div>`;
  }
  function setCurrentSentence(idx) {
    if (state.currentIdx === idx) return;
    state.currentIdx = idx;
    view.querySelectorAll(".sentence-card").forEach((el) => el.classList.toggle("current", Number(el.dataset.sidx) === idx));
    const cur = view.querySelector(`.sentence-card[data-sidx="${idx}"]`);
    const video = view.querySelector("#mainVideo");
    if (cur && video && !video.paused && state.followMode === "video") cur.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }
  function seekToSentence(idx, autoplay = true) {
    const s = data.sentences[idx];
    const video = view.querySelector("#mainVideo");
    if (!s || !video) return;
    stopClip();
    let target = Math.max(0, s.start_ms / 1000);
    const seg = currentSeg();
    if (seg) target = Math.max(seg.start_ms / 1000, Math.min(target, Math.max(0, seg.end_ms / 1000 - 0.2)));
    video.currentTime = target;
    state.currentIdx = -1;
    updateCaption();
    if (autoplay) video.play().catch(() => {});
  }
  function enforceSegmentBound(video) {
    const seg = currentSeg();
    if (!seg || !video || video.paused) return;
    const tMs = (video.currentTime || 0) * 1000;
    if (tMs >= seg.end_ms - 70) {
      try { video.pause(); } catch (e) { /* noop */ }
      if (tMs > seg.end_ms + 600) {
        try { video.currentTime = Math.max(seg.start_ms, seg.end_ms - 500) / 1000; } catch (e) { /* noop */ }
      }
    }
  }
  async function loadSeriesBar(v) {
    const bar = view.querySelector("#seriesBar");
    if (!bar || !v.series_id) return;
    try {
      const resp = await get("/videos");
      const eps = (resp.items || [])
        .filter((x) => x.series_id === v.series_id && x.status === "ready")
        .sort((a, b) => (a.series_order ?? 9999) - (b.series_order ?? 9999));
      const idx = eps.findIndex((x) => x.id === v.id);
      const prev = idx > 0 ? eps[idx - 1] : null;
      const next = idx >= 0 && idx < eps.length - 1 ? eps[idx + 1] : null;
      const order = v.series_order ?? (idx + 1);
      const sid = encodeURIComponent(v.series_id);
      bar.innerHTML = `<div class="series-bar">
        <a class="series-bar-title" href="#/series/${sid}">${icon("layers")} <span>${esc(v.series_title || "系列课程")}</span> <small>第 ${order} / ${eps.length} 集</small></a>
        <div class="series-bar-nav">
          ${prev ? `<a class="btn sm outline" href="#/video/${esc(prev.id)}">${icon("arrowLeft")} 上一集</a>` : `<span class="btn sm outline" style="opacity:.4;pointer-events:none">${icon("arrowLeft")} 上一集</span>`}
          <a class="btn sm soft" href="#/series/${sid}">系列目录</a>
          ${next ? `<a class="btn sm" href="#/video/${esc(next.id)}">下一集 ${icon("arrowRight")}</a>` : `<span class="btn sm soft" style="opacity:.5;pointer-events:none">已是最后一集</span>`}
        </div>
      </div>`;
      hydrate(bar);
    } catch (e) { /* noop */ }
  }

  function bindPlayer() {
    const video = view.querySelector("#mainVideo");
    if (!video) return;
    video.playbackRate = state.speed;
    let raf = null;
    const tick = () => {
      if (stopped) return;
      updateCaption();
      enforceSegmentBound(video);
      if (!video.paused) raf = requestAnimationFrame(tick);
    };
    video.addEventListener("play", () => { tick(); });
    video.addEventListener("timeupdate", () => { enforceSegmentBound(video); updateCaption(); });
    video.addEventListener("seeking", () => updateCaption());
    video.addEventListener("pause", () => { if (raf) cancelAnimationFrame(raf); });
    view.querySelectorAll("[data-sub]").forEach((btn) => btn.addEventListener("click", () => {
      state.subMode = btn.dataset.sub;
      view.querySelectorAll("[data-sub]").forEach((b) => b.classList.toggle("active", b === btn));
      refreshSentenceView();
    }));
    view.querySelectorAll("[data-wordmode]").forEach((btn) => btn.addEventListener("click", () => {
      state.wordMode = btn.dataset.wordmode === "word" ? "word" : "immersive";
      try { localStorage.setItem("lingua_word_mode", state.wordMode); } catch (e) { /* noop */ }
      view.querySelectorAll("[data-wordmode]").forEach((b) => b.classList.toggle("active", b === btn));
      refreshSentenceView();
      renderVocabList();
      toast(state.wordMode === "word" ? "已切换逐词模式：每个单词都可点击查词" : "已切换沉浸模式：句子只保留高亮与句子级播放");
    }));
    const hardMaskEl = view.querySelector("#hardSubMask");
    const hardMaskBtn = view.querySelector("#hardMaskToggle");
    const hardMaskRange = view.querySelector("#hardMaskRange");
    const applyHardSub = () => {
      if (hardMaskEl) {
        hardMaskEl.classList.toggle("show", hardSub.on);
        hardMaskEl.style.setProperty("--hs-h", `${hardSub.h}%`);
      }
      if (hardMaskBtn) hardMaskBtn.classList.toggle("active", hardSub.on);
      if (hardMaskRange) { hardMaskRange.value = String(hardSub.h); hardMaskRange.title = `遮挡高度：${hardSub.h}%（画面高度的百分比）`; }
      try {
        localStorage.setItem("lingua_hardsub_mask", hardSub.on ? "1" : "0");
        localStorage.setItem("lingua_hardsub_h", String(hardSub.h));
      } catch (e) { /* noop */ }
    };
    if (hardMaskBtn) hardMaskBtn.addEventListener("click", () => { hardSub.on = !hardSub.on; applyHardSub(); });
    if (hardMaskRange) hardMaskRange.addEventListener("input", () => {
      hardSub.h = Math.max(6, Math.min(40, Number(hardMaskRange.value) || 10));
      applyHardSub();
    });
    applyHardSub();
    view.querySelectorAll("[data-speed]").forEach((btn) => btn.addEventListener("click", () => {
      state.speed = Number(btn.dataset.speed);
      video.playbackRate = state.speed;
      view.querySelectorAll("[data-speed]").forEach((b) => b.classList.toggle("active", b === btn));
    }));
    view.querySelector("#replaySentenceBtn").addEventListener("click", () => {
      if (state.currentIdx >= 0) seekToSentence(state.currentIdx, true);
      else { video.currentTime = 0; video.play().catch(() => {}); }
    });
  }
  async function addPhraseFromCard(btn) {
    if (!btn || btn.disabled) return;
    const term = (btn.dataset.phraseAdd || "").trim();
    if (!term) return;
    const sidx = Number(btn.dataset.sidx);
    const s = (data.sentences || [])[sidx];
    const old = btn.innerHTML;
    btn.disabled = true;
    try {
      const resp = await post("/wordbook", {
        term,
        item_type: "phrase",
        ipa: btn.dataset.phraseIpa || "",
        meaning_zh: btn.dataset.phraseZh || "",
        contexts: s ? [{ text_en: s.text_en, text_zh: s.text_zh || "" }] : [],
        source_video_id: videoId || null,
      });
      btn.classList.add("done");
      btn.innerHTML = icon("check");
      btn.title = "已在单词本";
      const entry = resp.entry || {};
      for (const st of data.sentences || []) {
        for (const p of ((st.annotations && st.annotations.phrases) || [])) {
          if ((p.term || "").toLowerCase() === term.toLowerCase()) p.in_wordbook = true;
        }
      }
      window.dispatchEvent(new CustomEvent("lingua:wordbook-added", {
        detail: {
          term: entry.term || term,
          lemma: entry.lemma || "",
          term_key: entry.lemma_key || term.toLowerCase(),
          item_type: "phrase",
          entry,
          added: resp.added,
          existing: resp.existing,
        },
      }));
      toast(resp.added ? `已加入单词本：${entry.term || term}` : `单词本里已有：${entry.term || term}`);
    } catch (err) {
      btn.disabled = false;
      btn.innerHTML = old;
      toast(err.message || "加入单词本失败", "err");
    }
  }
  function bindSentences() {
    const list = view.querySelector("#sentenceList");
    list.addEventListener("click", (e) => {
      if (e.target.closest("[data-play-term]")) return;
      const phraseBtn = e.target.closest("[data-phrase-add]");
      if (phraseBtn) { e.stopPropagation(); addPhraseFromCard(phraseBtn); return; }
      if (e.target.closest("[data-word-card]")) return;
      const clipBtn = e.target.closest("[data-clip]");
      if (clipBtn) { e.stopPropagation(); toggleClip(Number(clipBtn.dataset.clip)); return; }
      const seekBtn = e.target.closest("[data-seek]");
      if (seekBtn) { e.stopPropagation(); seekToSentence(Number(seekBtn.dataset.seek), true); return; }
      if (e.target.closest("[data-nostop]")) return;
      const card = e.target.closest(".sentence-card");
      if (card) seekToSentence(Number(card.dataset.sidx), true);
    });
  }
  function stopClip() {
    if (state.clipAudio) { try { state.clipAudio.pause(); } catch (e) { /* noop */ } }
    if (state.clipIdx !== null) {
      const btn = view.querySelector(`[data-clip="${state.clipIdx}"]`);
      if (btn) btn.innerHTML = icon("play");
    }
    state.clipAudio = null;
    state.clipIdx = null;
  }
  // 切片播放器池：同一个切片复用同一个 Audio 元素（避免每次点击都 new Audio 重新建连、重新解码），
  // 并优先使用音频专用切片 clips_audio/*.m4a（约为 mp4 的 1/5~1/8，慢网络下秒开）。
  function clipSource(s) {
    if (!s) return null;
    return withMediaToken(s.clip_audio_url || s.clip_url || null);
  }
  function getClipAudio(idx) {
    const cached = state.clipPool.get(idx);
    if (cached) return cached;
    const s = data.sentences[idx];
    const src = clipSource(s);
    if (!src) return null;
    const audio = new Audio();
    audio.preload = "auto";
    audio.src = src;
    const entry = { audio, usingFallback: !s.clip_audio_url };
    audio.addEventListener("ended", () => { if (state.clipIdx === idx) stopClip(); });
    audio.addEventListener("error", () => {
      // 纯音频切片缺失时回退到 mp4 切片（只回退一次）
      if (!entry.usingFallback && s && s.clip_url) {
        entry.usingFallback = true;
        try {
          audio.src = withMediaToken(s.clip_url);
          audio.load();
          if (state.clipIdx === idx) audio.play().catch(() => {});
        } catch (e) { /* noop */ }
        return;
      }
      if (state.clipIdx === idx) { stopClip(); seekToSentence(idx, true); }
    });
    state.clipPool.set(idx, entry);
    return entry;
  }
  function prefetchClip(idx) {
    if (idx < 0 || idx >= (data.sentences || []).length) return;
    getClipAudio(idx);
  }
  function pruneClipPool(center) {
    for (const key of [...state.clipPool.keys()]) {
      if (Math.abs(key - center) > 1) {
        const entry = state.clipPool.get(key);
        try { entry.audio.pause(); entry.audio.removeAttribute("src"); entry.audio.load(); } catch (e) { /* noop */ }
        state.clipPool.delete(key);
      }
    }
  }
  function toggleClip(idx, forcePlay = false) {
    const s = data.sentences[idx];
    if (!s) return;
    if (state.clipAudio && state.clipIdx === idx) {
      const btn = view.querySelector(`[data-clip="${idx}"]`);
      if (state.clipAudio.paused) {
        if (state.clipAudio.ended) { try { state.clipAudio.currentTime = 0; } catch (e) { /* noop */ } }
        state.clipAudio.play().catch(() => {});
        if (btn) btn.innerHTML = icon("pause");
      } else {
        state.clipAudio.pause();
        if (btn) btn.innerHTML = icon("play");
      }
      return;
    }
    if (!s.clip_url) { seekToSentence(idx, true); return; }
    stopClip();
    const mainVideo = view.querySelector("#mainVideo");
    if (mainVideo) mainVideo.pause();
    const entry = getClipAudio(idx);
    if (!entry) { seekToSentence(idx, true); return; }
    const audio = entry.audio;
    state.clipAudio = audio; state.clipIdx = idx;
    const btn = view.querySelector(`[data-clip="${idx}"]`);
    if (btn) btn.innerHTML = icon("pause");
    if (audio.ended) { try { audio.currentTime = 0; } catch (e) { /* noop */ } }
    const p = audio.play();
    if (p && p.catch) p.catch(() => { if (state.clipIdx === idx) stopClip(); });
    // 当前切片一开始播放就预取下一句，点「下一句」时基本零等待
    prefetchClip(idx + 1);
    pruneClipPool(idx);
  }

  /* ---------- vocabulary & wordbook ---------- */
  function renderVocabList() {
    const listEl = view.querySelector("#vocabList");
    if (!listEl) return;
    const items = filteredVocab();
    if (!items.length) {
      listEl.innerHTML = `<div class="vocab-empty">${icon("sparkles")}<br/>这个筛选下暂时没有词汇，换个分类看看。</div>`;
    } else {
      listEl.innerHTML = items.map((w) => {
        const inBook = !!w.in_wordbook;
        const selected = state.selected.has(w.id);
        const ctx = (w.contexts || [])[0]?.text_en || "";
        return `<div class="vocab-row ${selected ? "selected" : ""} ${inBook ? "in-book" : ""}" data-wid="${w.id}">
          <button class="v-check ${inBook ? "locked" : selected ? "on" : ""}" type="button" data-select="${w.id}" title="${inBook ? "已在单词本" : "选择加入单词本"}" aria-label="选择 ${esc(w.term)}">${icon("check")}</button>
          <div class="v-main">
            <div class="v-line">
              <button type="button" class="v-term word-term-btn" data-word-card="${esc(w.term)}" data-word-type="${esc(w.item_type || "word")}" data-video-id="${esc(videoId)}" title="点击查看释义、例句并加入单词本">${esc(w.term)}</button>
              ${w.ipa ? `<span class="v-ipa">${esc(w.ipa)}</span>` : ""}
              ${wordBadges(w)}
              ${inBook ? `<span class="badge ok">${icon("check")} 已在单词本</span>` : ""}
            </div>
            <div class="v-meaning">${esc(w.meaning_zh || "")}</div>
            ${w.en_def ? `<div class="v-endef" lang="en">${esc(w.en_def)}</div>` : ""}
            ${usageHtml(w)}
            ${ctx ? `<div class="v-context">${state.wordMode === "word" ? highlightTerm(ctx, w.term) : plainCtxHtml(ctx, w.term)}</div>` : ""}
            ${w.confusables ? confusableHtml(w.confusables, { compact: true }) : ""}
            <div class="v-reason">${icon("sparkles")} ${esc(w.reason || (w.item_type === "phrase" ? "重点短语" : "重点词汇"))}</div>
          </div>
          <div class="v-side">
            ${audioButtons(w)}
            <button class="v-expand" type="button" data-word-detail="${w.id}" title="扩展笔记：语气场景、日常用法、搭配、例句、派生词">${icon("bookOpen")} 扩展</button>
          </div>
        </div>`;
      }).join("");
    }
    const n = state.selected.size;
    const info = view.querySelector("#selInfo");
    const addBtn = view.querySelector("#addSelectedBtn");
    if (info) info.innerHTML = n ? `已选择 <strong>${n}</strong> 个词 / 短语` : "勾选单词后加入单词本";
    if (addBtn) { addBtn.disabled = n === 0; addBtn.innerHTML = `${icon("bookmark")} 加入单词本${n ? ` (${n})` : ""}`; }
  }
  function bindVocabPanel() {
    const panel = view.querySelector("#vocabPanel");
    panel.addEventListener("click", (e) => {
      const tab = e.target.closest("[data-vfilter]");
      if (tab) {
        state.vocabFilter = tab.dataset.vfilter;
        panel.querySelectorAll("[data-vfilter]").forEach((b) => b.classList.toggle("active", b === tab));
        renderVocabList();
        return;
      }
      if (e.target.closest("[data-play-term]") || e.target.closest("[data-word-card]")) return;
      const wdBtn = e.target.closest("[data-word-detail]");
      if (wdBtn) {
        const item = itemById(Number(wdBtn.dataset.wordDetail));
        if (item) openWordDetail(item.term, { itemType: item.item_type, videoId: data.video.id });
        return;
      }
      const sel = e.target.closest("[data-select]");
      if (sel) {
        const id = Number(sel.dataset.select);
        const item = itemById(id);
        if (!item || item.in_wordbook) return;
        if (state.selected.has(id)) state.selected.delete(id); else state.selected.add(id);
        renderVocabList();
        return;
      }
      const row = e.target.closest(".vocab-row");
      if (row) {
        const id = Number(row.dataset.wid);
        const item = itemById(id);
        if (!item || item.in_wordbook) return;
        if (state.selected.has(id)) state.selected.delete(id); else state.selected.add(id);
        renderVocabList();
      }
    });
    panel.querySelector("#addSelectedBtn").addEventListener("click", addSelectedToWordbook);
  }
  function markInWordbook(ids) {
    for (const item of allItems()) if (ids.includes(item.id)) item.in_wordbook = true;
    for (const s of data.sentences || []) for (const t of s.terms || []) if (ids.includes(t.id)) t.in_wordbook = true;
    // re-render term chips in sentence cards
    for (const s of data.sentences || []) {
      const card = view.querySelector(`.sentence-card[data-sidx="${s.idx}"]`);
      if (!card) continue;
      const termsWrap = card.querySelector(".s-terms");
      if (!termsWrap) continue;
      termsWrap.innerHTML = (s.terms || []).map((t) => termChipHtml(t, { videoId })).join("");
    }
  }
  async function addSelectedToWordbook() {
    const ids = [...state.selected];
    if (!ids.length) return;
    const btn = view.querySelector("#addSelectedBtn");
    btn.disabled = true; btn.innerHTML = `<span class="spinner light"></span> 正在加入…`;
    try {
      const resp = await post(`/videos/${videoId}/wordbook`, { word_ids: ids });
      markInWordbook(ids);
      state.selected.clear();
      renderVocabList();
      toast(`已加入单词本：新增 ${resp.added} 个${resp.existing ? `，${resp.existing} 个已存在` : ""}`);
      ctx.refreshStats();
    } catch (err) {
      toast(err.message || "加入单词本失败", "err");
      renderVocabList();
    }
  }
  async function addTermFromChip(id) {
    const item = itemById(id);
    if (!item || item.in_wordbook) { toast("这个词已经在单词本里了"); return; }
    try {
      const resp = await post(`/videos/${videoId}/wordbook`, { word_ids: [id] });
      markInWordbook([id]);
      renderVocabList();
      toast(resp.added ? `「${item.term}」已加入单词本` : `「${item.term}」已在单词本中`);
      ctx.refreshStats();
    } catch (err) { toast(err.message || "加入单词本失败", "err"); }
  }

  /* ---------- level select modal (multi-select categories + segment choice) ---------- */
  function levelCounts(level) {
    return (data.words || []).filter((w) => levelMatches(w, level)).length;
  }
  function levelsOfSession(sess) {
    if (!sess) return [];
    const raw = Array.isArray(sess.levels) && sess.levels.length ? sess.levels : [sess.level];
    return raw.filter((x) => LEVEL_ORDER.includes(x));
  }
  function unionWordsForLevels(levels) {
    const seen = new Set();
    const out = [];
    for (const lv of LEVEL_ORDER) {
      if (!levels.includes(lv)) continue;
      for (const w of data.words || []) {
        if (!seen.has(w.id) && levelMatches(w, lv)) { seen.add(w.id); out.push(w); }
      }
    }
    return out;
  }
  function orderedSelected() {
    return LEVEL_ORDER.filter((lv) => state.modalLevels.has(lv));
  }

  function openLevelModal(initialLevels) {
    // 推荐方案：优先沿用用户上次保存的类别；从未保存过时，按本视频词汇覆盖最多的类别推荐（并说明原因）
    let initial = Array.isArray(initialLevels) ? initialLevels.filter((x) => LEVEL_ORDER.includes(x)) : [];
    let recSource = "current";
    if (!initial.length) {
      const info = savedLevelsInfo();
      if (info.fromUser && info.levels.length) {
        initial = info.levels;
        recSource = "saved";
      } else {
        const ranked = (data.levels || [])
          .map((l) => ({ id: l.id, n: levelCounts(l.id) }))
          .filter((x) => x.n > 0)
          .sort((a, b) => b.n - a.n);
        if (ranked.length) { initial = [ranked[0].id]; recSource = "auto"; }
        else { initial = ["cet6"]; recSource = "fallback"; }
      }
    }
    state.recSource = recSource;
    state.modalCustomOpen = false;
    state.modalLevels = new Set(initial);
    state.modalLimit = savedRoundLimit();
    if (state.modalSegment !== null && !(data.segments || []).some((sg) => sg.index === state.modalSegment)) state.modalSegment = null;
    state.starting = false;
    state.modalOpen = true;
    const renderModalHtml = () => {
      const selectedLevels = orderedSelected();
      const levels = data.levels || [];
      const active = data.active_session;
      const activeLevels = levelsOfSession(active);
      const activeLimit = String((active && active.progress && active.progress.round_limit) != null ? active.progress.round_limit : "12");
      const activeSameLevels = !!active && sameLevelSet(activeLevels, selectedLevels);
      const sameLimit = activeLimit === state.modalLimit;
      const hasActiveForSelection = activeSameLevels && sameLimit;
      const activeLimitDiffers = activeSameLevels && !sameLimit;
      const matched = unionWordsForLevels(selectedLevels);
      const preview = matched.slice(0, 8);
      const levelInfos = levels.filter((l) => selectedLevels.includes(l.id));
      const infoLabel = levelInfos.map((l) => l.label).join("+");
      const infoName = levelInfos.map((l) => l.name).join(" + ");
      const segments = data.segments || [];
      const seg = state.modalSegment === null ? null : segments.find((sg) => sg.index === state.modalSegment);
      const scopeMs = seg ? seg.duration_ms : (data.video.duration_ms || 60000);
      const scopeMinutes = Math.max(1, Math.round(scopeMs / 60000));
      const limitText = state.modalLimit === "all"
        ? `本轮全部 ${matched.length} 词`
        : (matched.length <= Number(state.modalLimit) ? `本轮 ${matched.length} 词` : `本轮 ${state.modalLimit} 词`);
      const recReasonHtml = state.recSource === "saved"
        ? `默认沿用你上次选择的类别：<strong>${esc(infoName || infoLabel)}</strong>（本视频需知 ${matched.length} 词）。想换类别、词量或只练某一段，展开下方「自定义」。`
        : state.recSource === "auto"
          ? `默认按本视频词汇覆盖最多的类别推荐：<strong>${esc(infoName || infoLabel)}</strong>（需知 ${matched.length} 词）。可在下方「自定义」里更改。`
          : state.recSource === "fallback"
            ? `本视频暂无所选类别的匹配词汇，先按默认类别「${esc(infoLabel)}」开始；可在下方「自定义」里更改。`
            : `当前选择的类别：<strong>${esc(infoName || infoLabel)}</strong>（需知 ${matched.length} 词）。`;
      const ctaText = hasActiveForSelection
        ? `${icon("play")} 继续学习 · 本轮 ${active.total_words || ""} 词`
        : selectedLevels.length
          ? `${icon("headphones")} 一键开始 · ${limitText}${seg ? ` · ${esc(seg.label)}` : ""}`
          : "请选择类别";
      return `
        <div class="modal-head">
          <div><h2>开始精听</h2><p>点下方按钮按推荐方案一键开始：先「听词认词」，再「逐句精听」，最后用英文复述。类别可多选，按最低等级去重（差集）——既是高中词又是四级词的只算高中。</p></div>
          <button class="icon-btn flat" type="button" data-close-modal>${icon("x")}</button>
        </div>
        <div class="start-rec">
          <div class="start-rec-top">
            <span class="lv-tag">推荐方案</span>
            <strong>${esc(infoLabel || "暂无匹配类别")}</strong>
            <span>· ${state.modalLimit === "all" ? "本轮全部单词" : `本轮 ${state.modalLimit} 个词`}</span>
            <span>· ${seg ? `${esc(seg.label)}（${esc(seg.range_label)}）` : "全片"}</span>
            <span>· 约 ${scopeMinutes} 分钟${matched.length ? ` · ${matched.length} 个重点词` : ""}</span>
          </div>
          <div class="small muted">${recReasonHtml}</div>
        </div>
        ${hasActiveForSelection ? `<div class="notice-box" style="margin-bottom:14px">${icon("info")}<div>你在「${esc(infoLabel)}」${seg ? ` · ${esc(seg.label)}` : ""} 有一节进行中的记录（本轮 ${active.total_words || "?"} 词），当前进行到：<strong>${esc(STAGE_LABEL[active.stage] || active.stage)}</strong>。点「继续学习」接着做，或在「自定义」里选新方案。</div></div>`
          : activeLimitDiffers ? `<div class="notice-box" style="margin-bottom:14px">${icon("info")}<div>你有一节「${esc(infoLabel)}」的进行中记录（本轮 ${active.total_words || "?"} 词，${activeLimit === "all" ? "全部单词" : activeLimit + " 个词"}）；当前选择的是 <strong>${state.modalLimit === "all" ? "全部单词" : state.modalLimit + " 个词"}</strong>，确认后会按新词量开始一节新的精听，原进度仍然保留。</div></div>`
          : (active && selectedLevels.length ? `<div class="notice-box" style="margin-bottom:14px">${icon("info")}<div>你在「${esc(activeLevels.map((x) => (levels.find((l) => l.id === x) || {}).label || x).join("+"))}」有一节进行中的记录；切换类别会开始新的旅程，原进度仍然保留。</div></div>` : "")}
        <details class="start-custom" id="customBox" ${state.modalCustomOpen ? "open" : ""}>
          <summary>${icon("sliders")} 自定义类别 / 词量 / 精听范围</summary>
          <div class="start-custom-body">
            <div class="level-grid multi" id="levelGrid">
              ${levels.map((l) => {
                const count = levelCounts(l.id);
                const selected = state.modalLevels.has(l.id);
                const isActive = active && activeLevels.length === 1 && activeLevels[0] === l.id;
                return `<button class="level-card multi ${selected ? "active" : ""}" type="button" data-level="${esc(l.id)}" aria-pressed="${selected}">
                  <span class="lv-check">${selected ? icon("check") : ""}</span>
                  <span class="lv-tag">${esc(l.name)} · ${esc(l.tagline)}</span>
                  <span class="lv-name">${esc(l.label)}</span>
                  <small>${esc(l.desc)}</small>
                  <span class="lv-count">${icon("bookOpen")} 本视频需知 ${count} 词${isActive ? ` · 进行中` : ""}</span>
                </button>`;
              }).join("")}
            </div>
            ${selectedLevels.length ? `
            <div class="level-preview">
              <h4>${icon("sparkles")} 本视频需要你知道的单词 · ${esc(infoName || infoLabel)}（${matched.length} 个）</h4>
              <div class="small muted" style="margin:-2px 0 8px">各类别互不重叠：${levelInfos.map((l) => `${esc(l.label)} ${levelCounts(l.id)}`).join(" + ")} = ${matched.length} 个</div>
              ${preview.length ? `<div class="lp-list">${preview.map((w) => `<div class="lp-item"><b>${esc(w.term)}</b>${w.ipa ? `<span class="tiny" style="font-family:var(--font-mono);flex:none">${esc(w.ipa)}</span>` : ""}<span>${esc(w.meaning_zh || "")}</span>${audioButtons(w)}</div>`).join("")}</div>`
                : `<div class="small muted">这节课暂无所选类别的匹配词汇，开始后会从重点词中为你自动补充。</div>`}
              ${matched.length > preview.length ? `<div class="small muted" style="margin-top:8px">还有 ${matched.length - preview.length} 个词将在学习旅程中出现…</div>` : ""}
            </div>` : `<div class="notice-box" style="margin-bottom:14px">${icon("info")}<div>请至少选择一个类别（初中 / 高中 / 四级 / 六级 / 专四 / 专八 / 进阶）。</div></div>`}
            <div class="seg-pick" id="limitPick">
              <div class="row between" style="margin-bottom:8px"><strong>${icon("sliders")} 本轮词量</strong><span class="small muted">一轮「听词认词」练多少个词；选「全部单词」会把所选类别的全部单词都练一遍</span></div>
              <div class="seg-pick-btns round-limit-btns">
                ${ROUND_LIMITS.map(([val, label]) => `<button type="button" class="seg-pick-btn ${state.modalLimit === val ? "active" : ""}" data-modal-limit="${val}"><b>${label}</b><span>${val === "all" || matched.length <= Number(val) ? `共 ${matched.length} 个` : `约 ${Number(val)} 个`}</span></button>`).join("")}
              </div>
            </div>
            ${segments.length ? `<div class="seg-pick" id="segPick">
              <div class="row between" style="margin-bottom:8px"><strong>${icon("layers")} 精听范围</strong><span class="small muted">视频超过 5 分钟，已切分为 ${segments.length} 个 2–5 分钟片段，建议一次精听一段</span></div>
              <div class="seg-pick-btns">
                <button type="button" class="seg-pick-btn ${state.modalSegment === null ? "active" : ""}" data-modal-seg="all"><b>全片</b><span>${fmtDuration(data.video.duration_ms)} · ${(data.sentences || []).length} 句</span></button>
                ${segments.map((sg) => `<button type="button" class="seg-pick-btn ${state.modalSegment === sg.index ? "active" : ""}" data-modal-seg="${sg.index}"><b>${esc(sg.label)}</b><span>${esc(sg.range_label)} · ${sg.sentence_count} 句</span></button>`).join("")}
              </div>
              ${seg ? `<div class="small muted" style="margin-top:8px">本次只练「${esc(seg.label)}」里的 ${seg.sentence_count} 句和相关词汇，更轻松；之后可以再选其他片段继续。</div>` : ""}
            </div>` : ""}
          </div>
        </details>
        <div class="modal-foot start-modal-foot">
          <div class="grow small muted">${icon("headphones")} ${selectedLevels.length} 类 · 约 ${scopeMinutes} 分钟${seg ? `（${esc(seg.label)}）` : ""} · ${matched.length ? `${matched.length} 个重点词` : "重点词自动补充"} · ${state.modalLimit === "all" ? "本轮全部单词" : (matched.length <= Number(state.modalLimit) ? `本轮 ${matched.length} 个词` : `本轮约 ${Number(state.modalLimit)} 个词`)} · 每步可跳过</div>
          <div class="row wrap" style="justify-content:flex-end">
            <button class="btn ghost" type="button" data-close-modal>先不开始</button>
            ${hasActiveForSelection ? `<button class="btn outline" type="button" id="restartLevelBtn">${icon("refresh")} 重新开始</button>` : ""}
            <button class="btn" type="button" id="confirmLevelBtn" ${selectedLevels.length ? "" : "disabled"}>${ctaText}</button>
          </div>
        </div>`;
    };
    const mount = (panel, close) => {
      const refresh = () => {
        panel.innerHTML = renderModalHtml();
        hydrate(panel);
        bind();
      };
      const bind = () => {
        panel.querySelectorAll("[data-close-modal]").forEach((b) => b.addEventListener("click", close));
        panel.querySelectorAll("[data-level]").forEach((b) => b.addEventListener("click", () => {
          const lv = b.dataset.level;
          if (state.modalLevels.has(lv)) state.modalLevels.delete(lv); else state.modalLevels.add(lv);
          const ordered = orderedSelected();
          if (ordered.length) {
            localStorage.setItem("lingua_levels", JSON.stringify(ordered));
            localStorage.setItem("lingua_level", ordered[0]);
            post("/journey/prefs", { levels: ordered }).catch(() => {});
          }
          refresh();
        }));
        panel.querySelectorAll("[data-modal-limit]").forEach((b) => b.addEventListener("click", () => {
          const val = b.dataset.modalLimit || "12";
          state.modalLimit = ROUND_LIMITS.some(([v]) => v === val) ? val : "12";
          try { localStorage.setItem("lingua_round_limit", state.modalLimit); } catch (e) { /* noop */ }
          post("/journey/prefs", { round_limit: state.modalLimit }).catch(() => {});
          refresh();
        }));
        panel.querySelectorAll("[data-modal-seg]").forEach((b) => b.addEventListener("click", () => {
          state.modalSegment = b.dataset.modalSeg === "all" ? null : Number(b.dataset.modalSeg);
          refresh();
        }));
        const customBox = panel.querySelector("#customBox");
        if (customBox) customBox.addEventListener("toggle", () => { state.modalCustomOpen = customBox.open; });
        const confirmBtn = panel.querySelector("#confirmLevelBtn");
        if (confirmBtn) confirmBtn.addEventListener("click", () => startJourney(false));
        const restartBtn = panel.querySelector("#restartLevelBtn");
        if (restartBtn) restartBtn.addEventListener("click", async () => {
          const ok = await confirmDialog({ title: "重新开始这一次精听？", message: "当前类别下未完成的听词认词进度会作废，已加入单词本的词不受影响。", confirmText: "重新开始" });
          if (!ok) return;
          state.modalOpen = true;
          openLevelModal(orderedSelected());
          // openLevelModal resets the modal header; trigger restart directly.
          setTimeout(() => startJourney(true), 0);
        });
      };
      bind();
    };
    openModal(renderModalHtml(), { onMount: mount, width: "780px" });
    const root = document.getElementById("modalRoot");
    const obs = new MutationObserver(() => { if (root && !root.innerHTML) { state.modalOpen = false; obs.disconnect(); } });
    obs.observe(root, { childList: true });
  }
  async function startJourney(restart) {
    if (state.starting) return;
    const levels = orderedSelected();
    if (!levels.length) { toast("请至少选择一个类别", "err"); return; }
    state.starting = true;
    const btn = document.querySelector("#modalRoot #confirmLevelBtn");
    const restartBtn = document.querySelector("#modalRoot #restartLevelBtn");
    if (restartBtn) restartBtn.disabled = true;
    if (btn) { btn.disabled = true; btn.innerHTML = `<span class="spinner light"></span> 正在准备词汇…`; }
    try {
      const session = await post(`/videos/${videoId}/journey`, {
        levels, level: levels[0], segment: state.modalSegment, restart: !!restart,
        limit: state.modalLimit === "all" ? "all" : Number(state.modalLimit),
      });
      localStorage.setItem("lingua_levels", JSON.stringify(levels));
      localStorage.setItem("lingua_level", levels[0]);
      post("/journey/prefs", { levels, round_limit: state.modalLimit }).catch(() => {});
      state.modalOpen = false;
      closeModal();
      ctx.navigate(`#/journey/${session.session_id}`);
      ctx.refreshStats();
    } catch (err) {
      toast(err.message || "无法开始学习旅程", "err");
      state.starting = false;
      if (btn) { btn.disabled = false; btn.innerHTML = `${icon("headphones")} 再试一次`; }
      if (restartBtn) restartBtn.disabled = false;
    }
  }

  await load();
}
