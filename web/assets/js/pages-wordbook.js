// Wordbook page: filter, mastery status, pronunciation recording & playback.
import { get, post, patch, del, api, withMediaToken } from "./api.js";
import { openWordDetail } from "./word-detail.js";
import {
  icon, esc, fmtTime, fmtDate, fmtDuration, toast, confirmDialog, audioButtons, wordBadges,
  AudioRecorder, RecorderError, extFromMime, highlightTerm, confusableHtml, usageHtml,
} from "./ui.js";

const STATUS_LABEL = { new: "新加入", learning: "学习中", mastered: "已掌握" };

function hydrate(root) {
  root.querySelectorAll("[data-ico]").forEach((el) => { if (!el.dataset.icoDone) { el.innerHTML = icon(el.dataset.ico); el.dataset.icoDone = "1"; } });
}

export async function renderWordbook(view, ctx, query = {}) {
  document.title = "单词本 · LINGUA 精听工坊";
  const PAGE = 30;
  let data = await get(`/wordbook?limit=${PAGE}&offset=0`);
  let stopped = false;
  const state = {
    q: "", type: query.type || "all", status: query.status || "all",
    rec: null, // { entryId, recorder, busy }
    hasMore: !!data.has_more, loadingMore: false,
  };

  view.innerHTML = `
    <div class="page-enter">
      <div class="page-head">
        <div>
          <span class="eyebrow">${icon("book")} MY WORDBOOK</span>
          <h1>单词本</h1>
          <p>从精听课程里挑选的初中 / 高中 / 四级 / 六级 / 专四 / 专八 / 进阶词汇与短语。给每个词录一遍自己的发音，把「看懂」变成「会说」。</p>
        </div>
        <div class="row wrap">
          <a class="btn" href="#/review">${icon("refresh")} 今日复习</a>
          <a class="btn outline" href="#/home">${icon("sparkles")} 去课程里挑词</a>
        </div>
      </div>
      <div class="wb-toolbar">
        <div class="input-wrap">${icon("search")}<input class="field" id="wbSearch" placeholder="搜索单词或释义…" autocomplete="off" /></div>
        <div class="row wrap" id="wbTypeChips" style="gap:6px"></div>
        <div class="row wrap" id="wbStatusChips" style="gap:6px"></div>
      </div>
      <div class="wb-stats" id="wbStats" style="margin:-4px 0 16px"></div>
      <div id="wbGrid"></div>
    </div>`;
  hydrate(view);

  const gridEl = view.querySelector("#wbGrid");
  const searchEl = view.querySelector("#wbSearch");

  function recalcCounts() {
    // 分页后 items 只是当前页：计数一律用服务端返回的 counts（全量统计，非当前页）。
    const c = data.counts || {};
    return {
      total: c.total ?? data.items.length, words: c.words ?? 0, phrases: c.phrases ?? 0,
      new: c.new ?? 0, learning: c.learning ?? 0, mastered: c.mastered ?? 0,
      recordings: c.recordings ?? 0,
    };
  }

  function renderToolbars() {
    const c = recalcCounts();
    view.querySelector("#wbTypeChips").innerHTML = `
      <button class="chip soft ${state.type === "all" ? "active" : ""}" data-type="all" type="button">全部 ${c.total}</button>
      <button class="chip soft ${state.type === "word" ? "active" : ""}" data-type="word" type="button">单词 ${c.words}</button>
      <button class="chip soft ${state.type === "phrase" ? "active" : ""}" data-type="phrase" type="button">短语 ${c.phrases}</button>`;
    view.querySelector("#wbStatusChips").innerHTML = `
      <button class="chip soft ${state.status === "all" ? "active" : ""}" data-status="all" type="button">全部状态</button>
      <button class="chip soft ${state.status === "new" ? "active" : ""}" data-status="new" type="button">新加入 ${c.new}</button>
      <button class="chip soft ${state.status === "learning" ? "active" : ""}" data-status="learning" type="button">学习中 ${c.learning}</button>
      <button class="chip soft ${state.status === "mastered" ? "active" : ""}" data-status="mastered" type="button">已掌握 ${c.mastered}</button>`;
    view.querySelector("#wbStats").innerHTML = `
      <span class="wb-stat">${icon("book")} 共 <b>${c.total}</b> 个词 / 短语</span>
      <span class="wb-stat">${icon("checkSquare")} 已掌握 <b>${c.mastered}</b></span>
      <span class="wb-stat">${icon("mic")} 发音录音 <b>${c.recordings}</b> 条</span>
      <span class="wb-stat">${icon("sparkles")} 新加入 <b>${c.new}</b> · 学习中 <b>${c.learning}</b></span>`;
    view.querySelectorAll("#wbTypeChips [data-type]").forEach((b) => b.addEventListener("click", () => {
      state.type = b.dataset.type;
      if (state.type !== "all" || state.status !== "all" || state.q.trim()) loadFilteredFromServer();
      else { renderToolbars(); renderGrid(); }
    }));
    view.querySelectorAll("#wbStatusChips [data-status]").forEach((b) => b.addEventListener("click", () => {
      state.status = b.dataset.status;
      if (state.type !== "all" || state.status !== "all" || state.q.trim()) loadFilteredFromServer();
      else { renderToolbars(); renderGrid(); }
    }));
  }

  function filtered() {
    const q = state.q.trim().toLowerCase();
    return data.items.filter((e) => {
      if (state.type !== "all" && e.item_type !== state.type) return false;
      if (state.status !== "all" && e.status !== state.status) return false;
      if (q && !e.term.toLowerCase().includes(q) && !(e.meaning_zh || "").toLowerCase().includes(q) && !(e.en_def || "").toLowerCase().includes(q) && !(e.usage_pattern || "").toLowerCase().includes(q)) return false;
      return true;
    });
  }

  function recordingsHtml(e) {
    const recs = e.recordings || [];
    if (!recs.length) return "";
    return recs.map((r) => `<div class="wb-rec-item" data-rec-id="${r.id}">
      <span class="mono" style="flex:none">${fmtTime(r.duration_ms || 0)}</span>
      <audio controls preload="none" src="${esc(withMediaToken(r.url))}"></audio>
      <span class="rec-meta">${fmtDate(r.created_at)}</span>
      <button class="icon-btn flat danger" type="button" data-del-rec="${r.id}" title="删除这条录音" aria-label="删除录音">${icon("trash")}</button>
    </div>`).join("");
  }

  // 筛选/搜索涉及全量数据：如果还有未加载的页，从服务端按条件拉取（服务端过滤），
  // 而不是只过滤已加载的这一页。
  async function loadFilteredFromServer() {
    const p = new URLSearchParams();
    if (state.q.trim()) p.set("q", state.q.trim());
    if (state.type !== "all") p.set("type", state.type);
    if (state.status !== "all") p.set("status", state.status);
    const qs = p.toString();
    try {
      const resp = await get(`/wordbook${qs ? "?" + qs : ""}`);
      if (stopped) return;
      // DEF-02：服务端 counts.total 是全量词本数（不受筛选影响），保留它即可区分「真的没词」与「筛选无匹配」。
      data = { ...data, items: resp.items || [], counts: resp.counts || data.counts, has_more: false, filtered: !!qs };
      state.hasMore = false;
      renderToolbars();
      renderGrid();
    } catch (e) { /* keep current */ }
  }

  function renderGrid() {
    const items = filtered();
    const totalEntries = recalcCounts().total;
    if (!totalEntries) {
      gridEl.innerHTML = `<div class="empty" style="padding:56px 24px">
        <span style="display:contents;color:var(--muted-2)">${icon("book")}</span>
        <strong>单词本还是空的</strong>
        <div class="small" style="max-width:380px">打开任意一节精听课程，在右侧「重点词汇与短语」里勾选词汇加入单词本，再回来录下你的发音。</div>
        <a class="btn soft" href="#/home">${icon("sparkles")} 去挑一节精听课</a>
      </div>`;
      return;
    }
    if (!items.length) {
      gridEl.innerHTML = `<div class="empty" style="padding:44px 24px"><span style="display:contents;color:var(--muted-2)">${icon("search")}</span><strong>没有匹配的单词</strong><div class="small">没有符合条件的词，换一个筛选条件或清空搜索关键词试试。</div><button class="btn soft sm" id="wbClearFilter" type="button">清空筛选</button></div>`;
      const clear = gridEl.querySelector("#wbClearFilter");
      if (clear) clear.addEventListener("click", () => {
        state.q = ""; state.type = "all"; state.status = "all"; searchEl.value = "";
        // 重新拉取全量第一页，避免只清空状态却仍显示上次筛选的空结果。
        loadFilteredFromServer();
      });
      return;
    }
    const more = state.hasMore && state.type === "all" && state.status === "all" && !state.q.trim()
      ? `<div class="row" style="justify-content:center;margin:18px 0 6px"><button class="btn soft" id="wbLoadMore" type="button">${state.loadingMore ? "加载中…" : `加载更多（已显示 ${items.length} / ${data.total ?? data.counts?.total ?? items.length}）`}</button></div>`
      : "";
    gridEl.innerHTML = `<div class="wb-grid">${items.map(cardHtml).join("")}</div>${more}`;
    hydrate(gridEl);
    const moreBtn = gridEl.querySelector("#wbLoadMore");
    if (moreBtn) moreBtn.addEventListener("click", loadMore);
  }

  async function loadMore() {
    if (state.loadingMore || !state.hasMore) return;
    state.loadingMore = true;
    renderGrid();
    try {
      const resp = await get(`/wordbook?limit=${PAGE}&offset=${data.items.length}`);
      if (stopped) return;
      const seen = new Set(data.items.map((e) => e.id));
      for (const it of resp.items || []) if (!seen.has(it.id)) data.items.push(it);
      state.hasMore = !!resp.has_more;
      data.counts = resp.counts || data.counts;
      data.total = resp.total ?? data.total;
    } catch (e) { /* keep */ }
    state.loadingMore = false;
    renderGrid();
  }

  function cardHtml(e) {
    const ctxText = (e.contexts || [])[0]?.text_en || "";
    const hasCtx = !!ctxText;
    return `<div class="wb-card" data-entry="${e.id}">
      <div class="wb-top">
        <div style="min-width:0">
          <div class="wb-term-line">
            <button type="button" class="wb-term word-term-btn" data-word-card="${esc(e.term)}" data-word-type="${esc(e.item_type || "word")}" title="点击查看释义、例句并加入单词本">${esc(e.term)}</button>
            ${wordBadges(e)}
            <span class="badge status-${e.status}" data-status-badge>${STATUS_LABEL[e.status] || e.status}</span>
            <button type="button" class="wb-expand-btn" data-word-detail="${e.id}" title="扩展笔记：语气场景、日常用法、搭配、例句、派生词">${icon("bookOpen")} 扩展</button>
          </div>
          ${e.ipa ? `<div class="wb-ipa">${esc(e.ipa)}</div>` : ""}
        </div>
        <div class="wb-audio">
          ${audioButtons(e).replace('class="v-audio"', 'class="wb-audio"')}
          <button class="icon-btn sm flat danger" type="button" data-delete-entry title="移出单词本" aria-label="移出单词本">${icon("trash")}</button>
        </div>
      </div>
      <div class="wb-meaning">${esc(e.meaning_zh || "")}</div>
      ${e.en_def ? `<div class="wb-endef" lang="en">${esc(e.en_def)}</div>` : ""}
      ${usageHtml(e)}
      ${hasCtx ? `<div class="wb-context">“${highlightTerm(ctxText, e.term)}”</div>` : ""}
      ${e.confusables ? confusableHtml(e.confusables) : ""}
      <div class="wb-source">${e.source_video_id ? `${icon("film")} 来自 <a href="#/video/${esc(e.source_video_id)}">${esc(e.source_title || "精听课程")}</a>` : `${icon("edit")} 手动添加`} <span>· ${fmtDate(e.created_at)}加入</span></div>
      <div class="wb-foot">
        <div class="status-segs" role="group" aria-label="掌握状态">
          ${["new", "learning", "mastered"].map((st) => `<button type="button" data-set-status="${st}" class="${e.status === st ? "active" : ""}">${STATUS_LABEL[st]}</button>`).join("")}
        </div>
        <div class="rec-zone">
          <button class="rec-btn" type="button" data-rec="${e.id}">${icon("mic")} 录发音</button>
          <span class="tiny muted">${(e.recordings || []).length ? `已有 ${e.recordings.length} 条录音` : "还没有录音"}</span>
        </div>
      </div>
      <div class="wb-recordings" data-recs="${e.id}">${recordingsHtml(e)}</div>
    </div>`;
  }

  function entryById(id) { return data.items.find((e) => e.id === Number(id)); }

  function updateStatusDom(entry) {
    const card = gridEl.querySelector(`.wb-card[data-entry="${entry.id}"]`);
    if (!card) return;
    const badge = card.querySelector("[data-status-badge]");
    if (badge) { badge.className = `badge status-${entry.status}`; badge.textContent = STATUS_LABEL[entry.status] || entry.status; }
    card.querySelectorAll("[data-set-status]").forEach((b) => b.classList.toggle("active", b.dataset.setStatus === entry.status));
  }

  function setRecButton(entryId, mode) {
    const card = gridEl.querySelector(`.wb-card[data-entry="${entryId}"]`);
    if (!card) return;
    const btn = card.querySelector("[data-rec]");
    if (!btn) return;
    const oldTimer = card.querySelector(".rec-timer-inline");
    if (oldTimer) oldTimer.remove();
    btn.classList.remove("recording", "uploading");
    if (mode === "recording") {
      btn.classList.add("recording");
      btn.innerHTML = `${icon("square")} 停止并保存`;
      const timer = document.createElement("span");
      timer.className = "rec-timer-inline"; timer.id = `recTimer-${entryId}`; timer.textContent = "00:00";
      btn.insertAdjacentElement("afterend", timer);
    } else if (mode === "saving") {
      btn.classList.add("uploading");
      btn.innerHTML = `<span class="spinner" style="width:13px;height:13px;border-width:1.6px"></span> 保存中…`;
    } else {
      btn.innerHTML = `${icon("mic")} 录发音`;
    }
  }

  async function toggleRecording(entryId) {
    const entry = entryById(entryId);
    if (!entry) return;
    if (state.rec) {
      if (state.rec.entryId !== entryId) { toast("请先停止当前正在进行的录音", "err"); return; }
      await finishRecording();
      return;
    }
    if (!AudioRecorder.supported) { toast("当前浏览器不支持录音，请使用最新版 Chrome / Edge / Safari", "err", 3600); return; }
    try {
      const recorder = new AudioRecorder();
      await recorder.start({
        onTick(ms) { const el = document.getElementById(`recTimer-${entryId}`); if (el) el.textContent = fmtTime(ms); },
      });
      if (stopped) { recorder.cancel(); return; }
      state.rec = { entryId, recorder, busy: false };
      setRecButton(entryId, "recording");
    } catch (err) {
      toast(err instanceof RecorderError ? err.message : "无法开始录音，请检查麦克风权限", "err", 3800);
    }
  }

  async function finishRecording() {
    const cur = state.rec;
    if (!cur || cur.busy) return;
    cur.busy = true;
    const { entryId, recorder } = cur;
    setRecButton(entryId, "saving");
    let result = null;
    try { result = await recorder.stop(); } catch (e) { result = null; }
    if (stopped) { state.rec = null; return; }
    if (!result || !result.blob || result.blob.size < 300 || result.durationMs < 300) {
      state.rec = null;
      setRecButton(entryId, "idle");
      toast("录音太短了，请按住读完整个单词再停止", "err");
      return;
    }
    try {
      const fd = new FormData();
      fd.append("file", result.blob, `pronunciation.${extFromMime(result.mime || result.blob.type)}`);
      fd.append("duration_ms", String(result.durationMs));
      const resp = await api(`/wordbook/${entryId}/recordings`, { method: "POST", formData: fd, timeout: 60000 });
      const idx = data.items.findIndex((e) => e.id === entryId);
      if (idx >= 0) data.items[idx] = resp.entry;
      state.rec = null;
      renderToolbars(); renderGrid(); ctx.refreshStats();
      toast("发音已保存到单词本");
    } catch (err) {
      state.rec = null;
      setRecButton(entryId, "idle");
      toast(err.message || "保存录音失败，请重试", "err", 3600);
    }
  }

  gridEl.addEventListener("click", async (e) => {
    const playBtn = e.target.closest("[data-play-term]");
    if (playBtn) return; // handled globally in ui.js
    if (e.target.closest("[data-word-card]")) return; // handled globally in word-card.js
    const wdBtn = e.target.closest("[data-word-detail]");
    if (wdBtn) {
      const entry = entryById(wdBtn.dataset.wordDetail);
      if (entry) openWordDetail(entry.term, { itemType: entry.item_type });
      return;
    }
    const recBtn = e.target.closest("[data-rec]");
    if (recBtn) { await toggleRecording(Number(recBtn.dataset.rec)); return; }
    const delRec = e.target.closest("[data-del-rec]");
    if (delRec) {
      const rid = Number(delRec.dataset.delRec);
      if (state.rec) { toast("请先结束当前录音，再删除录音", "err"); return; }
      const ok = await confirmDialog({ title: "删除这条发音录音？", message: "删除后无法恢复，单词本身仍会保留在单词本里。", confirmText: "删除录音", danger: true });
      if (!ok) return;
      try {
        const resp = await del(`/wordbook/recordings/${rid}`);
        const idx = data.items.findIndex((x) => x.id === resp.entry.id);
        if (idx >= 0) data.items[idx] = resp.entry;
        renderToolbars(); renderGrid(); ctx.refreshStats();
        toast("录音已删除");
      } catch (err) { toast(err.message || "删除失败", "err"); }
      return;
    }
    const statusBtn = e.target.closest("[data-set-status]");
    if (statusBtn) {
      const card = statusBtn.closest(".wb-card");
      const entry = entryById(card?.dataset.entry);
      if (!entry) return;
      const next = statusBtn.dataset.setStatus;
      if (next === entry.status) return;
      statusBtn.disabled = true;
      try {
        const resp = await patch(`/wordbook/${entry.id}`, { status: next });
        Object.assign(entry, resp.entry);
        updateStatusDom(entry);
        renderToolbars();
        ctx.refreshStats();
        toast(next === "mastered" ? `「${entry.term}」标记为已掌握` : next === "learning" ? `「${entry.term}」开始学习中` : "已重置为新加入");
      } catch (err) { toast(err.message || "更新状态失败", "err"); statusBtn.disabled = false; }
      return;
    }
    const delEntry = e.target.closest("[data-delete-entry]");
    if (delEntry) {
      if (state.rec) { toast("请先结束当前录音，再移出单词本", "err"); return; }
      const card = delEntry.closest(".wb-card");
      const entry = entryById(card?.dataset.entry);
      if (!entry) return;
      const ok = await confirmDialog({ title: `把「${entry.term}」移出单词本？`, message: "这个词的发音录音也会一并删除。之后仍然可以在课程页重新加入。", confirmText: "移出单词本", danger: true });
      if (!ok) return;
      try {
        await del(`/wordbook/${entry.id}`);
        data.items = data.items.filter((x) => x.id !== entry.id);
        renderToolbars(); renderGrid(); ctx.refreshStats();
        toast("已移出单词本");
      } catch (err) { toast(err.message || "删除失败", "err"); }
    }
  });

  let searchTimer = null;
  searchEl.addEventListener("input", () => {
    state.q = searchEl.value;
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => {
      if (state.q.trim() || state.type !== "all" || state.status !== "all") loadFilteredFromServer();
      else renderGrid();
    }, 220);
  });
  const onWordbookAdded = async () => {
    if (stopped) return;
    try {
      // 新词加入后重新拉第一页（保留当前筛选：若有筛选走服务端过滤）。
      if (state.type !== "all" || state.status !== "all" || state.q.trim()) { await loadFilteredFromServer(); }
      else {
        data = await get(`/wordbook?limit=${PAGE}&offset=0`);
        state.hasMore = !!data.has_more;
        renderToolbars();
        renderGrid();
      }
      ctx.refreshStats();
    } catch (e) { /* noop */ }
  };
  window.addEventListener("lingua:wordbook-added", onWordbookAdded);
  ctx.onCleanup(() => {
    stopped = true;
    window.removeEventListener("lingua:wordbook-added", onWordbookAdded);
    if (state.rec) { try { state.rec.recorder.cancel(); } catch (e) { /* noop */ } state.rec = null; }
  });

  renderToolbars();
  renderGrid();
}
