// 今日复习 / 背单词 (SRS)：看文字 / 看语音 / 看句子 + 忘记了/有点熟/记住了/太简单。
import { get, post, put } from "./api.js";
import { icon, esc, audioButtons, toast, clickableEnglish, wordBadges } from "./ui.js";

const MODES = [
  { key: "text", label: "看文字", icon: "bookOpen", hint: "看单词回忆释义 / 拼写" },
  { key: "audio", label: "看语音", icon: "volume", hint: "先听发音，再想单词" },
  { key: "sentence", label: "看句子", icon: "message", hint: "从原句里补全目标词" },
];
const RATINGS = [
  { key: "again", label: "忘记了", hint: "稍后再来一次", cls: "danger" },
  { key: "hard", label: "有点熟", hint: "1 天后再看", cls: "warn" },
  { key: "good", label: "记住了", hint: "按间隔继续", cls: "ok" },
  { key: "easy", label: "太简单", hint: "拉长间隔", cls: "soft" },
];

function hydrate(root) {
  root.querySelectorAll("[data-ico]").forEach((el) => { if (!el.dataset.icoDone) { el.innerHTML = icon(el.dataset.ico); el.dataset.icoDone = "1"; } });
}

function todayStr() {
  return new Date().toLocaleDateString("sv-SE");
}

function fmtDue(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  const days = Math.round((d.getTime() - Date.now()) / 86400000);
  if (days <= 0) return "今天到期";
  if (days === 1) return "明天";
  return `${days} 天后`;
}

function escapeRegex(value) {
  return String(value).replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

function clozeHtml(entry, text, reveal = false) {
  const src = String(text || "");
  if (!entry?.term) return esc(src);
  const term = entry.term;
  let out = esc(src);
  const re = new RegExp(escapeRegex(esc(term)), "ig");
  if (reveal) return out.replace(re, (m) => `<mark>${m}</mark>`);
  return out.replace(re, "<span class='cloze'>____</span>");
}

function contextSentence(entry) {
  const ctxs = entry?.contexts || [];
  const c = ctxs.find((x) => x && typeof x === "object" && x.sentence) || ctxs.find((x) => x && typeof x === "object" && x.text_en);
  const raw = c ? (c.sentence || c.text_en) : "";
  if (raw) return String(raw);
  // no stored context: generate a simple cloze sentence from the meaning
  return `${entry?.term || ""} — ${entry?.meaning_zh || ""}`;
}

/* ============================================================ REVIEW HOME ============================================================ */

export async function renderReview(view, ctx, query = {}) {
  document.title = "今日复习 · LINGUA 精听工坊";
  const [plan, stats, schedule, settings] = await Promise.all([
    get("/review/daily-plan").catch(() => null),
    get("/review/stats").catch(() => null),
    get("/review/schedule").catch(() => null),
    get("/review/settings").catch(() => null),
  ]);
  if (!plan) {
    view.innerHTML = `<div class="page-enter"><div class="empty"><strong>复习数据加载失败</strong><p>${esc("请稍后刷新重试")}</p></div></div>`;
    return;
  }
  const active = plan.active_session;
  const prefs = settings?.prefs || {};
  const days = (schedule?.days || []).slice(0, 7);
  const maxDay = Math.max(1, ...days.map((d) => d.count));

  view.innerHTML = `
    <div class="page-enter review-home">
      <div class="page-head">
        <div>
          <span class="eyebrow">${icon("refresh")} TODAY'S REVIEW</span>
          <h1>今日复习</h1>
          <p>${esc(plan.reason || "到期词和过期词优先，学有余力再学新词。")}</p>
        </div>
        <div class="row wrap">
          <a class="btn outline" href="#/wordbook">${icon("book")} 我的单词本</a>
        </div>
      </div>

      <section class="stat-grid review-stats">
        <div class="stat-card"><span class="stat-icon">${icon("clock")}</span><div><strong>${plan.today_total ?? (plan.due_total + plan.recommended_new_count)}</strong><span>今日任务（到期 ${plan.due_total} + 建议新词 ${plan.recommended_new_count}）</span></div></div>
        <div class="stat-card"><span class="stat-icon coral">${icon("alert")}</span><div><strong>${plan.due_total}</strong><span>到期复习（含过期 ${plan.overdue_count}）</span></div></div>
        <div class="stat-card"><span class="stat-icon gold">${icon("sparkles")}</span><div><strong>${plan.recommended_new_count}</strong><span>建议新词</span></div></div>
        <div class="stat-card"><span class="stat-icon blue">${icon("award")}</span><div><strong>${plan.estimated_minutes}<small> 分钟</small></strong><span>预计耗时</span></div></div>
      </section>
      <p class="small muted review-stats-note">口径与首页一致：到期 ${plan.due_total} 已含过期 ${plan.overdue_count}；到期词和过期词优先，学有余力再学建议新词 ${plan.recommended_new_count} 个。</p>

      ${active ? `
      <div class="continue-card review-resume">
        <div class="continue-thumb"><span class="badge lime">进行中</span></div>
        <div class="continue-info">
          <strong>上次的复习还没完成</strong>
          <small>${esc(active.mode_label || "看文字")} · 还剩 ${active.remaining} 个词</small>
        </div>
        <div class="continue-side"><button class="btn" id="resumeReview">${icon("play")} 继续复习</button></div>
      </div>` : ""}

      <section class="review-mode-panel">
        <div class="section-head"><div><h2>选择练习方式</h2><p>三种模式共享同一词条与复习计划；每个词可以在不同模式里分别练。</p></div></div>
        <div class="row wrap review-start-row">
          <button class="btn lg" id="startReview" ${plan.due_total + plan.recommended_new_count <= 0 ? "disabled" : ""}>${icon("play")} ${plan.due_total + plan.recommended_new_count <= 0 ? "今日暂无待复习" : `开始复习（${plan.due_total + plan.recommended_new_count} 个词）`}</button>
          <span class="small muted">每天新词目标 <b>${prefs.daily_new_target ?? 10}</b> 个 · 复习上限 <b>${prefs.daily_review_limit ?? 100}</b> 个${plan.due_total + plan.recommended_new_count <= 0 ? " · <a class=\"link\" href=\"#/wordbook\">去单词本加词 ›</a>" : ""}</span>
        </div>
        <div class="review-modes" id="reviewModes">
          ${MODES.map((m) => `
            <button type="button" class="review-mode-card ${m.key === "text" ? "active" : ""}" data-mode="${m.key}">
              <span class="rm-ico">${icon(m.icon)}</span>
              <strong>${esc(m.label)}</strong>
              <small>${esc(m.hint)}</small>
            </button>`).join("")}
        </div>
        <div class="section-head" style="margin-top:16px"><div><h2>输出练习</h2><p>选搭配 / 写句子 / 读短文找依据，答案只在提交后揭晓。</p></div></div>
        <div class="review-modes" id="practiceEntries"></div>
      </section>

      <section class="review-two-col">
        <div class="review-card">
          <h3>${icon("zap")} 7 天复习量</h3>
          <div class="review-week">
            ${(stats?.weekly || []).map((d) => `
              <div class="rw-col" title="${esc(d.date)}：${d.count} 次">
                <div class="rw-bar"><span style="height:${Math.round((d.count / Math.max(1, ...(stats?.weekly || []).map((x) => x.count))) * 100)}%"></span></div>
                <small>${esc(d.date.slice(5))}</small>
                <b>${d.count}</b>
              </div>`).join("")}
          </div>
          <div class="review-mini-stats">
            <span>单词本 <b>${stats?.entries_total || 0}</b></span>
            <span>学习中 <b>${stats?.states?.learning || 0}</b></span>
            <span>巩固中 <b>${stats?.states?.reviewing || 0}</b></span>
            <span>已掌握 <b>${stats?.states?.mastered || 0}</b></span>
            <span>正确率 <b>${Math.round((stats?.accuracy_recent || 0) * 100)}%</b></span>
          </div>
        </div>

        <div class="review-card">
          <h3>${icon("clock")} 未来 7 天到期</h3>
          ${days.length ? `<div class="review-schedule">${days.map((d) => `
            <div class="rs-row" title="${esc(d.date)}">
              <span>${esc(d.date.slice(5))}</span>
              <div class="rs-bar"><i style="width:${Math.round((d.count / maxDay) * 100)}%"></i></div>
              <b>${d.count}</b>
            </div>`).join("")}</div>` : `<p class="small muted">未来 7 天没有到期词。去学几个新词吧。</p>`}
        </div>
      </section>

      <section class="review-card review-goal-card">
        <h3>${icon("sliders")} 今日目标</h3>
        <div class="review-goal-row">
          <label>每日新词目标
            <input type="number" id="goalNew" min="0" max="200" value="${prefs.daily_new_target ?? 10}" />
          </label>
          <label>每日复习上限
            <input type="number" id="goalLimit" min="0" max="1000" value="${prefs.daily_review_limit ?? 100}" />
          </label>
          <label>新词策略
            <select id="goalPolicy">
              <option value="review_first" ${prefs.new_word_policy === "review_first" ? "selected" : ""}>先复习，再学新词</option>
              <option value="review_only" ${prefs.new_word_policy === "review_only" ? "selected" : ""}>只复习</option>
              <option value="pause_new" ${prefs.new_word_policy === "pause_new" ? "selected" : ""}>暂停新词</option>
            </select>
          </label>
          <button class="btn soft" id="saveGoal">${icon("check")} 保存</button>
        </div>
        <p class="small muted">目标只影响今天的建议数量，到期词和过期词不会丢失。</p>
      </section>
    </div>`;
  hydrate(view);

  const state = { mode: "text" };
  view.querySelectorAll("#reviewModes [data-mode]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.mode = btn.dataset.mode;
      view.querySelectorAll("#reviewModes [data-mode]").forEach((b) => b.classList.toggle("active", b === btn));
    });
  });

  const startReview = async (mode) => {
    try {
      const session = await post("/review/sessions", { mode, include_new: true });
      if (session.session_id) {
        await renderReviewSession(view, ctx, session.session_id);
      }
    } catch (err) {
      toast(err.message || "开始复习失败", "error");
    }
  };
  view.querySelector("#startReview")?.addEventListener("click", () => startReview(state.mode));
  view.querySelector("#resumeReview")?.addEventListener("click", () => renderReviewSession(view, ctx, active.session_id));
  // PROP-02 输出练习入口：按 /practice/meta 可用题数展示三轻卡，0 题置灰
  get("/practice/meta").then((meta) => {
    const box = view.querySelector("#practiceEntries");
    if (!box) return;
    const labels = { collocation: "选搭配", sentence: "写句子", reading: "读短文找依据" };
    box.innerHTML = (meta.kinds || []).map((k) => `
      <button type="button" class="review-mode-card ${k.available_count ? "" : "disabled"}" data-pkind="${esc(k.key)}" ${k.available_count ? "" : "disabled"} style="${k.available_count ? "" : "opacity:.5;cursor:not-allowed"}">
        <strong>${esc(labels[k.key] || k.label)} · ${k.available_count} 题</strong>
        <small>${k.available_count ? esc(k.desc) : "题库准备中"}</small>
      </button>`).join("");
    box.querySelectorAll("[data-pkind]").forEach((b) => b.addEventListener("click", () => {
      location.hash = `#/practice?kind=${encodeURIComponent(b.dataset.pkind)}`;
    }));
  }).catch(() => { const b = view.querySelector("#practiceEntries"); if (b) b.innerHTML = ""; });

  view.querySelector("#saveGoal")?.addEventListener("click", async () => {
    const payload = {
      daily_new_target: Number(view.querySelector("#goalNew").value || 0),
      daily_review_limit: Number(view.querySelector("#goalLimit").value || 0),
      new_word_policy: view.querySelector("#goalPolicy").value,
    };
    try {
      await put("/review/settings", payload);
      toast("今日目标已保存");
      await renderReview(view, ctx);
    } catch (err) { toast(err.message || "保存失败", "error"); }
  });
}

/* ============================================================ REVIEW SESSION ============================================================ */

export async function renderReviewSession(view, ctx, sessionId) {
  document.title = "背单词 · LINGUA 精听工坊";
  let session = await get(`/review/sessions/${sessionId}`);
  const state = { session, reveal: false, startedAt: Date.now(), replays: 0, busy: false };

  function headerHtml() {
    const s = state.session;
    const pct = s.total ? Math.round((s.answered_count / s.total) * 100) : 0;
    return `
      <div class="review-session-head">
        <a class="link" href="#/review" data-exit-review>${icon("arrowLeft")} 退出复习</a>
        <div class="rs-progress"><div class="rs-progress-track"><span style="width:${pct}%"></span></div>
          <small>${s.answered_count} / ${s.total} · ${esc(s.mode_label || "")}</small></div>
      </div>`;
  }

  function cardHtml() {
    const s = state.session;
    const cur = s.current;
    if (!cur) {
      return `<div class="review-done">
        <div class="done-badge">${icon("award")}</div>
        <h2>这一轮复习完成！</h2>
        <p>完成了 ${s.answered_count} 个词：${RATINGS.map((r) => `${r.label} ${s.stats?.[r.key] || 0}`).join(" · ")}</p>
        <div class="row" style="justify-content:center;gap:10px;flex-wrap:wrap">
          <a class="btn" href="#/review">${icon("refresh")} 查看今日复习</a>
          <a class="btn outline" href="#/wordbook">${icon("book")} 返回单词本</a>
        </div>
      </div>`;
    }
    const e = cur.entry;
    const mode = s.mode || cur.mode || "text";
    let prompt = "";
    if (mode === "text") {
      prompt = `
        <div class="rv-word">${esc(e.term)}</div>
        ${e.ipa ? `<div class="rv-ipa">${esc(e.ipa)}</div>` : ""}
        ${audioButtons(e)}
        ${state.reveal ? `
          <div class="rv-answer">
            <div class="rv-meaning">${esc(e.meaning_zh || e.en_def || "（暂无释义）")}</div>
            ${e.en_def && e.meaning_zh ? `<div class="rv-endef">${esc(e.en_def)}</div>` : ""}
            ${e.usage_pattern ? `<div class="rv-usage">${esc(e.usage_pattern)}</div>` : ""}
            ${e.source_title ? `<div class="rv-source small muted">来源：${esc(e.source_title)}</div>` : ""}
          </div>` : `<button class="btn soft" id="revealBtn">${icon("eye")} 显示答案</button>`}`;
    } else if (mode === "audio") {
      prompt = `
        <div class="rv-audio-hint">${icon("headphones")} 先听发音，回忆单词拼写与意思</div>
        <div class="rv-audio-buttons">${audioButtons(e, { small: false })}</div>
        ${state.reveal ? `
          <div class="rv-answer">
            <div class="rv-word">${esc(e.term)}</div>
            ${e.ipa ? `<div class="rv-ipa">${esc(e.ipa)}</div>` : ""}
            <div class="rv-meaning">${esc(e.meaning_zh || e.en_def || "")}</div>
            ${e.usage_pattern ? `<div class="rv-usage">${esc(e.usage_pattern)}</div>` : ""}
          </div>` : `<button class="btn soft" id="revealBtn">${icon("eye")} 显示单词与释义</button>`}`;
    } else {
      const sentence = contextSentence(e);
      prompt = `
        <div class="rv-sentence">${clozeHtml(e, sentence, state.reveal)}</div>
        ${state.reveal ? `
          <div class="rv-answer">
            <div class="rv-word">${esc(e.term)}</div>
            ${e.ipa ? `<div class="rv-ipa">${esc(e.ipa)}</div>` : ""}
            <div class="rv-meaning">${esc(e.meaning_zh || e.en_def || "")}</div>
          </div>` : `<div class="rv-cloze-hint">${icon("edit")} 根据原句补全空格里的词</div><button class="btn soft" id="revealBtn">${icon("eye")} 显示答案</button>`}`;
    }
    return `
      <div class="review-card rv-card" data-entry="${e.id}">
        <div class="rv-meta"><span class="badge">${esc(MODES.find((m) => m.key === mode)?.label || mode)}</span>${e.level ? `<span class="badge cet4">${esc(e.level)}</span>` : ""}</div>
        ${prompt}
      </div>
      <div class="rv-ratings" id="rvRatings">
        ${RATINGS.map((r) => `<button type="button" class="rv-rate ${r.cls}" data-rating="${r.key}"><strong>${esc(r.label)}</strong><small>${esc(r.hint)}</small></button>`).join("")}
      </div>`;
  }

  function render() {
    view.innerHTML = `
      <div class="page-enter review-session">
        ${headerHtml()}
        ${cardHtml()}
      </div>`;
    hydrate(view);
    // DEF-01：startReview / resumeReview 未改 location.hash，退出链接的 #/review 不会触发 hashchange。
    // 直接重渲染今日复习首页并重置标题（评分后与 resumeReview 后均适用）。
    view.querySelector("[data-exit-review]")?.addEventListener("click", (e) => {
      e.preventDefault();
      renderReview(view, ctx).catch((err) => toast(err.message || "返回今日复习失败", "error"));
    });
    view.querySelector("#revealBtn")?.addEventListener("click", () => { state.reveal = true; render(); });
    view.querySelectorAll("#rvRatings [data-rating]").forEach((btn) => {
      btn.addEventListener("click", () => submitRating(btn.dataset.rating));
    });
    view.querySelectorAll(".rv-audio-buttons button, .rv-card button").forEach((btn) => {
      if (btn.classList.contains("speaker") || btn.dataset.accent) btn.addEventListener("click", () => { state.replays += 1; });
    });
  }

  async function submitRating(rating) {
    if (state.busy) return;
    const cur = state.session.current;
    if (!cur) return;
    state.busy = true;
    const responseMs = Date.now() - state.startedAt;
    try {
      const resp = await post(`/review/sessions/${sessionId}/attempts`, {
        entry_id: cur.entry.id,
        rating,
        mode: state.session.mode || "text",
        response_ms: Math.min(600000, Math.max(0, responseMs)),
        audio_replays: state.replays,
      });
      const wasDone = resp.completed;
      state.session = resp.session;
      if (wasDone) {
        // Fetch the final session snapshot so stats/answered are complete.
        state.session = await get(`/review/sessions/${sessionId}`);
      }
      state.reveal = false;
      state.replays = 0;
      state.startedAt = Date.now();
      toast(rating === "again" ? "已加入稍后重来" : "已记录", "ok", 1200);
      render();
    } catch (err) {
      toast(err.message || "提交失败，请重试", "error");
    } finally {
      state.busy = false;
    }
  }

  if (!state.session || !state.session.current) {
    state.session = await get(`/review/sessions/${sessionId}`);
  }
  render();
}
