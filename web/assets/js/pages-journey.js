// Guided listening journey: listening quiz -> recognition quiz -> blind video steps -> spoken summary -> medal.
import { get, post, api, withMediaToken } from "./api.js";
import { openWordDetail } from "./word-detail.js";
import {
  icon, esc, fmtDuration, fmtTime, fmtMinutes, toast, confirmDialog, playPronunciation, stopPronunciation,
  pronButtons, wordBadges, AudioRecorder, RecorderError, extFromMime, highlightTerm, confusableHtml, usageHtml, wordAudioUrl, accentInfo,
  preloadAudioUrl, takePreloadedAudio, hasPreloadedAudio as preloadedAudioHas, clearPreloadedAudio, cancelPreloadedAudio, playClipAudio, stopClipAudio,
} from "./ui.js";
import { annotatedEnglishHtml, zhLineHtml, termChipHtml } from "./sentence-view.js";

const STAGE_INDEX = { listening: 0, video: 1, summary: 2, done: 3, recognition: 1 };
const STAGE_LABEL = { listening: "听词认词", recognition: "逐句精听", video: "逐句精听", summary: "英文复述", done: "完成" };
const STEP_NAMES = [
  ["listening", "听词认词"], ["video", "逐句精听"], ["summary", "英文复述"], ["done", "完成"],
];
const STEP_TOTAL = STEP_NAMES.length;

let appCtx = null;
function wordById(id) { return (J.state?.words || []).find((w) => w.id === id); }
function sentenceEnabled() { return J.state?.video?.status === "ready"; }

function savedSentenceRate() {
  try {
    const n = Number(localStorage.getItem("lingua_sentence_rate") || "1");
    return [0.75, 1, 1.25].includes(n) ? n : 1;
  } catch (e) { return 1; }
}
function rateLabel(r) {
  return r === 0.75 ? "0.75×" : r === 1.25 ? "1.25×" : "1.0×";
}
function savedSubMask() {
  try { return localStorage.getItem("lingua_sentence_mask") !== "0"; } catch (e) { return true; }
}
function savedListenAccent() {
  try { return localStorage.getItem("lingua_listen_accent") === "uk" ? "uk" : "us"; } catch (e) { return "us"; }
}
function listenAccentLabel() { return J.listenAccent === "uk" ? "英音" : "美音"; }
function listenAccentToggleHtml() {
  const uk = J.listenAccent === "uk";
  return `<div class="accent-toggle" role="group" aria-label="听写发音口音">
    <span class="accent-toggle-label">${icon("volume")} 发音</span>
    <button type="button" data-listen-accent="us" class="${uk ? "" : "active"}" aria-pressed="${uk ? "false" : "true"}">美音</button>
    <button type="button" data-listen-accent="uk" class="${uk ? "active" : ""}" aria-pressed="${uk ? "true" : "false"}">英音</button>
  </div>`;
}
function bindListenAccent(root) {
  if (!root) return;
  root.querySelectorAll("[data-listen-accent]").forEach((b) => b.addEventListener("click", () => {
    const next = b.dataset.listenAccent === "uk" ? "uk" : "us";
    if (next === J.listenAccent) return;
    J.listenAccent = next;
    try { localStorage.setItem("lingua_listen_accent", next); } catch (e) { /* noop */ }
    cancelPreloadedAudio();
    prefetchListeningAudio();
    render();
  }));
}

const J = {
  sessionId: null, state: null, mode: "loading", stopped: false, busy: false,
  // 异步提交：submit 在后台往返，界面立刻切到下一个词；记录在飞的提交，方便提示与失败处理
  pendingAnswer: null, // { wordId, term, startedAt }
  answerError: "",
  wordStep: "listen",      // listen (发音) -> word (拼写) -> meaning (释义 + 判断)
  wordFor: null, wordHeard: null, wordSeen: null,
  transitionNext: null, vstep: "sentence",
  sIdx: 0, sRate: 1, sMasked: true, sPlaying: false, sSpeedOpen: false,
  listenAccent: "us",
  refreshSentenceView: null,
  clipMedia: null, nextClipAudio: null, flashTimer: null, stageTimers: [],
  sumPhase: "idle", sumRecorder: null, sumBlob: null, sumBlobUrl: null, sumDuration: 0, sumText: "", sumTranscript: "", sumUsedVoice: false, sumError: "", sumSubmitting: false,
  confettiShown: false, sumTimerCleanup: null,
};

function hydrate(root) {
  root.querySelectorAll("[data-ico]").forEach((el) => { if (!el.dataset.icoDone) { el.innerHTML = icon(el.dataset.ico); el.dataset.icoDone = "1"; } });
}
function setStageTimeout(fn, ms) {
  const id = setTimeout(() => { if (!J.stopped) fn(); }, ms);
  J.stageTimers.push(id);
  return id;
}
function attemptsTotal(stage) {
  return (J.state?.words || []).reduce((sum, w) => sum + (w[stage]?.attempts || 0), 0);
}

function levelLabelOf(s) {
  if (!s) return "";
  if (s.level_info?.label) return s.level_info.label;
  return (s.levels && s.levels.length ? s.levels : [s.level || ""]).join("+");
}
function playbackDuration(s) {
  return s?.playback?.duration_ms || s?.video?.duration_ms || 0;
}

async function skipStage(stage, { confirmTitle, confirmMessage } = {}) {
  if (J.busy) return false;
  const ok = await confirmDialog({
    title: confirmTitle || "跳过这一部分？",
    message: confirmMessage || "跳过后不会影响后面的学习环节，之后也可以在课程页重新开始再练一遍。",
    confirmText: "跳过",
  });
  if (!ok) return false;
  J.busy = true;
  try {
    const state = await post(`/journey/${J.sessionId}/skip`, { stage });
    if (J.stopped) return false;
    J.state = state;
    J.busy = false;
    if (state.stage === "done" || state.status === "completed") {
      J.mode = "done"; J.confettiShown = false;
      if (appCtx) appCtx.refreshStats();
      render();
      // 与路由切页 instant 策略一致：阶段跃迁瞬时归零，不做平滑滚动。
      window.scrollTo({ top: 0, behavior: "instant" });
      toast("已跳过复述，本次精听完成");
      return true;
    }
    if (stage === "listening" || stage === "recognition") {
      J.mode = "video"; J.vstep = "sentence"; J.sIdx = firstIncompleteSentence();
      render(); window.scrollTo({ top: 0, behavior: "instant" });
      toast("已跳过单词环节，直接进入逐句精听");
      return true;
    }
    if (stage === "video") {
      J.mode = "summary"; J.sumPhase = J.sumText ? "transcribed" : "idle";
      render(); window.scrollTo({ top: 0, behavior: "instant" });
      return true;
    }
    decideInitialMode(); render();
    return true;
  } catch (err) {
    J.busy = false;
    if (isStateConflict(err)) { await resyncAfterConflict(); return false; }
    toast(err.message || "操作失败，请重试", "err");
    return false;
  }
}

// Another tab / device already moved this journey forward: instead of a red error toast, quietly
// reload the latest state from the server and render the current stage.
function isStateConflict(err) {
  return !!err && (err.status === 409 || err.status === 410);
}

async function resyncAfterConflict() {
  try {
    const fresh = await get(`/journey/${J.sessionId}`);
    if (J.stopped) return false;
    J.busy = false; J.pendingAnswer = null; J.submittingId = null; J.previewNextWord = null;
    J.state = fresh;
    J.wordStep = "listen"; J.wordFor = null; J.wordHeard = null; J.wordSeen = null;
    J.transitionNext = null;
    J.vstep = "sentence";
    J.sIdx = 0;
    J.sPlaying = false; J.sSpeedOpen = false;
    J.clipMedia = null;
    J.sumError = "";
    decideInitialMode();
    render();
    toast("检测到另一台设备已更新进度，已同步到最新阶段");
    return true;
  } catch (e) {
    J.busy = false;
    return false;
  }
}

export async function renderJourney(view, ctx, sessionId) {
  appCtx = ctx;
  J.sessionId = sessionId;
  J.pendingAnswer = null; J.answerError = ""; J.submittingId = null; J.previewNextWord = null; J.answersInFlight = {};
  J.state = null; J.mode = "loading"; J.stopped = false; J.busy = false;
  J.wordStep = "listen"; J.wordFor = null; J.wordHeard = null; J.wordSeen = null;
  J.vstep = "sentence"; J.clipMedia = null; J.sIdx = 0; J.sPlaying = false; J.sSpeedOpen = false;
  J.sRate = savedSentenceRate(); J.sMasked = savedSubMask(); J.refreshSentenceView = null;
  J.listenAccent = savedListenAccent();
  J.sumPhase = "idle"; J.sumRecorder = null; J.sumBlob = null;
  if (J.sumBlobUrl) { try { URL.revokeObjectURL(J.sumBlobUrl); } catch (e) { /* noop */ } }
  J.sumBlobUrl = null; J.sumText = ""; J.sumTranscript = ""; J.sumUsedVoice = false; J.sumError = ""; J.sumSubmitting = false;
  J.confettiShown = false; J.stageTimers = []; J.transitionNext = null;

  ctx.onCleanup(() => {
    J.stopped = true;
    J.refreshSentenceView = null;
    cleanupStageMedia();
    clearPreloadedAudio();
    try { stopClipAudio(); } catch (e) { /* noop */ }
    if (J.sumRecorder) { J.sumRecorder.cancel(); J.sumRecorder = null; }
    if (J.sumBlobUrl) { try { URL.revokeObjectURL(J.sumBlobUrl); } catch (e) { /* noop */ } }
  });

  // Keep in-sentence phrase / word chips in sync when the quick word card or a phrase button adds
  // something to the wordbook (the global word-card module dispatches this event).
  const onWordbookAdded = (e) => {
    if (!J.state?.sentences) return;
    const d = e.detail || {};
    const entry = d.entry || {};
    const keys = new Set(
      [d.term_key, d.term, d.lemma, entry.term_key, entry.term, entry.lemma]
        .filter(Boolean).map((x) => String(x).toLowerCase()),
    );
    const kind = d.item_type || entry.item_type || "word";
    for (const s of J.state.sentences) {
      for (const t of s.terms || []) {
        if ((t.item_type || "word") === kind && keys.has(String(t.term || "").toLowerCase())) t.in_wordbook = true;
      }
      for (const p of (s.annotations && s.annotations.phrases) || []) {
        if (keys.has(String(p.term || "").toLowerCase())) p.in_wordbook = true;
      }
    }
    if (J.mode === "video" && J.vstep === "sentence" && typeof J.refreshSentenceView === "function") J.refreshSentenceView();
  };
  window.addEventListener("lingua:wordbook-added", onWordbookAdded);
  ctx.onCleanup(() => window.removeEventListener("lingua:wordbook-added", onWordbookAdded));

  view.innerHTML = `<div class="journey-wrap"><div style="padding:70px 0;display:grid;place-items:center;gap:12px;color:var(--muted)"><span class="spinner" style="width:26px;height:26px"></span><span>正在进入精听之旅…</span></div></div>`;
  try {
    const state = await get(`/journey/${sessionId}`);
    if (J.stopped) return;
    J.state = state;
    ctx.setCrumb(`<span>视频库</span><span>/</span><a href="#/video/${esc(state.video_id)}" style="color:var(--muted)">${esc(state.video.title)}</a><span>/</span><strong>精听之旅</strong>`);
    document.title = `精听之旅 · ${state.video.title}`;
    decideInitialMode();
    render();
  } catch (err) {
    view.innerHTML = `<div class="empty" style="margin-top:40px;max-width:560px;margin-left:auto;margin-right:auto"><span style="display:contents;color:var(--muted-2)">${icon("alert")}</span><strong>无法进入精听之旅</strong><div>${esc(err.message || "学习记录不存在")}</div><div class="row" style="justify-content:center"><a class="btn soft" href="#/home">返回视频库</a><button class="btn outline" id="jRetryLoad">重试</button></div></div>`;
    const b = view.querySelector("#jRetryLoad");
    if (b) b.addEventListener("click", () => renderJourney(view, ctx, sessionId));
  }
}

function decideInitialMode() {
  const s = J.state;
  J.transitionNext = null;
  if (s.status === "completed" || s.stage === "done") { J.mode = "done"; return; }
  if (s.stage === "listening") {
    // 继续一次已开始的听词认词时直接回到单词界面；只有真正的 0 作答才显示引导页。
    J.mode = (s.listening?.answered || 0) > 0 || attemptsTotal("listening") > 0 ? "quiz-listening" : "intro-listening";
    return;
  }
  if (s.stage === "video" || s.stage === "recognition") {
    // Straight to the sentence-by-sentence step (no whole-video blind / review steps).
    J.vstep = "sentence";
    J.sIdx = firstIncompleteSentence();
    J.mode = "video";
    return;
  }
  if (s.stage === "summary") {
    J.mode = "summary"; J.sumPhase = J.sumText ? "transcribed" : "idle";
    return;
  }
  J.mode = "done";
}

function cleanupStageMedia() {
  J.stageTimers.forEach((t) => clearTimeout(t));
  J.stageTimers = [];
  stopPronunciation();
  try { stopClipAudio(); } catch (e) { /* noop */ }
  const ca = view().querySelector("#jClipAudio");
  if (ca) { try { ca.pause(); ca.removeAttribute("src"); ca.load(); } catch (e) { /* noop */ } }
  if (J.clipMedia) { try { J.clipMedia.pause(); J.clipMedia.removeAttribute("src"); J.clipMedia.load(); } catch (e) { /* noop */ } J.clipMedia = null; }
  if (J.nextClipAudio) { try { J.nextClipAudio.pause(); J.nextClipAudio.removeAttribute("src"); J.nextClipAudio.load(); } catch (e) { /* noop */ } J.nextClipAudio = null; }
}
function view() { return document.getElementById("view"); }

/* ============================================================ SHELL ============================================================ */
function stepperHtml() {
  const idx = J.mode === "done" ? 4 : (STAGE_INDEX[J.state.stage] ?? 0);
  return `<div class="stepper">${STEP_NAMES.map(([key, label], i) => {
    const isDone = i < idx || (J.mode === "done");
    const isActive = i === idx && J.mode !== "done";
    return `<div class="step-item ${isDone ? "done" : ""} ${isActive ? "active" : ""}">
      <span class="step-dot">${isDone ? icon("check") : i + 1}</span><span class="st-label">${label}</span>
    </div>${i < STEP_NAMES.length - 1 ? `<span class="step-line ${i < idx ? "done" : ""}"></span>` : ""}`;
  }).join("")}</div>`;
}
function shell(inner, { flush = false, compact = false } = {}) {
  const s = J.state;
  const idx = J.mode === "done" ? STEP_TOTAL : (STAGE_INDEX[s.stage] ?? 0) + 1;
  const levelLabel = levelLabelOf(s) + (s.segment ? ` · ${s.segment.label}` : "");
  view().innerHTML = `<div class="journey-wrap page-enter${compact ? " sstep-compact" : ""}">
    <div class="journey-top">
      <div class="journey-title">
        <a class="icon-btn" href="#/video/${esc(s.video_id)}" title="退出并保存进度" aria-label="退出并保存进度">${icon("arrowLeft")}</a>
        <div><strong>${esc(s.video.title)}</strong><small>${esc(levelLabel)} · 英语精听之旅 · 第 ${Math.min(idx, STEP_TOTAL)} / ${STEP_TOTAL} 关</small></div>
      </div>
      <div class="row" style="gap:8px">
        <span class="badge lime">${icon("headphones")} ${esc(J.mode === "done" ? "已完成" : STAGE_LABEL[s.stage] || "")}</span>
        <a class="btn ghost sm" href="#/video/${esc(s.video_id)}">保存并退出</a>
      </div>
    </div>
    ${stepperHtml()}
    <div class="journey-stage ${flush ? "flush" : ""}${compact ? " sstep-compact" : ""}" id="jStage">${inner}</div>
  </div>`;
  J.stageEl = view().querySelector("#jStage");
}

function render() {
  if (J.stopped) return;
  // 保留阶段的自动播放定时器：新词渲染后 160ms 自动「先整句、后单词」。
  // cleanupStageMedia 会清掉它（之前导致提交后新词不再自动播）。
  J.stageTimers.forEach((t) => clearTimeout(t));
  J.stageTimers = [];
  // 只在旧界面已不是听词认词时停媒体；听词认词内换词由 playListening* 自己互斥。
  if (J.mode !== "quiz-listening" && J.mode !== "intro-listening") cleanupStageMedia();
  J.busy = false;
  let y = window.scrollY;
  switch (J.mode) {
    case "intro-listening": renderListeningIntro(); break;
    case "quiz-listening": renderQuiz(); break;
    case "video": renderVideoStage(); break;
    case "summary": renderSummaryPage(); break;
    case "done": renderDone(); break;
    default: renderListeningIntro();
  }
  hydrate(view());
  // 渲染后再同步预取锚点：刚显示的词稳定，预取窗口从它开始向后展开。
  syncAudioPrefetch();
}

/* ============================================================ LISTENING INTRO ============================================================ */
function renderListeningIntro() {
  const s = J.state;
  const total = s.total_words;
  shell(`<div class="intro-wrap">
    <div class="intro-orb">${icon("headphones")}</div>
    <span class="eyebrow">STEP 01 · 听词认词</span>
    <h2>先听，再看，最后判断。</h2>
    <p>这一步把「听单词」和「认单词」合在一起：先只播放发音；想核对就点「查看单词」看拼写，再点「查看意思」看释义，然后分别判断——刚才听清了吗？这个词看得懂吗？</p>
    <div class="intro-rules">
      <div class="intro-rule">${icon("volume")}<span><strong>先听整句，再听单词</strong> → 自动先播视频原句、再播单词；整句可以点小喇叭重播，想核对可以点「查看原句」，单词可以点圆形按钮重播。</span></div>
      <div class="intro-rule">${icon("eye")}<span><strong>查看单词 → 查看意思</strong> → 先看拼写，再看释义，一步一步来。</span></div>
      <div class="intro-rule">${icon("check")}<span><strong>听懂了 + 看懂了</strong> → 这个词通过；任意一项没把握 → 自动加入单词本，并在本轮末尾再出现 2 次。</span></div>
    </div>
    <div class="intro-stats">
      <div><strong>${total}</strong><span>本轮单词</span></div>
      <div><strong>${esc(levelLabelOf(s))}</strong><span>你的类别</span></div>
      <div><strong>${s.sentence_count ?? s.video.sentences_count}</strong><span>精听句子</span></div>
    </div>
    <div class="intro-accent">${listenAccentToggleHtml()}<span class="small muted">听写时优先用这个口音（另一个口音缺失时会自动兜底）</span></div>
    <button class="btn lg lime" id="startListeningBtn" type="button">${icon("headphones")} 开始听词认词</button>
    <button class="btn ghost sm skip-link" id="skipListeningIntroBtn" type="button">${icon("skipForward")} 跳过，直接逐句精听</button>
    <div class="quiz-foot">结束这一步后直接进入「逐句精听」，不再单独安排背单词环节。</div>
  </div>`);
  bindListenAccent(view());
  view().querySelector("#startListeningBtn").addEventListener("click", () => {
    J.wordStep = "listen"; J.wordFor = null; J.wordHeard = null; J.wordSeen = null;
    J.mode = "quiz-listening"; render();
  });
  view().querySelector("#skipListeningIntroBtn").addEventListener("click", () => skipStage("listening", {
    confirmTitle: "跳过听词认词？",
    confirmMessage: "跳过后会直接进入「逐句精听」，本轮单词不会记录通过数量。",
  }));
}

function dotsHtml(stage, currentId) {
  return J.state.words.map((w) => {
    const st = w[stage] || {};
    let cls = "";
    if (st.status === "passed") cls = "passed";
    else if (st.status === "failed") cls = "failed";
    if (w.id === currentId) cls += " current";
    return `<span class="q-dot ${cls}"></span>`;
  }).join("");
}

function listenAnswerHtml(w) {
  const vid = esc(J.state?.video?.id || "");
  return `<div class="listen-answer" id="listenAnswer">
    <span class="listen-answer-tag">${icon("eye")} 答案</span>
    <div class="la-main">
      <button type="button" class="word-term-btn la-term" data-word-card="${esc(w.term)}" data-word-type="${esc(w.item_type || "word")}" data-video-id="${vid}" title="点击查看释义、例句并加入单词本">${esc(w.term)}</button>
      ${w.ipa ? `<span class="la-ipa">${esc(w.ipa)}</span>` : ""}
    </div>
    <div class="la-meaning">${esc(w.meaning_zh || "")}</div>
  </div>`;
}

// 提交中的轻量展示态（逻辑全部在后端：队列、顺序、幂等都由服务端处理）。
function pendingHtml() {
  const p = J.pendingAnswer;
  if (!p) return "";
  const n = p.count || 1;
  return `<div class="submit-pending" id="submitPending">${icon("refresh")} 正在提交${n > 1 ? ` ${n} 条` : `「${esc(p.term || "当前词")}」`}…</div>`;
}

// 把单词的「本视频里的意思」标出来：多义项列表里高亮语境义那一项 + 一句语境说明。
function contextMeaningHtml(w) {
  const senses = Array.isArray(w.context_senses) ? w.context_senses.filter((s) => s && (s.meaning_zh || "").trim()) : [];
  const sense = (w.context_sense || "").trim();
  const idx = typeof w.context_sense_idx === "number" ? w.context_sense_idx : -1;
  const gloss = (w.context_gloss || "").trim();
  if (!sense && !senses.length) {
    return `<div class="reveal-meaning">${esc(w.meaning_zh || "")}</div>`;
  }
  if (senses.length > 1) {
    const rows = senses.map((s, i) => {
      const hit = i === idx || (!sense && i === 0);
      return `<li class="${hit ? "cm-on" : "cm-off"}">${s.pos ? `<span class="wd-pos">${esc(s.pos)}</span>` : ""}<span class="cm-text">${esc(s.meaning_zh)}</span>${hit ? `<span class="cm-tag">${icon("check")} 本视频含义</span>` : ""}</li>`;
    }).join("");
    return `<div class="cm-block">
        <div class="cm-label">${icon("sparkles")} 在这个视频里，它的意思是</div>
        <div class="cm-main">${esc(sense || senses[0].meaning_zh)}</div>
        ${gloss ? `<div class="cm-gloss">${esc(gloss)}</div>` : ""}
        <ol class="cm-senses">${rows}</ol>
      </div>`;
  }
  return `<div class="reveal-meaning">${esc(sense || w.meaning_zh || "")}</div>${gloss ? `<div class="cm-gloss">${esc(gloss)}</div>` : ""}`;
}

function renderQuiz() {
  const s = J.state;
  const info = s.listening || {};
  const preview = J.previewNextWord;
  const cur = (preview && preview.next) || info.current || null;
  if (!cur) {
    if (preview && preview.empty) {
      // 提交后队列已空、等后端确认切换阶段：显示「正在保存进度」
      shell(`<div class="quiz-zone"><div class="tutor-empty"><div class="tutor-empty-ico">${icon("refresh")}</div><strong>本轮听词认词完成</strong><p>正在保存进度，马上进入逐句精听…</p></div></div>`);
      return;
    }
    // state 里已没有待答单词（比如最后一词已答完、阶段已切换）：拉最新 state 重新决定界面
    refreshState().then(() => { decideInitialMode(); render(); });
    return;
  }
  // 预取锚点 = 当前界面显示的词（预览词 / 服务端队头），窗口从这里向后展开。
  J._prefetchAnchorId = cur.id;
  // A new word always starts from the audio-only step.
  if (J.wordFor !== cur.id) {
    // 换词时把上一个词的音频停掉，避免旧词的整句/单词继续播。
    try { stopPronunciation(); } catch (e) { /* noop */ }
    try { stopClipAudio(); } catch (e) { /* noop */ }
    J.wordFor = cur.id; J.wordStep = "listen"; J.wordHeard = null; J.wordSeen = null; J.sentOpen = false;
  }
  const sentence = listeningSentenceFor(cur);
  const sentenceText = sentence && sentence.text_en ? String(sentence.text_en).trim() : "";
  const sentOpen = !!J.sentOpen;
  const step = J.wordStep || "listen";
  const total = info.total || s.total_words;
  const pct = Math.round((info.passed / Math.max(1, total)) * 100);
  const cycles = info.repeat_cycles || 2;
  const repeatHint = cur.listening?.repeat_remaining > 0 ? ` · 还需再通过 ${cur.listening.repeat_remaining} 次` : "";
  const heard = J.wordHeard, seen = J.wordSeen;
  const canSubmit = heard !== null && seen !== null;

  shell(`
    <div class="stage-kicker">
      <div class="kicker-left"><span class="kicker-pill">STEP 01 · 听词认词</span><span class="small muted">听发音 → 看单词 → 看意思 → 判断</span></div>
      <div class="row" style="gap:10px;align-items:center;flex-wrap:wrap;justify-content:flex-end">
        <span class="stage-counter">已通过 ${info.passed} / ${total} · 待通过 ${info.remaining}${repeatHint}</span>
        <button class="btn ghost sm" id="skipStageBtn" type="button">${icon("skipForward")} 跳过，直接逐句精听</button>
      </div>
    </div>
    <div class="stage-progress"><span style="width:${pct}%"></span></div>
    <div class="quiz-zone">
      <div class="dots-row" style="margin-bottom:16px">${dotsHtml("listening", cur.id)}</div>
      <p class="quiz-hint">${step === "listen"
        ? "先听整句，再听单词：刚才听出来是哪个词了吗？整句没听清可以点小喇叭重播，想核对原句就点「查看原句」，想看单词就点「查看单词」。"
        : step === "word"
          ? "这是它的拼写，先看看能不能认出来；再点「查看意思」。"
          : "看看释义，分别判断：刚才听懂了吗？这个词看得懂吗？"}</p>
      <button class="audio-orb paused" id="listenOrb" type="button" title="点击播放 / 重播单词发音" aria-label="播放单词发音">${icon("volume")}</button>
      ${(sentenceAudioUrl(cur) || sentenceText) ? `
        <div class="listen-sentence-row">
          ${sentenceAudioUrl(cur) ? `<button class="sentence-audio-btn" id="listenSentenceBtn" type="button" title="重听整句（先整句，再单词）" aria-label="播放整句">${icon("volume")} <span>听整句</span></button>` : ""}
          ${sentenceText ? `<button class="sentence-audio-btn sentence-text-btn ${sentOpen ? "active" : ""}" id="listenSentenceTextBtn" type="button" aria-expanded="${sentOpen}" aria-controls="listenSentenceText" title="点击查看 / 收起原句">${icon("eye")} <span>${sentOpen ? "收起原句" : "查看原句"}</span></button>` : ""}
        </div>
        ${sentenceText ? `<div class="listen-sentence-orig" id="listenSentenceText" ${sentOpen ? "" : "hidden"}>
          <div class="lso-tag">${icon("fileText")} 原句</div>
          <div class="lso-en" lang="en">${highlightSentenceTerm(sentenceText, cur.term)}</div>
          ${sentence.text_zh ? `<div class="lso-zh">${esc(sentence.text_zh)}</div>` : ""}
        </div>` : ""}` : ""}
      ${listenAccentToggleHtml()}
      ${step === "word" ? `
        <div class="quiz-reveal-word">
          <div class="quiz-word quiz-word-mid">${esc(cur.term)}</div>
          ${cur.ipa ? `<div class="reveal-ipa">${esc(cur.ipa)}</div>` : ""}
        </div>
        <div class="answer-row">
          <button class="btn lg soft" id="btnShowMeaning" type="button">${icon("eye")} 查看意思</button>
        </div>` : ""}
      ${step === "meaning" ? `
        <div class="quiz-reveal-meaning">
          <div class="quiz-word-line">
            <span class="quiz-word quiz-word-sm">${esc(cur.term)}</span>
            ${cur.ipa ? `<span class="reveal-ipa">${esc(cur.ipa)}</span>` : ""}
          </div>
          ${contextMeaningHtml(cur)}
          ${cur.en_def ? `<div class="reveal-endef" lang="en">${esc(cur.en_def)}</div>` : ""}
          <div class="quiz-judge">
            <div class="judge-row">
              <span class="judge-label">${icon("headphones")} 听</span>
              <button class="judge-btn yes ${heard === true ? "on" : ""}" type="button" data-heard="1">${icon("check")} 听懂了</button>
              <button class="judge-btn no ${heard === false ? "on" : ""}" type="button" data-heard="0">${icon("x")} 没听清</button>
            </div>
            <div class="judge-row">
              <span class="judge-label">${icon("eye")} 看</span>
              <button class="judge-btn yes ${seen === true ? "on" : ""}" type="button" data-seen="1">${icon("check")} 看懂了</button>
              <button class="judge-btn no ${seen === false ? "on" : ""}" type="button" data-seen="0">${icon("x")} 没看懂</button>
            </div>
            <div class="judge-tip">${J.pendingAnswer ? "正在提交…" : canSubmit ? "正在提交…" : "两组都选好后自动进入下一个词"}</div>
          </div>
        </div>` : ""}
      ${step === "listen" ? `
        <div class="answer-row">
          <button class="btn lg soft" id="btnShowWord" type="button">${icon("eye")} 查看单词</button>
        </div>` : ""}
      ${pendingHtml()}
      <div class="quiz-foot">听懂了且看懂了 → 这个词本轮通过；任意一项没把握 → 自动加入单词本，并在本轮末尾再出现 ${cycles} 次（连续通过 ${cycles} 次才算通过）。</div>
    </div>`);

  const orb = view().querySelector("#listenOrb");
  if (orb) orb.addEventListener("click", () => playListeningAudio());
  const sentBtn = view().querySelector("#listenSentenceBtn");
  if (sentBtn) sentBtn.addEventListener("click", () => playListeningSentenceThenWord());
  const sentTextBtn = view().querySelector("#listenSentenceTextBtn");
  const sentTextBox = view().querySelector("#listenSentenceText");
  if (sentTextBtn && sentTextBox) sentTextBtn.addEventListener("click", () => {
    J.sentOpen = !J.sentOpen;
    const open = !!J.sentOpen;
    sentTextBox.hidden = !open;
    sentTextBox.classList.toggle("open", open);
    sentTextBtn.classList.toggle("active", open);
    sentTextBtn.setAttribute("aria-expanded", open ? "true" : "false");
    const lbl = sentTextBtn.querySelector("span");
    if (lbl) lbl.textContent = open ? "收起原句" : "查看原句";
  });
  bindListenAccent(view());
  const showWord = view().querySelector("#btnShowWord");
  if (showWord) showWord.addEventListener("click", () => {
    J.wordStep = "word"; render();
  });
  const showMeaning = view().querySelector("#btnShowMeaning");
  if (showMeaning) showMeaning.addEventListener("click", () => {
    J.wordStep = "meaning"; J.wordHeard = null; J.wordSeen = null; render();
  });
  view().querySelectorAll("[data-heard]").forEach((b) => b.addEventListener("click", () => {
    J.wordHeard = b.dataset.heard === "1";
    if (J.wordSeen !== null) submitWordJudgement(); else render();
  }));
  view().querySelectorAll("[data-seen]").forEach((b) => b.addEventListener("click", () => {
    J.wordSeen = b.dataset.seen === "1";
    if (J.wordHeard !== null) submitWordJudgement(); else render();
  }));
  const skipBtn = view().querySelector("#skipStageBtn");
  if (skipBtn) skipBtn.addEventListener("click", () => skipStage("listening", {
    confirmTitle: "跳过听词认词？",
    confirmMessage: "跳过后会直接进入「逐句精听」，本轮单词不会记录通过数量。",
  }));
  if (step === "listen") {
    // 新单词出现时自动「先整句、后单词」；浏览器若拦截自动播放，圆形按钮与小喇叭仍可手动点。
    setStageTimeout(() => {
      if (J.mode === "quiz-listening" && !J.busy && J.wordStep === "listen" && cur.id === currentQuizWord()?.id) playListeningSentenceThenWord();
    }, 160);
  }
}

function firstAvailableAccent(w) {
  const order = J.listenAccent === "uk" ? ["uk", "us"] : ["us", "uk"];
  for (const k of order) {
    const info = accentInfo(w, k);
    if (info.avail) return info;
  }
  return { avail: false, url: "", accent: J.listenAccent === "uk" ? "uk" : "us", term: w?.term || "" };
}

// 提前缓存听词认词接下来几个词的「整句 + 单词」发音：页面一进入（包括引导页）就开始下载，
// 真正出现单词时基本直接从缓存/预加载元素播放，不需要等网络往返。
//
// 缓存结构（前端资源缓存，不是业务状态；业务状态仍以后端 state 为准）：
//   两级命中链：① 内存 Map（已建好的 Audio 元素，已解码）→ ② 浏览器 HTTP 缓存（immutable + 长 max-age）
//   每个单元按「资源 URL」去重，按「词」组织优先级：当前词 > 当前词后第 1 个 > 第 2 个 > 第 3 个 ...
//   预取窗口 = 当前词 + 后面 AUDIO_PREFETCH_AHEAD-1 个（默认 4 个词：整句 + 单词音频）。
const AUDIO_PREFETCH_AHEAD = 4; // 当前词 + 后面 3 个词（整句 + 单词）
const PREFETCH_CONCURRENCY = 3; // 同时在飞的预取请求上限，防止把带宽挤爆

// 当前单词在视频里出现的句子（优先取第一个带音频切片的上下文）
function listeningSentenceFor(w) {
  const ctxs = (w && w.contexts) || [];
  const sents = J.state?.sentences || [];
  if (!ctxs.length || !sents.length) return null;
  const byIdx = new Map(sents.map((x) => [x.idx, x]));
  for (const c of ctxs) {
    const s = byIdx.get(c.sentence_idx);
    if (s && (s.clip_audio_url || s.clip_url)) return s;
  }
  return null;
}

function sentenceAudioUrl(w) {
  const s = listeningSentenceFor(w);
  return s ? withMediaToken(s.clip_audio_url || s.clip_url || "") : "";
}

// Primary audio-only slice + mp4 video slice as fallback (m4a may be missing / unsupported).
function sentenceAudioPair(w) {
  const s = listeningSentenceFor(w);
  if (!s) return { audio: "", fallback: "" };
  return {
    audio: withMediaToken(s.clip_audio_url || s.clip_url || ""),
    fallback: withMediaToken(s.clip_url || ""),
  };
}

// 把原句里的目标词高亮出来（听写时点「查看原句」看到的那一句）。
function highlightSentenceTerm(text, term) {
  const safeText = esc(text || "");
  const t = (term || "").trim();
  if (!t) return safeText;
  const pattern = esc(t).replace(/[.*+?^${}()|[\]\\]/g, "\\$&").replace(/\s+/g, "\\s+");
  try {
    return safeText.replace(new RegExp(`(${pattern})`, "gi"), '<mark class="lso-hl">$1</mark>');
  } catch (e) {
    return safeText;
  }
}

// 当前要预取的锚点词：renderQuiz 刚渲染出来的词（preview 词或服务端队头）。
function prefetchAnchorId() {
  const q = (J.state?.listening && J.state.listening.queue) || [];
  return J._prefetchAnchorId || q[0] || null;
}

// 围绕「当前显示的词」向后展开窗口：当前词 + 后面 AUDIO_PREFETCH_AHEAD-1 个词。
// 每个词只带自己的整句切片 + 单词发音（资源 URL 去重，已缓存的不再重复请求）。
function listeningPrefetchUnits() {
  const s = J.state;
  if (!s || s.stage !== "listening") return [];
  const queue = (s.listening && s.listening.queue) || [];
  if (!queue.length) return [];
  const byId = new Map((s.words || []).map((w) => [w.id, w]));
  const anchor = prefetchAnchorId();
  const start = anchor ? queue.indexOf(anchor) : 0;
  const ids = [];
  if (start >= 0) {
    for (let i = start; i < queue.length && ids.length < AUDIO_PREFETCH_AHEAD; i++) ids.push(queue[i]);
    for (let i = 0; i < start && ids.length < AUDIO_PREFETCH_AHEAD; i++) ids.push(queue[i]);
  } else {
    for (let i = 0; i < queue.length && ids.length < AUDIO_PREFETCH_AHEAD; i++) ids.push(queue[i]);
  }
  const units = [];
  for (const id of ids) {
    const w = byId.get(id);
    if (!w) continue;
    const sent = listeningSentenceFor(w);
    const urls = [];
    if (sent) {
      const clip = withMediaToken(sent.clip_audio_url || sent.clip_url || "");
      if (clip) urls.push(clip);
      // 音频切片缺失时，整句音频退化为 mp4 视频切片（和播放时的 fallback 一致）。
      const fb = withMediaToken(sent.clip_url || "");
      if (!(sent.clip_audio_url) && fb && fb !== clip) urls.push(fb);
    }
    const pick = firstAvailableAccent(w);
    if (pick.avail && pick.url) urls.push(pick.url);
    if (urls.length) units.push({ wordId: id, urls });
  }
  return units;
}

// 预取队列：按「词单元」排队，每个单元内先下载整句再下载单词（播放顺序 = 下载顺序）。
// 单元按当前锚点重排：已经在飞的保留（下载不会中途取消），未开始的重新按新顺序排队。
const _prefetchUnits = [];
let _prefetchInFlight = 0;
const _prefetchInFlightUrls = new Set();

// 判断 URL 是否已命中内存预加载池或已成功预取过（避免同一资源重复排进队列）。
const _prefetchDoneUrls = new Set();
const _prefetchFailedUrls = new Map(); // url -> 失败时间戳（TTL 内不重试，避免坏链接反复拖慢队列）
const PREFETCH_FAIL_TTL = 60 * 1000;
function listeningUrlCached(url) {
  if (!url) return true;
  if (_prefetchDoneUrls.has(url)) return true;
  const failedAt = _prefetchFailedUrls.get(url);
  if (failedAt && Date.now() - failedAt < PREFETCH_FAIL_TTL) return true;
  return false;
}

function enqueuePrefetch(units) {
  const next = [];
  for (const unit of units || []) {
    const urls = (unit.urls || []).filter((u) => u && !listeningUrlCached(u) && !_prefetchInFlightUrls.has(u) && !preloadedAudioHas(u));
    if (urls.length) next.push({ wordId: unit.wordId, urls });
  }
  // 原地更新（而不是整体替换）：正在飞的 pumpPrefetch 持有的是同一个数组引用，
  // 替换会让它继续跑旧任务，新窗口的预取要等旧任务跑完才生效。
  _prefetchUnits.length = 0;
  _prefetchUnits.push(...next);
  pumpPrefetch();
}

// 正在下载的元素（取消预取时 pause + 释放，未完成的请求随之取消，不再占慢链路带宽）。
const _prefetchEls = new Map(); // url -> Audio

function cancelPrefetchInFlight() {
  for (const [url, audio] of Array.from(_prefetchEls.entries())) {
    try { audio.pause(); audio.removeAttribute("src"); audio.load(); } catch (e) { /* noop */ }
    _prefetchEls.delete(url);
  }
  _prefetchInFlightUrls.clear();
  _prefetchInFlight = 0;
}

function pumpPrefetch() {
  while (_prefetchInFlight < PREFETCH_CONCURRENCY && _prefetchUnits.length) {
    const unit = _prefetchUnits[0];
    if (!unit.urls.length) { _prefetchUnits.shift(); continue; }
    const url = unit.urls.shift();
    if (listeningUrlCached(url) || _prefetchInFlightUrls.has(url)) continue;
    if (preloadedAudioHas(url)) { _prefetchDoneUrls.add(url); continue; } // 已在池里（下载中或已完成）：不重复发
    _prefetchInFlight += 1;
    _prefetchInFlightUrls.add(url);
    let settled = false;
    const done = (ok) => {
      if (settled) return;
      settled = true;
      _prefetchInFlight = Math.max(0, _prefetchInFlight - 1);
      _prefetchInFlightUrls.delete(url);
      if (ok) { _prefetchDoneUrls.add(url); _prefetchFailedUrls.delete(url); }
      else { _prefetchFailedUrls.set(url, Date.now()); }
      pumpPrefetch();
    };
    const audio = preloadAudioUrl(url);
    if (audio) {
      // 已经可播（复用的历史元素/极快命中）：立刻算完成，不占配额。
      if (audio.readyState >= 2) { _prefetchDoneUrls.add(url); done(true); continue; }
      _prefetchEls.set(url, audio);
      const clear = () => {
        if (_prefetchEls.get(url) === audio) _prefetchEls.delete(url);
        _prefetchInFlightUrls.add(url); // 仍在下载：播放时若命中池元素也不重复下载
      };
      const onPlayable = () => {
        if (_prefetchEls.get(url) === audio) _prefetchEls.delete(url);
        _prefetchInFlightUrls.delete(url); // 可播即释放 URL，播放时立刻能命中
        done(true);
      };
      audio.addEventListener("canplaythrough", onPlayable, { once: true });
      audio.addEventListener("loadeddata", clear, { once: true });
      audio.addEventListener("error", () => { clear(); _prefetchInFlightUrls.delete(url); done(false); }, { once: true });
    }
    // 兜底：即使事件不触发（已缓存/被忽略），也要释放配额，避免队列卡死。
    setTimeout(() => done(audio ? audio.readyState >= 2 : false), 15000);
  }
}

function prefetchListeningAudio() {
  if (J.stopped) return;
  enqueuePrefetch(listeningPrefetchUnits());
}

function syncAudioPrefetch() {
  if (J.stopped) return;
  const s = J.state;
  const inListening = !!s && s.stage === "listening" && J.mode !== "done" && J.mode !== "summary";
  if (inListening) prefetchListeningAudio();
  else cancelPrefetchAll();
}

// 离开听词环节：取消未开始的预取请求，释放内存池，避免拖慢后面的逐句精听/复述。
function cancelPrefetchAll() {
  _prefetchUnits.length = 0;
  cancelPrefetchInFlight();
  clearPreloadedAudio();
}

// 听词认词的标准顺序：先播放整句（视频原声切片），整句结束后自动播放单词发音。
// 听词认词的音频互斥：同一时刻只播放一个（单词 / 整句）。点其中一个会立刻停掉另一个。
function stopAllListeningAudio() {
  try { stopPronunciation(); } catch (e) { /* noop */ }
  try { stopClipAudio(); } catch (e) { /* noop */ }
  const orb = view().querySelector("#listenOrb");
  if (orb) orb.classList.add("paused");
  const sent = view().querySelector("#listenSentenceBtn");
  if (sent) { sent.classList.remove("playing"); sent.setAttribute("aria-pressed", "false"); }
}

// 当前界面显示的词：提交后会先乐观预览下一个词，此时 J.state.listening.current 仍是服务端旧队头。
// 播放/判定/自动播放都必须以「界面显示词」为准，否则会出现词已换、音频还在播旧词的问题。
function currentQuizWord() {
  return (J.previewNextWord && J.previewNextWord.next) || J.state?.listening?.current || null;
}

// 小喇叭按钮和自动播放都走这里；点大圆按钮则只重播单词。
function playListeningSentenceThenWord() {
  const cur = currentQuizWord();
  if (!cur) return;
  const pair = sentenceAudioPair(cur);
  const sentBtn = view().querySelector("#listenSentenceBtn");
  if (!pair.audio) { playListeningAudio(); return; }
  stopAllListeningAudio(); // 整句开始前停掉正在播的单词
  const orb = view().querySelector("#listenOrb");
  if (orb) orb.classList.add("paused");
  if (sentBtn) { sentBtn.classList.add("playing"); sentBtn.setAttribute("aria-pressed", "true"); }
  const endSentence = () => {
    if (sentBtn) { sentBtn.classList.remove("playing"); sentBtn.setAttribute("aria-pressed", "false"); }
    if (J.stopped || J.mode !== "quiz-listening") return;
    // 整句结束后接着播单词；若用户已切到别的操作（如查看单词/退出），就不再打扰。
    if (currentQuizWord()?.id === cur.id) playListeningAudio();
  };
  const failSentence = () => {
    if (sentBtn) { sentBtn.classList.remove("playing"); sentBtn.setAttribute("aria-pressed", "false"); }
    if (J.stopped || J.mode !== "quiz-listening") return;
    toast("整句音频暂时播不了，先播单词发音", "err", 2600);
    if (currentQuizWord()?.id === cur.id) playListeningAudio();
  };
  // 命中预取池里已下载好的整句音频就直接播它（省一次网络往返 + 解码），
  // 拍平为普通 <audio> 再交给 playClipAudio：不改变它错误时的 fallback 行为。
  // 注意：先只取「池里已下载完成」的元素；如果元素没就绪（readyState<2）就传 null，
  // 让 playClipAudio 走标准网络/缓存播放路径（否则池元素 pause 后 play 可能被拒）。
  const pooled = pair.audio ? takePreloadedAudio(pair.audio) : null;
  playClipAudio({
    url: pair.audio,
    element: pooled,
    fallbackUrl: pair.fallback && pair.fallback !== pair.audio ? pair.fallback : null,
    onStart() { if (sentBtn) sentBtn.classList.add("playing"); },
    onEnd: endSentence,
    onError: failSentence,
  });
}

function playListeningAudio() {
  const cur = currentQuizWord();
  if (!cur) return;
  stopAllListeningAudio(); // 单词开始前停掉正在播的整句
  const orb = view().querySelector("#listenOrb");
  if (orb) orb.classList.remove("paused");
  const pick = firstAvailableAccent(cur);
  if (!pick.avail) return;
  playPronunciation({
    url: pick.url, accent: pick.accent, text: cur.term, btn: null, usePreload: true,
    onStart() { const o = view().querySelector("#listenOrb"); if (o) o.classList.remove("paused"); },
    onEnd() { const o = view().querySelector("#listenOrb"); if (o && J.mode === "quiz-listening") o.classList.add("paused"); },
  });
}

// 提交判定：前端只负责「展示 + 立即反馈」，队列/去重/顺序全部由后端负责。
// 点选两组判断后立刻发请求，同时显示一个轻量 loading；服务端返回的 state 直接渲染下一题。
// client_id 只是让后端识别「同一次提交」的幂等键（重试/双击不会重复计分），不做本地排队。
let _clientIdSeq = 0;
function newClientId() {
  _clientIdSeq += 1;
  return `c${Date.now().toString(36)}_${_clientIdSeq}_${Math.random().toString(36).slice(2, 8)}`;
}

// 只读地算出「下一个要显示的词」（纯展示预览，不修改 state）。
// 需要支持「链式预览」：连续答两道题时，第二次要在第一次预览的基础上继续往后推。
function previewNextWord(currentId, passed) {
  const st = J.state?.listening;
  const base = Array.isArray(st?.queue) ? st.queue : [];
  // 从已经预览走掉的部分之后开始算（链式）
  const consumed = new Set((J.previewNextWord && J.previewNextWord.consumedIds) || []);
  let q = base.filter((id) => !consumed.has(id));
  // 把「还没被服务端确认、但已经被预览走」的已答词从队首去掉
  const pendingIds = new Set(Object.keys(J.answersInFlight || {}).map((x) => Number(x)));
  q = q.filter((id) => !pendingIds.has(id));
  const idx = q.indexOf(currentId);
  let rest;
  if (idx >= 0) rest = q.slice(idx + 1);
  else rest = q.slice(); // 已不在本地队列（例如预览词被消费）→ 取剩下的
  if (!passed) rest.push(currentId);
  if (!rest.length) return { next: null, empty: true, consumedIds: [...consumed, currentId] };
  const byId = new Map((J.state?.words || []).map((w) => [w.id, w]));
  return {
    next: byId.get(rest[0]) || null,
    empty: false,
    consumedIds: [...consumed, currentId],
  };
}

function submitWordJudgement() {
  // 用「界面当前显示的词」提交：提交后的预览态下显示的是下一个词，要按它来提交
  const cur0 = currentQuizWord();
  if (J.submittingId && cur0 && J.submittingId === cur0.id) return;
  const cur = cur0;
  if (!cur || J.wordHeard === null || J.wordSeen === null) return;
  stopPronunciation();
  const heard = J.wordHeard, seen = J.wordSeen;
  const wordId = cur.id;
  const sessionId = J.sessionId;
  J.answerError = "";

  const clientId = newClientId();
  // 纯展示的乐观 preview：只影响显示（下一个词），不改 J.state / 队列；
  // 服务端返回后再以服务端 state 为准。队列/顺序/幂等/阶段切换全在后端。
  const prev = previewNextWord(cur.id, heard && seen);
  J.answersInFlight = Object.assign({}, J.answersInFlight || {}, { [wordId]: cur.term || "" });
  J.pendingAnswer = { wordId, term: cur.term || "", count: Object.keys(J.answersInFlight).length, startedAt: Date.now() };
  J.submittingId = wordId; // 只锁当前词，下一个预览词仍可作答
  J.previewNextWord = prev || { next: null, empty: true, consumedIds: [...((J.previewNextWord && J.previewNextWord.consumedIds) || []), wordId] };
  // 立刻把界面切到下一个词（不等服务端响应）：新词清空判定状态、回到 listen 步骤，并自动播放。
  J.wordFor = null; J.wordStep = "listen"; J.wordHeard = null; J.wordSeen = null; J.sentOpen = false;
  render();

  post(`/journey/${sessionId}/listening/answer`, {
    word_id: wordId, passed: heard && seen, heard, seen, client_id: clientId,
  }).then((resp) => {
    if (J.stopped || J.sessionId !== sessionId) return;
    if (J.answersInFlight) { delete J.answersInFlight[wordId]; }
    const left = Object.keys(J.answersInFlight || {}).length;
    J.pendingAnswer = left > 0 ? { wordId, term: "", count: left, startedAt: Date.now() } : null;
    if (J.submittingId === wordId) J.submittingId = null;
    if (J.answersInFlight && Object.keys(J.answersInFlight).length === 0) {
      applyListeningAnswer(resp, { wordId, heard, seen });
    }
    // 还有在飞的提交：先不覆盖界面（保持预览），等最后一条返回统一以服务端 state 为准
  }).catch((err) => {
    if (J.stopped || J.sessionId !== sessionId) return;
    if (J.answersInFlight) { delete J.answersInFlight[wordId]; }
    const left = Object.keys(J.answersInFlight || {}).length;
    J.pendingAnswer = left > 0 ? { wordId, term: "", count: left, startedAt: Date.now() } : null;
    J.previewNextWord = null;
    if (J.submittingId === wordId) J.submittingId = null;
    J.answerError = err?.message || "提交失败，请重试";
    if (isStateConflict(err)) { resyncAfterConflict(); return; }
    toast(J.answerError, "err", 3200);
    // 失败时以服务端为准：拉最新 state，用户可重试（幂等键保证不会重复计分）。
    refreshState().then(() => { if (!J.stopped) render(); });
  });
}

// 正常响应：合并服务端 state、提示结果、必要时切阶段。
// 提交与播放是两路独立异步流程：若服务端队头与当前界面预览词一致，静默合并 state 与计数，
// 不重建 DOM、不碰正在播的音频；只有队头不一致或切阶段时才切词重渲染。
function applyListeningAnswer(resp, { heard, seen }) {
  if (J.stopped) return;
  const serverCur = resp.state?.listening?.current || null;
  const serverCurId = serverCur ? serverCur.id : null;
  const shownId = currentQuizWord()?.id || null;
  const sameWord = !resp.stage_changed && !!serverCurId && serverCurId === shownId;
  J.state = resp.state;
  J.previewNextWord = null;
  J.busy = false;
  // 下一个词已进入队列头部，趁现在预取再往后的词
  prefetchListeningAudio();
  if (resp.stage_changed) {
    J.vstep = "sentence"; J.sIdx = firstIncompleteSentence(); J.mode = "video";
    render();
    window.scrollTo({ top: 0, behavior: "instant" });
    toast("听词认词完成，开始逐句精听");
    return;
  }
  const cycles = resp.repeat_cycles || 2;
  if (resp.passed) {
    toast("通过：听懂了，也看懂了");
  } else if (heard && seen) {
    const remain = resp.repeat_remaining ?? 1;
    toast(`听懂了也看懂了，还需再通过 ${remain} 次`);
  } else {
    const reasons = [];
    if (!heard) reasons.push("没听清");
    if (!seen) reasons.push("没看懂");
    const note = resp.auto_added_to_wordbook ? "已加入单词本" : "已在单词本中";
    toast(`${reasons.join(" + ")} · ${note}，本轮再出现 ${cycles} 次`);
  }
  if (sameWord) {
    // 队头与预览一致：只更新计数与进度条，不重建按钮/不打断播放。
    const info = resp.state?.listening || {};
    const total = info.total || resp.state?.total_words || 0;
    const pct = Math.round((info.passed / Math.max(1, total)) * 100);
    const repeatHint = serverCur?.listening?.repeat_remaining > 0 ? ` · 还需再通过 ${serverCur.listening.repeat_remaining} 次` : "";
    const counter = view().querySelector(".stage-counter");
    if (counter) counter.textContent = `已通过 ${info.passed} / ${total} · 待通过 ${info.remaining}${repeatHint}`;
    const bar = view().querySelector(".stage-progress span");
    if (bar) bar.style.width = `${pct}%`;
    return;
  }
  J.wordFor = null; J.wordStep = "listen"; J.wordHeard = null; J.wordSeen = null; J.sentOpen = false;
  render();
}

// 提交失败（网络/服务端暂时不可用）时，不重放本地状态，直接拉一次服务端最新状态；
// 如果服务端没收到这次提交（还是这个词在队头），用户可重新选择。
async function resyncAfterConflictSoft(failedWordId) {
  try {
    const fresh = await get(`/journey/${J.sessionId}`);
    if (J.stopped) return;
    J.state = fresh;
    J.busy = false;
    J.wordStep = "listen"; J.wordFor = null; J.wordHeard = null; J.wordSeen = null;
    J.transitionNext = null;
    J.vstep = "sentence";
    J.sIdx = 0;
    J.sPlaying = false; J.sSpeedOpen = false;
    J.clipMedia = null;
    J.sumError = "";
    decideInitialMode();
    render();
  } catch (e) {
    J.busy = false;
    render();
  }
}

function renderFlash() {
  const f = J.flash || { text: "通过！", sub: "进入下一个" };
  shell(`<div class="quiz-zone"><div class="flash-ok">
    <div class="ok-orb">${icon("check")}</div>
    <strong>${esc(f.text)}</strong><small>${esc(f.sub)}</small>
  </div></div>`);
}

function renderReveal() {
  const w = J.reveal;
  const stage = J.revealMode || (J.state.stage === "listening" ? "listening" : "recognition");
  if (!w) { J.mode = stage === "listening" ? "quiz-listening" : "quiz-recognition"; render(); return; }
  const isListening = stage === "listening";
  const info = J.state[stage] || {};
  const total = info.total || J.state.total_words;
  const pct = Math.round((info.passed / Math.max(1, total)) * 100);
  const ctxText = (w.contexts || [])[0]?.text_en || "";
  // After a failed answer, passed count hasn't changed; remaining includes requeued word.
  shell(`
    <div class="stage-kicker">
      <div class="kicker-left"><span class="kicker-pill">${isListening ? "STEP 01 · 听力考试" : "STEP 02 · 单词背诵"}</span><span class="small muted">${isListening ? "先记住它，稍后再考一次" : "先记住它，稍后再认一次"}</span></div>
      <span class="stage-counter">已通过 ${info.passed} / ${total} · 待通过 ${info.remaining}</span>
    </div>
    <div class="stage-progress"><span style="width:${pct}%"></span></div>
    <div class="quiz-zone">
      <div class="dots-row" style="margin-bottom:14px">${dotsHtml(stage, null)}</div>
      <div class="reveal-card">
        <span class="reveal-badge">${icon("rotate")} ${isListening ? "没听清 · 看看答案" : "不认识 · 看看答案"}</span>
        ${w.in_wordbook ? `<span class="badge ok auto-book" id="autoBookBadge">${icon("bookmark")} 不认识 · 已自动加入单词本</span>` : ""}
        <button type="button" class="reveal-word word-term-btn" data-word-card="${esc(w.term)}" data-word-type="${esc(w.item_type || "word")}" data-video-id="${esc(J.state?.video?.id || "")}" title="点击查看释义、例句并加入单词本">${esc(w.term)}</button>
        <div class="reveal-ipa">${esc(w.ipa || "")} ${(w.tag_labels || []).join(" · ")}</div>
        ${pronButtons(w)}
        ${contextMeaningHtml(w)}
        ${w.en_def ? `<div class="reveal-endef" lang="en">${esc(w.en_def)}</div>` : ""}
        ${usageHtml(w)}
        ${ctxText ? `<div class="reveal-context">“${highlightTerm(ctxText, w.term)}”</div>` : ""}
        ${w.confusables ? `<div class="reveal-confuse">${confusableHtml(w.confusables)}</div>` : ""}
        <div><span class="requeue-note">${icon("rotate")} 已放到本轮末尾，稍后会再次出现</span></div>
        <div class="reveal-actions">
          <button class="btn lg" id="revealNextBtn" type="button">记住了，继续 ${icon("arrowRight")}</button>
          <button class="btn outline" id="revealExpandBtn" type="button">${icon("bookOpen")} 扩展笔记 · 语气 / 搭配 / 例句</button>
        </div>
      </div>
      <div class="quiz-foot">${isListening ? "下一题会重新只播放发音" : "下一题会显示新的单词"}</div>
    </div>`);
  view().querySelector("#revealNextBtn").addEventListener("click", () => {
    J.reveal = null;
    J.mode = isListening ? "quiz-listening" : "quiz-recognition";
    render();
  });
  const expandBtn = view().querySelector("#revealExpandBtn");
  if (expandBtn) expandBtn.addEventListener("click", () => {
    openWordDetail(w.term, { itemType: w.item_type, videoId: J.state?.video?.id || "" });
  });
}

/* ============================================================ TRANSITIONS ============================================================ */
function renderTransition() {
  const s = J.state;
  const next = J.transitionNext || (s.stage === "recognition" ? "recognition" : s.stage === "video" ? "video" : "recognition");
  const stats = s.stats || {};
  if (next === "recognition") {
    const fromListening = s.stage === "recognition" && (stats.listening_passed || 0) > 0;
    shell(`<div class="intro-wrap">
      <div class="intro-orb coral">${icon("book")}</div>
      <span class="eyebrow">${fromListening ? "STAGE CLEAR · 听力考试完成" : "STEP 02 · 单词背诵"}</span>
      <h2>${fromListening ? "听力考试完成，接下来看拼写。" : "看拼写，判断你是否认识。"}</h2>
      <p>${fromListening ? "你已经通过了本轮所有单词的听力测试。现在换一种方式检验：不播放发音，只看单词拼写，判断自己是否认识它。" : "这一关只显示单词拼写，不播放发音。认识就通过；不认识会显示音标、发音和释义，并放到本轮末尾再出现一次。"}</p>
      <div class="intro-stats">
        <div><strong>${stats.listening_first_try || 0}</strong><span>首听通过</span></div>
        <div><strong>${stats.listening_misses || 0}</strong><span>重复听次数</span></div>
        <div><strong>${s.total_words}</strong><span>本轮单词</span></div>
      </div>
      <div class="intro-rules">
        <div class="intro-rule">${icon("check")}<span><strong>认识</strong> → 这个词本轮不再出现。</span></div>
        <div class="intro-rule">${icon("rotate")}<span><strong>不认识</strong> → 显示音标、发音和中文释义，并放到本轮末尾重新排队。</span></div>
      </div>
      <button class="btn lg" id="enterRecognitionBtn" type="button">${icon("bookOpen")} 开始单词背诵</button>
      <button class="btn ghost sm skip-link" id="skipRecognitionBtn" type="button">${icon("skipForward")} 跳过单词背诵，直接精听视频</button>
    </div>`);
    view().querySelector("#enterRecognitionBtn").addEventListener("click", () => { J.mode = "quiz-recognition"; render(); });
    view().querySelector("#skipRecognitionBtn").addEventListener("click", () => skipStage("recognition", {
      confirmTitle: "跳过单词背诵？", confirmMessage: "跳过后会直接进入「无字幕精听」环节，之后可以重新开始再背单词。",
    }));
    return;
  }
  // next === video
  shell(`<div class="intro-wrap">
    <div class="intro-orb dark">${icon("eyeOff")}</div>
    <span class="eyebrow">STAGE CLEAR · 词汇热身完成</span>
    <h2>关掉字幕，只用耳朵听。</h2>
    <p>接下来这条视频<strong>不会显示任何字幕</strong>。你会按四个小步骤把这段音频听透——第一遍可能只能抓住几个词，这很正常，坚持听完。</p>
    <div class="intro-rules">
      <div class="intro-rule">${icon("volume")}<span><strong>① 盲听 1.0×：</strong>先按原速完整听一遍，不看字幕。</span></div>
      <div class="intro-rule">${icon("headphones")}<span><strong>② 慢听 0.75×：</strong>语速降到 0.75× 抓关键词；如果觉得适应，可以直接跳过。</span></div>
      <div class="intro-rule">${icon("list")}<span><strong>③ 逐句精听：</strong>每句自动先 0.75×、再 1.0×，听完两遍才显示原文。</span></div>
      <div class="intro-rule">${icon("check")}<span><strong>④ 全片回顾：</strong>最后再按 1.0× 无字幕完整听一遍，然后进入英文复述。</span></div>
    </div>
    <div class="intro-stats">
      <div><strong>${stats.recognition_first_try || 0}</strong><span>首认通过</span></div>
      <div><strong>${s.total_words}</strong><span>已热身单词</span></div>
      <div><strong>${fmtDuration(playbackDuration(s))}</strong><span>${s.segment ? `${esc(s.segment.label)}时长` : "视频时长"}</span></div>
    </div>
    <button class="btn lg lime" id="enterVideoBtn" type="button">${icon("eyeOff")} 开始盲听（字幕关闭）</button>
    <button class="btn ghost sm skip-link" id="skipVideoIntroBtn" type="button">${icon("skipForward")} 跳过无字幕精听，直接去英文复述</button>
  </div>`);
  view().querySelector("#enterVideoBtn").addEventListener("click", () => {
    J.mode = "video"; J.vstep = null; J.sIdx = firstIncompleteSentence(); render();
  });
  view().querySelector("#skipVideoIntroBtn").addEventListener("click", () => skipStage("video", {
    confirmTitle: "跳过无字幕精听？", confirmMessage: "跳过后会直接进入「英文复述」环节；逐句精听之后仍可在课程页回看。",
  }));
}

/* ============================================================ SENTENCE STAGE ============================================================ */
function firstIncompleteSentence() {
  const completed = new Set((J.state.video_progress?.sentence?.completed) || []);
  const total = J.state.sentence_count ?? (J.state.sentences || []).length ?? 0;
  for (let i = 0; i < total; i++) if (!completed.has(i)) return i;
  return 0;
}

function nextSentenceIndex(currentIdx) {
  const completed = new Set(J.state.video_progress?.sentence?.completed || []);
  const total = J.state.sentence_count ?? (J.state.sentences || []).length ?? 0;
  for (let i = currentIdx + 1; i < total; i++) if (!completed.has(i)) return i;
  for (let i = 0; i < total; i++) if (!completed.has(i)) return i;
  return currentIdx;
}

async function completeVideoStep(step, skipped, extra = {}) {
  if (J.busy) return;
  J.busy = true;
  try {
    const resp = await post(`/journey/${J.sessionId}/video/step`, { step, skipped, ...extra });
    if (J.stopped) return;
    J.state = resp;
    J.busy = false;
    if (J.state.stage === "summary") {
      J.vstep = null; J.mode = "summary"; J.sumPhase = J.sumText ? "transcribed" : "idle"; render(); return;
    }
    J.vstep = "sentence";
    J.sIdx = nextSentenceIndex(J.sIdx);
    render();
  } catch (err) {
    J.busy = false;
    if (isStateConflict(err)) { await resyncAfterConflict(); return; }
    toast(err.message || "进度保存失败，请重试", "err");
    render();
  }
}

async function addPhraseFromSentence(btn, sentence) {
  if (!btn || btn.disabled || btn.dataset.busy) return;
  const term = (btn.dataset.phraseAdd || "").trim();
  if (!term) return;
  const old = btn.innerHTML;
  btn.dataset.busy = "1";
  btn.disabled = true;
  try {
    const resp = await post("/wordbook", {
      term,
      item_type: "phrase",
      ipa: btn.dataset.phraseIpa || "",
      meaning_zh: btn.dataset.phraseZh || "",
      contexts: sentence ? [{ text_en: sentence.text_en, text_zh: sentence.text_zh || "" }] : [],
      source_video_id: J.state?.video?.id || null,
    });
    btn.classList.add("done");
    btn.innerHTML = icon("check");
    btn.title = "已在单词本";
    const entry = resp.entry || {};
    window.dispatchEvent(new CustomEvent("lingua:wordbook-added", {
      detail: {
        term: entry.term || term, lemma: entry.lemma || "", term_key: entry.lemma_key || term.toLowerCase(),
        item_type: "phrase", entry, added: resp.added, existing: resp.existing,
      },
    }));
    toast(resp.added ? `已加入单词本：${entry.term || term}` : `单词本里已有：${entry.term || term}`);
  } catch (err) {
    btn.disabled = false;
    btn.innerHTML = old;
    delete btn.dataset.busy;
    toast(err.message || "加入单词本失败", "err");
  }
}

function renderVideoStage() {
  // The "video" stage is now only the sentence-by-sentence step (no whole-video blind/review steps).
  J.vstep = "sentence";
  renderSentenceStep();
}

function renderSentenceStep() {
  const s = J.state;
  const sentences = s.sentences || s.video.sentences || [];
  const total = sentences.length || s.sentence_count || 0;
  const completed = new Set(J.state.video_progress?.sentence?.completed || []);
  if (!total) { completeVideoStep("sentence", false, { skip_remaining: true }); return; }
  if (J.sIdx == null || J.sIdx < 0 || J.sIdx >= total) J.sIdx = firstIncompleteSentence();
  const idx = J.sIdx;
  const sentence = sentences[idx];
  const videoId = s.video?.id || "";
  const rate = J.sRate || 1;
  const masked = J.sMasked !== false;
  const audioUrl = withMediaToken(sentence.clip_audio_url || sentence.clip_url || "");
  const isLast = idx + 1 >= total;
  const pct = Math.round((completed.size / Math.max(1, total)) * 100);
  const rates = [0.75, 1, 1.25];

  const subtitleInner = (isMasked) => isMasked
    ? `<div class="sub-masked" id="subMaskedBox">${icon("eyeOff")}<span>字幕已遮挡</span><small>想核对时，点上方「显示字幕」或直接点这里</small></div>`
    : `<div class="sub-shown">
        <div class="s-en" lang="en">${annotatedEnglishHtml(sentence, { videoId, withTools: true })}</div>
        ${zhLineHtml(sentence, { videoId })}
        ${(sentence.terms || []).length ? `<div class="s-terms">${(sentence.terms || []).map((t) => termChipHtml(t, { videoId })).join("")}</div>` : ""}
      </div>`;

  shell(`
    <div class="video-stage-head sstep-title-row">
      <div><h2>逐句精听 <span class="badge" id="sstepCounter">第 ${idx + 1} / ${total} 句</span></h2></div>
      <button class="btn ghost sm" id="skipAllSentencesBtn" type="button">${icon("skipForward")} 跳过逐句，去英文复述</button>
    </div>
    <div class="stage-progress sstep-progress" role="progressbar" aria-valuemin="0" aria-valuemax="${total}" aria-valuenow="${completed.size}" aria-label="逐句精听进度"><span style="width:${pct}%"></span></div>
    <div class="sstep" id="sentenceStep">
      <div class="sstep-player sstep-audio-player">
        ${audioUrl
          ? `<audio id="jClipAudio" class="sstep-audio" preload="auto" src="${esc(audioUrl)}"></audio>
             <div class="sstep-audio-card" id="sstepAudioCard" role="button" tabindex="0" aria-label="播放本句音频">
               <span class="sstep-audio-ico">${icon("headphones")}</span>
               <div class="sstep-audio-meta"><strong>第 ${idx + 1} 句 · 纯音频精听</strong>
               <small id="sstepAudioState">点击播放本句</small></div>
             </div>`
          : `<div class="sstep-noclip">${icon("alert")}<span>本句暂无音频切片，可到课程页查看完整视频。</span></div>`}
        <div class="sstep-speed" id="sstepSpeed">
          <button class="sstep-speed-btn" id="sstepSpeedBtn" type="button" title="切换语速">${rateLabel(rate)} ${icon("chevronDown")}</button>
          <div class="sstep-speed-menu" id="sstepSpeedMenu">
            ${rates.map((r) => `<button type="button" class="${r === rate ? "active" : ""}" data-rate="${r}">${rateLabel(r)}${r === 0.75 ? " 慢速" : r === 1 ? " 原速" : " 快速"}</button>`).join("")}
          </div>
        </div>
      </div>
      <div class="sstep-controls" role="group" aria-label="句子控制">
        <button class="btn outline sm" id="sstepPrevBtn" type="button" ${idx <= 0 ? "disabled" : ""}>${icon("arrowLeft")} 上一句</button>
        <button class="btn soft sm" id="sstepReplayBtn" type="button">${icon("rotate")} 重播本句</button>
        <button class="btn sm" id="sstepNextBtn" type="button">${isLast ? `完成逐句 ${icon("check")}` : `下一句 ${icon("arrowRight")}`}</button>
      </div>
      <div class="sstep-sub" id="sstepSub" data-state="${masked ? "masked" : "shown"}">
        <div class="sstep-sub-head">
          <span class="sstep-sub-title">${icon("list")} 字幕</span>
          <div class="sstep-sub-toggle" role="group" aria-label="字幕遮挡">
            <button type="button" class="${masked ? "active" : ""}" data-submask="1" aria-pressed="${masked}">${icon("eyeOff")} 遮挡字幕</button>
            <button type="button" class="${masked ? "" : "active"}" data-submask="0" aria-pressed="${!masked}">${icon("eye")} 显示字幕</button>
          </div>
        </div>
        <div id="sDisplay">${subtitleInner(masked)}</div>
      </div>
    </div>`, { flush: true, compact: true });

  const stepEl = view().querySelector("#sentenceStep");
  const a = view().querySelector("#jClipAudio");
  J.clipMedia = null;
  // 预取下一句的音频切片，点击「下一句」时少等一次网络下载（不再下载视频画面）。
  const nextSentence = sentences[idx + 1];
  const nextAudio = nextSentence ? withMediaToken(nextSentence.clip_audio_url || nextSentence.clip_url || "") : "";
  if (nextAudio) {
    try {
      const pa = new Audio();
      pa.preload = "auto";
      pa.src = nextAudio;
      try { pa.load(); } catch (e) { /* noop */ }
      J.nextClipAudio = pa;
    } catch (e) { /* noop */ }
  }
  const center = view().querySelector("#sstepCenter");
  const audioCard = view().querySelector("#sstepAudioCard");
  const audioState = view().querySelector("#sstepAudioState");
  const applyRate = () => { if (a) { try { a.playbackRate = J.sRate; } catch (e) { /* noop */ } } };
  const syncPlayUi = () => {
    const playing = !!a && !a.paused && !a.ended;
    J.sPlaying = playing;
    if (center) center.classList.toggle("hidden", playing);
    if (audioCard) audioCard.classList.toggle("playing", playing);
    if (audioState) audioState.textContent = playing ? "正在播放本句…" : "点击播放本句";
    const rb = view().querySelector("#sstepReplayBtn");
    if (rb) rb.innerHTML = `${icon("rotate")} ${playing ? "重播本句" : "播放本句"}`;
  };
  const togglePlay = () => {
    if (!a) return;
    if (a.ended || a.paused) {
      if (a.ended) { try { a.currentTime = 0; } catch (e) { /* noop */ } }
      applyRate();
      a.play().catch(() => syncPlayUi());
    } else {
      try { a.pause(); } catch (e) { /* noop */ }
    }
  };
  const playFromStart = () => {
    if (!a) return;
    try { a.currentTime = 0; } catch (e) { /* noop */ }
    applyRate();
    a.play().catch(() => syncPlayUi());
  };
  if (a) {
    a.addEventListener("play", applyRate);
    a.addEventListener("play", syncPlayUi);
    a.addEventListener("pause", syncPlayUi);
    a.addEventListener("ended", syncPlayUi);
    // Auto-play the sentence once; if the browser blocks it, the big center button stays clickable.
    setStageTimeout(() => { applyRate(); syncPlayUi(); a.play().catch(() => syncPlayUi()); }, 220);
  }
  if (center) center.addEventListener("click", (e) => {
    if (e.target.closest("#sstepBigPlay") || e.target === center) { e.stopPropagation(); togglePlay(); }
  });
  if (audioCard) {
    audioCard.addEventListener("click", () => togglePlay());
    audioCard.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") { e.preventDefault(); togglePlay(); }
    });
  }

  // Speed selector (bottom-right of the video): 0.75x / 1.0x / 1.25x
  const speedWrap = view().querySelector("#sstepSpeed");
  const speedBtn = view().querySelector("#sstepSpeedBtn");
  const speedMenu = view().querySelector("#sstepSpeedMenu");
  const setRate = (r) => {
    const n = Number(r);
    J.sRate = [0.75, 1, 1.25].includes(n) ? n : 1;
    try { localStorage.setItem("lingua_sentence_rate", String(J.sRate)); } catch (e) { /* noop */ }
    if (speedBtn) speedBtn.innerHTML = `${rateLabel(J.sRate)} ${icon("chevronDown")}`;
    if (speedMenu) speedMenu.querySelectorAll("[data-rate]").forEach((b) => b.classList.toggle("active", Number(b.dataset.rate) === J.sRate));
    if (speedWrap) speedWrap.classList.remove("open");
    applyRate();
    toast(J.sRate === 0.75 ? "已切换 0.75× 慢速" : J.sRate === 1.25 ? "已切换 1.25× 快速" : "已切换 1.0× 原速", "ok", 1100);
  };
  if (speedBtn) speedBtn.addEventListener("click", (e) => {
    e.stopPropagation();
    if (speedWrap) speedWrap.classList.toggle("open");
  });
  if (speedMenu) speedMenu.querySelectorAll("[data-rate]").forEach((b) => b.addEventListener("click", (e) => {
    e.stopPropagation();
    setRate(b.dataset.rate);
  }));

  // Subtitle mask toggle (DOM-in-place update so video playback is not interrupted)
  const applySubMaskUi = () => {
    const maskedNow = J.sMasked !== false;
    view().querySelectorAll("[data-submask]").forEach((b) => {
      const active = (b.dataset.submask === "1") === maskedNow;
      b.classList.toggle("active", active);
      b.setAttribute("aria-pressed", String(active));
    });
    const subCard = view().querySelector("#sstepSub");
    if (subCard) subCard.dataset.state = maskedNow ? "masked" : "shown";
    const box = view().querySelector("#sDisplay");
    if (box) box.innerHTML = subtitleInner(maskedNow);
    const hint = view().querySelector("#sstepSubHint");
    if (hint) hint.textContent = maskedNow ? "先试着盲听，需要核对再显示" : "点击句中单词可查词、加入单词本";
    hydrate(view().querySelector("#sDisplay"));
    try { localStorage.setItem("lingua_sentence_mask", maskedNow ? "1" : "0"); } catch (e) { /* noop */ }
  };
  view().querySelectorAll("[data-submask]").forEach((b) => b.addEventListener("click", () => {
    const wantMasked = b.dataset.submask === "1";
    if (wantMasked === (J.sMasked !== false)) return;
    J.sMasked = wantMasked;
    applySubMaskUi();
  }));

  if (stepEl) stepEl.addEventListener("click", (e) => {
    if (speedWrap && !e.target.closest("#sstepSpeed")) speedWrap.classList.remove("open");
    const addBtn = e.target.closest("[data-phrase-add]");
    if (addBtn) { e.stopPropagation(); addPhraseFromSentence(addBtn, sentence); return; }
    if (e.target.closest("#subMaskedBox")) { J.sMasked = false; applySubMaskUi(); }
  });

  const prevBtn = view().querySelector("#sstepPrevBtn");
  if (prevBtn) prevBtn.addEventListener("click", () => {
    if (J.busy || J.sIdx <= 0) return;
    if (a) { try { a.pause(); } catch (e) { /* noop */ } }
    J.sIdx = J.sIdx - 1;
    render();
  });
  const replayBtn = view().querySelector("#sstepReplayBtn");
  if (replayBtn) replayBtn.addEventListener("click", () => playFromStart());
  const nextBtn = view().querySelector("#sstepNextBtn");
  if (nextBtn) nextBtn.addEventListener("click", () => {
    if (J.busy) return;
    if (a) { try { a.pause(); } catch (e) { /* noop */ } }
    completeVideoStep("sentence", false, { sentence_index: idx });
  });
  const skipBtn = view().querySelector("#skipAllSentencesBtn");
  if (skipBtn) skipBtn.addEventListener("click", async () => {
    if (J.busy) return;
    const ok = await confirmDialog({
      title: "跳过剩余逐句精听？",
      message: "剩余句子会标记为已完成并直接进入「英文复述」；之后仍可以在课程页逐句回看。",
      confirmText: "跳过逐句",
    });
    if (!ok) return;
    if (a) { try { a.pause(); } catch (e) { /* noop */ } }
    J.busy = true;
    try {
      const resp = await post(`/journey/${J.sessionId}/video/step`, { step: "sentence", skipped: true, skip_remaining: true });
      J.state = resp; J.busy = false;
      J.mode = resp.stage === "summary" ? "summary" : "video";
      J.vstep = J.mode === "video" ? "sentence" : null;
      J.sumPhase = J.sumText ? "transcribed" : "idle";
      render();
    } catch (err) {
      J.busy = false;
      if (isStateConflict(err)) { await resyncAfterConflict(); return; }
      toast(err.message || "操作失败", "err");
    }
  });

  syncPlayUi();
  if (a) applyRate();
  hydrate(stepEl || view());
}

/* ============================================================ SUMMARY ============================================================ */
function summaryCardHtml() {
  const phase = J.sumPhase;
  const errHtml = J.sumError ? `<div class="error-box" style="margin-top:12px;text-align:left">${icon("alert")}<div>${esc(J.sumError)}</div></div>` : "";
  if (phase === "recording") {
    return `<div class="record-card" id="summaryCard">
      <span class="badge err">录音中</span>
      <button class="record-orb recording" id="recToggle" type="button" aria-label="结束录音">${icon("pause")}</button>
      <div class="rec-timer" id="sumTimer">00:00</div>
      <div class="rec-wave" aria-hidden="true">${Array.from({ length: 17 }, (_, i) => `<span style="animation-delay:${(i * 0.07).toFixed(2)}s;height:${8 + (i % 5) * 3}px"></span>`).join("")}</div>
      <div class="record-status">正在录音… 点击麦克风结束</div>
      <div class="record-sub">用英文简要复述你刚刚听到的内容，1–3 句即可。<br/>不用背诵原文，说清楚「讲了什么 + 关键信息」就好。</div>
      <div class="summary-submit"><button class="btn ghost sm" id="recCancel" type="button">取消录音</button></div>
    </div>`;
  }
  if (phase === "processing") {
    return `<div class="record-card" id="summaryCard">
      <div class="record-orb" style="background:var(--canvas);color:var(--green)"><span class="spinner" style="width:30px;height:30px;border-width:3px"></span></div>
      <div class="record-status">正在识别你的英文…</div>
      <div class="record-sub">本地 Whisper 正在把录音转写成文字，第一次使用可能需要几秒到十几秒。<br/>你也可以先整理一下想补充的句子。</div>
      ${J.sumBlobUrl ? `<div class="rec-preview"><audio controls src="${esc(J.sumBlobUrl)}"></audio></div>` : ""}
    </div>`;
  }
  if (phase === "transcribed" || phase === "manual") {
    const voice = phase === "transcribed" && J.sumUsedVoice;
    return `<div class="record-card" id="summaryCard">
      <div class="row" style="justify-content:center;gap:8px;margin-bottom:4px">
        <span class="badge ${voice ? "ok" : ""}">${voice ? icon("mic") + " 语音输入" : icon("edit") + " 键盘输入"}</span>
        ${voice ? `<span class="badge">已转写，可修改</span>` : ""}
      </div>
      <div class="record-status" style="margin-top:8px">${voice ? "语音已转写，检查并修改后提交" : "写下你的英文复述"}</div>
      <div class="record-sub">${voice ? "转写可能有小误差，专有名词或数字可以直接在下面修改。" : "1–3 句即可：这段内容主要讲了什么？有哪些关键信息？"}</div>
      ${voice && J.sumBlobUrl ? `<div class="rec-preview"><audio controls src="${esc(J.sumBlobUrl)}"></audio></div>` : ""}
      <div class="summary-textarea">
        <textarea class="field" id="sumText" placeholder="Example: The speaker talks about ... The key point is that ..." spellcheck="true">${esc(J.sumText || "")}</textarea>
        <div class="meta"><span id="sumCount">${wordCount(J.sumText)} 个英文单词</span><span>建议 2–3 句，先说明主题，再补充关键细节</span></div>
      </div>
      ${errHtml}
      <div class="summary-submit">
        <button class="btn outline" id="sumRetryRec" type="button">${icon("mic")} ${voice ? "重新录音" : "改用语音输入"}</button>
        <button class="btn lg" id="sumSubmit" type="button">${icon("award")} 提交复述，领取奖章</button>
      </div>
    </div>`;
  }
  // idle
  return `<div class="record-card" id="summaryCard">
    <button class="record-orb" id="recBtn" type="button" aria-label="开始录音">${icon("mic")}</button>
    <div class="record-status">点击麦克风，用英文说出你的复述</div>
    <div class="record-sub">支持 1–3 句简要描述，录音会由后端本地 Whisper 自动转写为英文文本。<br/>转写后你可以直接修改，再提交评分。</div>
    ${errHtml}
    <div class="summary-submit"><button class="btn ghost sm" id="manualBtn" type="button">${icon("edit")} 改用键盘输入</button></div>
  </div>`;
}

function wordCount(text) {
  return (String(text || "").toLowerCase().match(/[a-z]+(?:'[a-z]+)?/g) || []).length;
}

function renderSummaryPage() {
  const s = J.state;
  shell(`
    <div class="summary-layout">
      <div class="summary-main">
        <div class="summary-prompt">
          <span class="eyebrow light">${icon("mic")} STEP 03 · 英文复述</span>
          <h2>用英文简要复述你刚刚听到的内容。</h2>
          <p>不要回看原文，凭记忆说 1–3 句即可：这段内容主要讲了什么？最关键的观点、例子或数字是什么？说错、说不完整都没关系，先开口。</p>
          <div class="summary-guides">
            <span class="summary-guide">What is it mainly about?</span>
            <span class="summary-guide">What are two key details?</span>
            <span class="summary-guide">Why does it matter?</span>
          </div>
        </div>
        <div id="summaryCardWrap">${summaryCardHtml()}</div>
        <div class="summary-skip"><button class="btn ghost sm" id="skipSummaryBtn" type="button">${icon("skipForward")} 跳过英文复述，直接完成</button></div>
      </div>
      <aside class="summary-side">
        <div class="side-note">
          <h4>${icon("sparkles")} 复述小贴士</h4>
          <ul>
            <li>先用一句 <em>“It's mainly about…”</em> 点明主题。</li>
            <li>再补充 1–2 个你记住的细节或关键词。</li>
            <li>不会的词换一种简单说法，不要停下来。</li>
            <li>语音转写后可以手动修改拼写和专有名词。</li>
          </ul>
        </div>
        <div class="side-note">
          <h4>${icon("award")} 怎样算完成？</h4>
          <p>复述至少 5 个英文单词并提交即可完成本次精听。评分参考关键概念覆盖、内容长度与英文表达，不评判口音；完成后会获得「精听奖章」与逐条反馈。</p>
        </div>
        <div class="side-note" style="background:#f4f9f2;border-color:#deebdf">
          <h4>${icon("headphones")} 你刚刚听的是</h4>
          <p>${esc(s.video.title)} · ${esc(levelLabelOf(s))}${s.segment ? ` · ${esc(s.segment.label)} ${esc(s.segment.range_label || "")}` : ""}<br/>约 ${fmtDuration(playbackDuration(s))} · 逐句精听已完成</p>
        </div>
      </aside>
    </div>`);
  bindSummaryCard();
  const skipSummaryBtn = view().querySelector("#skipSummaryBtn");
  if (skipSummaryBtn) skipSummaryBtn.addEventListener("click", () => {
    if (J.sumPhase === "recording" && J.sumRecorder) { toast("请先结束录音，再选择跳过", "err"); return; }
    skipStage("summary", {
      confirmTitle: "跳过英文复述？",
      confirmMessage: "跳过后会直接完成本次精听并发放奖章；之后可以在课程页重新开始，再练一遍复述。",
    });
  });
}

function bindSummaryCard() {
  const wrap = view().querySelector("#summaryCardWrap");
  if (!wrap) return;
  wrap.innerHTML = summaryCardHtml();
  const recBtn = wrap.querySelector("#recBtn");
  if (recBtn) recBtn.addEventListener("click", startSummaryRecording);
  const manualBtn = wrap.querySelector("#manualBtn");
  if (manualBtn) manualBtn.addEventListener("click", () => { J.sumPhase = "manual"; J.sumError = ""; J.sumUsedVoice = false; bindSummaryCard(); focusSummaryTextarea(); });
  const recToggle = wrap.querySelector("#recToggle");
  if (recToggle) recToggle.addEventListener("click", stopSummaryRecording);
  const recCancel = wrap.querySelector("#recCancel");
  if (recCancel) recCancel.addEventListener("click", cancelSummaryRecording);
  const sumRetryRec = wrap.querySelector("#sumRetryRec");
  if (sumRetryRec) sumRetryRec.addEventListener("click", () => {
    J.sumError = ""; J.sumUsedVoice = false;
    if (J.sumPhase === "manual") { J.sumPhase = "idle"; bindSummaryCard(); }
    else { J.sumPhase = "idle"; bindSummaryCard(); }
  });
  const ta = wrap.querySelector("#sumText");
  if (ta) {
    ta.addEventListener("input", () => {
      J.sumText = ta.value;
      const countEl = wrap.querySelector("#sumCount");
      if (countEl) countEl.textContent = `${wordCount(ta.value)} 个英文单词`;
    });
  }
  const submitBtn = wrap.querySelector("#sumSubmit");
  if (submitBtn) submitBtn.addEventListener("click", submitSummary);
}
function focusSummaryTextarea() {
  setStageTimeout(() => { const ta = view().querySelector("#sumText"); if (ta) { ta.focus(); ta.setSelectionRange(ta.value.length, ta.value.length); } }, 60);
}

async function startSummaryRecording() {
  J.sumError = "";
  if (!AudioRecorder.supported) { J.sumError = "当前浏览器不支持录音，请直接使用键盘输入英文复述。"; J.sumPhase = "manual"; bindSummaryCard(); return; }
  try {
    stopPronunciation();
    const rec = new AudioRecorder();
    await rec.start({
      onTick(ms) { const el = document.getElementById("sumTimer"); if (el) el.textContent = fmtTime(ms); },
    });
    if (J.stopped) { rec.cancel(); return; }
    J.sumRecorder = rec;
    J.sumPhase = "recording";
    J.sumUsedVoice = true;
    bindSummaryCard();
  } catch (err) {
    J.sumError = err instanceof RecorderError ? err.message : "无法开始录音，请检查麦克风权限后重试，或改用键盘输入。";
    J.sumPhase = "idle";
    bindSummaryCard();
  }
}
async function stopSummaryRecording() {
  const rec = J.sumRecorder;
  if (!rec) return;
  J.sumRecorder = null;
  let result = null;
  try { result = await rec.stop(); } catch (e) { result = null; }
  if (J.stopped) return;
  if (!result || !result.blob || result.blob.size < 500 || result.durationMs < 700) {
    J.sumError = "录音太短了，请至少说出一句完整的英文（约 2 秒以上）。";
    J.sumPhase = "idle";
    bindSummaryCard();
    return;
  }
  if (J.sumBlobUrl) { try { URL.revokeObjectURL(J.sumBlobUrl); } catch (e) { /* noop */ } }
  J.sumBlob = result.blob;
  J.sumDuration = result.durationMs;
  J.sumBlobUrl = URL.createObjectURL(result.blob);
  J.sumUsedVoice = true;
  J.sumPhase = "processing";
  bindSummaryCard();
  try {
    const fd = new FormData();
    const ext = extFromMime(result.mime || result.blob.type);
    fd.append("file", result.blob, `summary.${ext}`);
    fd.append("duration_ms", String(result.durationMs));
    fd.append("language", "en");
    const resp = await api("/speech/transcribe", { method: "POST", formData: fd, timeout: 240000 });
    if (J.stopped) return;
    J.sumText = (resp.text || "").trim();
    J.sumTranscript = J.sumText;
    J.sumError = J.sumText ? "" : "没有识别到清晰的英文语音，请重新录音或直接输入文本。";
    J.sumPhase = "transcribed";
    bindSummaryCard();
    focusSummaryTextarea();
  } catch (err) {
    if (J.stopped) return;
    J.sumText = J.sumText || "";
    J.sumTranscript = "";
    J.sumError = `${err.message || "语音转写暂不可用"}。你可以直接在下面输入或修改英文复述后提交，录音已保留可回放。`;
    J.sumPhase = "transcribed";
    bindSummaryCard();
    focusSummaryTextarea();
  }
}
function cancelSummaryRecording() {
  if (J.sumRecorder) { J.sumRecorder.cancel(); J.sumRecorder = null; }
  J.sumPhase = "idle"; J.sumUsedVoice = false; J.sumError = "";
  bindSummaryCard();
}

async function submitSummary() {
  if (J.sumSubmitting) return;
  const ta = view().querySelector("#sumText");
  const text = (ta ? ta.value : J.sumText || "").trim();
  J.sumText = text;
  const wc = wordCount(text);
  if (wc < 5) {
    J.sumError = "请用英文至少输入 5 个单词的复述内容（例如：This talk is mainly about…）。";
    bindSummaryCard();
    return;
  }
  J.sumSubmitting = true; J.sumError = "";
  const btn = view().querySelector("#sumSubmit");
  if (btn) { btn.disabled = true; btn.innerHTML = `<span class="spinner light"></span> 正在评分…`; }
  try {
    const state = await post(`/journey/${J.sessionId}/summary`, { text, used_voice: !!J.sumUsedVoice, transcript: J.sumTranscript || null });
    if (J.stopped) return;
    J.state = state;
    J.sumSubmitting = false;
    J.mode = "done";
    J.confettiShown = false;
    if (appCtx) appCtx.refreshStats();
    render();
    window.scrollTo({ top: 0, behavior: "instant" });
    toast("精听完成，奖章已点亮！");
  } catch (err) {
    J.sumSubmitting = false;
    if (isStateConflict(err)) { await resyncAfterConflict(); return; }
    J.sumError = err.message || "提交失败，请稍后重试";
    bindSummaryCard();
    toast(J.sumError, "err");
  }
}

/* ============================================================ DONE / MEDAL ============================================================ */
function medalSvg(tier) {
  const colors = tier === "gold" ? ["#fbe08a", "#e9ad3d", "#b97a18"] : tier === "silver" ? ["#f0f4f3", "#bcc9c7", "#849593"] : ["#f4c79c", "#c9834d", "#955526"];
  return `<svg class="medal-svg" viewBox="0 0 160 170" role="img" aria-label="精听奖章">
    <defs>
      <linearGradient id="medalRibbon" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#1f6b5c"/><stop offset="1" stop-color="#113832"/></linearGradient>
      <linearGradient id="medalRim" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="${colors[0]}"/><stop offset=".55" stop-color="${colors[1]}"/><stop offset="1" stop-color="${colors[2]}"/></linearGradient>
      <linearGradient id="medalInner" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="${colors[1]}"/><stop offset="1" stop-color="${colors[2]}"/></linearGradient>
    </defs>
    <path d="M52 92 L40 166 L64 150 L76 168 L84 100 Z" fill="#e58067"/>
    <path d="M108 92 L120 166 L96 150 L84 168 L76 100 Z" fill="#1f6b5c"/>
    <circle cx="80" cy="74" r="58" fill="url(#medalRim)"/>
    <circle cx="80" cy="74" r="47" fill="url(#medalInner)"/>
    <circle cx="80" cy="74" r="47" fill="none" stroke="rgba(255,255,255,.35)" stroke-width="1.5" stroke-dasharray="3 5"/>
    <g fill="none" stroke="#fff" stroke-width="4.2" stroke-linecap="round" stroke-linejoin="round" opacity=".96">
      <path d="M62 78v-5"/><path d="M70 85V66"/><path d="M80 91V60"/><path d="M90 84V67"/><path d="M98 78v-5"/>
    </g>
    <g fill="#fff" opacity=".9"><circle cx="80" cy="36" r="2.2"/><circle cx="114" cy="74" r="1.8"/><circle cx="46" cy="74" r="1.8"/><circle cx="80" cy="112" r="1.8"/></g>
  </svg>`;
}

function renderDone() {
  const s = J.state;
  if (!s || s.status !== "completed") {
    // Safety: if state not completed, fetch fresh and decide.
    refreshState().then(() => { decideInitialMode(); render(); });
    return;
  }
  const sum = s.summary || {};
  const medal = s.medal || { tier: "gold", title: "精听奖章" };
  const st = s.stats || {};
  const total = s.total_words || 1;
  const words = s.words || [];
  const missing = words.filter((w) => !w.in_wordbook);
  const matched = sum.matched_concepts || [];
  const missed = sum.missing_concepts || [];
  const skippedSummary = !!sum.skipped;
  const confetti = !J.confettiShown && !window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
  J.confettiShown = true;
  shell(`
    <div class="complete-wrap" id="completeWrap">
      ${confetti ? `<div id="confettiBox" style="position:absolute;inset:-20px 0 0 0;pointer-events:none;overflow:hidden"></div>` : ""}
      <div class="medal-wrap"><div class="medal-halo"></div>${medalSvg(medal.tier || "gold")}</div>
      <span class="eyebrow">${icon("award")} JOURNEY COMPLETE</span>
      <h2>${esc(medal.title || "精听奖章")} · 完成！</h2>
      <p>${esc(s.video.title)} · ${esc(levelLabelOf(s))}${s.segment ? ` · ${esc(s.segment.label)}` : ""}。${skippedSummary ? "你完成了本次精听并选择了跳过英文复述——下次试着开口说两句，会更有收获。" : "你完成了听词认词、逐句精听和英文复述——把字幕遮住之后，耳朵真的在工作。"}</p>
      <div class="result-stats">
        <div class="result-stat"><strong>${st.listening_first_try || 0} / ${total}</strong><span>听词认词一次通过</span></div>
        <div class="result-stat"><strong>${(s.video_progress?.sentence?.completed || []).length || 0} / ${s.sentence_count || 0}</strong><span>逐句精听完成句数</span></div>
        <div class="result-stat"><strong>${fmtDuration(playbackDuration(s))}</strong><span>${s.segment ? `${esc(s.segment.label)}时长` : "逐句精听时长"}</span></div>
        <div class="result-stat"><strong style="color:var(--green)">${sum.score ?? "—"}<small style="font-size:12px;color:var(--muted);font-weight:600"> / 100</small></strong><span>复述得分 · ${esc(sum.label || "")}</span></div>
      </div>

      ${missing.length ? `<div class="add-missing" id="addMissingBox">
        <div><strong>还有 ${missing.length} 个这节课的词不在单词本里</strong><small>加入后可以逐个录下自己的发音，方便之后复习。</small>
          <div class="words">${missing.slice(0, 8).map((w) => `<span class="badge ${esc(w.level)}">${esc(w.term)}</span>`).join("")}${missing.length > 8 ? `<span class="badge">+${missing.length - 8}</span>` : ""}</div>
        </div>
        <button class="btn soft sm" id="addMissingBtn" type="button">${icon("bookmark")} 全部加入单词本</button>
      </div>` : `<div class="notice-box" style="max-width:760px;margin:0 auto 16px;text-align:left">${icon("checkSquare")}<div>这节课的 ${total} 个练习词都已收藏进你的单词本，去单词本里录一遍发音吧。</div></div>`}

      <div class="feedback-card">
        <div class="feedback-head">
          <h3>${icon("message")} ${skippedSummary ? "复述反馈 · 已跳过" : `复述反馈 · ${esc(sum.label || "")}`}</h3>
          ${skippedSummary ? `<span class="score-pill">${icon("skipForward")} 已跳过</span>` : `<span class="score-pill">${icon("sparkles")} ${sum.score ?? 0} 分 · ${sum.word_count || 0} 词</span>`}
          ${sum.ai_enhanced ? `<span class="badge ok" title="由 ${esc(sum.grading_model || "AI 模型")} 评分">${icon("sparkles")} AI 点评${sum.grading_model ? ` · ${esc(sum.grading_model)}` : ""}</span>` : ""}
        </div>
        ${skippedSummary ? `
          <div class="notice-box" style="margin:6px 0 2px">${icon("skipForward")}<div>你跳过了英文复述环节，本次精听直接完成。想练口语输出时，可以点下方「再练一遍」完整走一遍复述；也可以先看看参考表达：</div></div>
          ${sum.reference_summary ? `<div class="ref-summary" style="margin-top:12px"><small>REFERENCE</small>${esc(sum.reference_summary)}</div>` : ""}
        ` : `
        <ul class="feedback-list">${(sum.comments || []).map((c) => `<li>${icon("check")}<span>${esc(c)}</span></li>`).join("")}</ul>
        ${matched.length || missed.length ? `
          <div class="small strong" style="margin-bottom:2px">关键概念覆盖</div>
          <div class="concept-row">
            ${matched.map((c) => `<span class="concept-chip">${icon("check")} ${esc(c)}</span>`).join("")}
            ${missed.map((c) => `<span class="concept-chip miss">可补充 · ${esc(c)}</span>`).join("")}
          </div>` : ""}
        <div class="small strong" style="margin-bottom:2px">你的复述</div>
        <div class="ref-summary" style="border-left-color:#e0c9a0;background:#fbfaf6;margin-bottom:10px">${esc(sum.text || "")}${sum.used_voice ? `<small style="color:var(--muted);font-weight:600;letter-spacing:0;margin-top:5px">${icon("mic")} 语音输入${sum.transcript && sum.transcript !== sum.text ? " · 已手动校对" : " · Whisper 自动转写"}</small>` : ""}</div>
        ${sum.reference_summary ? `<div class="small strong" style="margin-bottom:2px">参考表达</div><div class="ref-summary"><small>REFERENCE</small>${esc(sum.reference_summary)}</div>` : ""}
        `}
      </div>

      <div class="complete-actions">
        <button class="btn lg" id="retryJourneyBtn" type="button">${icon("rotate")} 再练一遍</button>
        <a class="btn outline lg" href="#/video/${esc(s.video_id)}?start=1">${icon("sparkles")} 挑战其他等级</a>
        <a class="btn outline lg" href="#/wordbook">${icon("book")} 打开单词本</a>
        <a class="btn ghost lg" href="#/home">${icon("arrowLeft")} 返回视频库</a>
      </div>
    </div>`);
  hydrate(view());

  if (confetti) {
    const box = view().querySelector("#confettiBox");
    if (box) {
      const colors = ["#d8ee8b", "#e58067", "#e9b949", "#7ac4a3", "#8ab6d6", "#ffffff"];
      for (let i = 0; i < 46; i++) {
        const sp = document.createElement("span");
        sp.className = "confetti";
        sp.style.left = `${Math.random() * 100}%`;
        sp.style.background = colors[i % colors.length];
        sp.style.animationDelay = `${(Math.random() * 1.4).toFixed(2)}s`;
        sp.style.animationDuration = `${2.2 + Math.random() * 1.8}s`;
        sp.style.width = `${5 + Math.random() * 5}px`;
        sp.style.height = `${9 + Math.random() * 9}px`;
        sp.style.transform = `rotate(${Math.random() * 180}deg)`;
        box.appendChild(sp);
      }
    }
  }
  const addBtn = view().querySelector("#addMissingBtn");
  if (addBtn) addBtn.addEventListener("click", async () => {
    if (J.busy) return; J.busy = true;
    addBtn.disabled = true; addBtn.innerHTML = `<span class="spinner light"></span> 正在加入…`;
    try {
      const ids = missing.map((w) => w.id);
      const resp = await post(`/videos/${s.video_id}/wordbook`, { word_ids: ids });
      const fresh = await get(`/journey/${J.sessionId}`);
      J.state = fresh; J.busy = false;
      if (appCtx) appCtx.refreshStats();
      toast(`已加入单词本：新增 ${resp.added} 个${resp.existing ? `，${resp.existing} 个已存在` : ""}`);
      render();
    } catch (err) { J.busy = false; toast(err.message || "加入单词本失败", "err"); addBtn.disabled = false; addBtn.innerHTML = `${icon("bookmark")} 重试`; }
  });
  const retry = view().querySelector("#retryJourneyBtn");
  if (retry) retry.addEventListener("click", async () => {
    const ok = await confirmDialog({ title: "再练一遍？", message: `会用当前类别（${levelLabelOf(s)}）${s.segment ? `和${s.segment.label}` : ""}重新开始一节新的精听之旅，之前完成的记录会保留在历史里。`, confirmText: "重新开始" });
    if (!ok) return;
    retry.disabled = true; retry.innerHTML = `<span class="spinner light"></span> 正在准备…`;
    try {
      const levels = (s.levels && s.levels.length) ? s.levels : [s.level];
      // 尊重用户当前保存的词量选择（不再沿用旧会话的 12 词默认值）。
      let savedLimit = "12";
      try { savedLimit = String(localStorage.getItem("lingua_round_limit") || "12"); } catch (e) { /* noop */ }
      const limit = ["12", "20", "30", "50", "all"].includes(savedLimit) ? (savedLimit === "all" ? "all" : Number(savedLimit)) : (s.round_limit ?? 12);
      const session = await post(`/videos/${s.video_id}/journey`, { levels, level: s.level, segment: s.segment ? s.segment.index : null, limit, restart: true });
      if (appCtx) appCtx.navigate(`#/journey/${session.session_id}`);
    } catch (err) { retry.disabled = false; retry.innerHTML = `${icon("rotate")} 再练一遍`; toast(err.message || "操作失败", "err"); }
  });
}

async function refreshState() {
  try {
    const state = await get(`/journey/${J.sessionId}`);
    if (!J.stopped) J.state = state;
    return state;
  } catch (e) { return null; }
}
