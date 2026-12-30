// 快捷词卡：界面上任意英文词语点击后即时显示释义、音标、发音、例句，并可加入单词本或查看完整扩展页
import { get, post } from "./api.js";
import { icon, esc, openModal, toast, highlightTerm, wordAudioUrl, speakerBtn, markQuickAdded } from "./ui.js";
import { openWordDetail } from "./word-detail.js";

const TAG_LABELS = { cet4: "四级", cet6: "六级", tem4: "专四", tem8: "专八", ky: "考研", toefl: "托福", ielts: "雅思", gre: "GRE", gk: "高中", zk: "初中" };
const LEVEL_LABELS = { zk: "初中", gk: "高中", cet4: "四级", cet6: "六级", tem4: "专四", tem8: "专八", advanced: "进阶", basic: "基础", extended: "拓展" };

function toneCls(tone) {
  const t = String(tone || "");
  if (/视语境|因语境/.test(t) || (/积极/.test(t) && /消极|冒犯/.test(t))) return "mixed";
  if (/积极|褒义/.test(t)) return "pos";
  if (/消极|冒犯|不耐烦|贬义/.test(t)) return "neg";
  return "neutral";
}

function badgesHtml(d) {
  if (d.item_type === "phrase") return `<span class="badge phrase">短语</span>`;
  const tags = d.cet_tags || [];
  const html = tags.slice(0, 3).map((raw) => `<span class="badge ${esc(raw)}">${esc(TAG_LABELS[raw] || raw)}</span>`).join("");
  if (html) return html;
  return `<span class="badge extended">${esc(LEVEL_LABELS[d.level] || "拓展")}</span>`;
}

function routeVideoId() {
  const m = (location.hash || "").match(/^#\/video\/([^/?]+)/);
  return m ? decodeURIComponent(m[1]) : "";
}

function contextFrom(el) {
  let node = el.closest(".wd-example");
  if (node) {
    return {
      en: node.querySelector(".wd-example-en")?.textContent || "",
      zh: node.querySelector(".wd-example-zh")?.textContent || "",
    };
  }
  node = el.closest(".wd-pattern");
  if (node) {
    return {
      en: node.querySelector(".wd-ex-en")?.textContent || "",
      zh: node.querySelector(".wd-ex-zh")?.textContent || "",
    };
  }
  node = el.closest(".sentence-card");
  if (node) {
    return {
      en: node.querySelector(".s-en")?.textContent || "",
      zh: node.querySelector(".s-zh")?.textContent || "",
    };
  }
  node = el.closest(".video-caption");
  if (node) {
    return {
      en: node.querySelector(".cap-en")?.textContent || "",
      zh: node.querySelector(".cap-zh")?.textContent || "",
    };
  }
  node = el.closest(".reveal-context, .v-context, .wb-context");
  if (node) {
    return { en: (node.textContent || "").replace(/^[“"']+|[”"']+$/g, "").trim(), zh: "" };
  }
  return { en: "", zh: "" };
}

function loadingHtml(term) {
  return `<div class="wc-modal wc-loading">
    <span class="spinner" style="width:22px;height:22px"></span>
    <strong>正在查询「${esc(term)}」…</strong>
  </div>`;
}

function cardHtml(d, { enriching = false } = {}) {
  const term = d.term || "";
  const lemma = d.lemma || "";
  const ipa = d.ipa || "";
  const senses = d.senses || [];
  const examples = d.examples || [];
  const style = d.style && (d.style.register || d.style.tone) ? d.style : null;
  const playTerm = d.audio_term || (lemma && d.item_type === "word" ? lemma : term);
  const audioItem = {
    term: playTerm,
    audio_us_url: d.audio_us_url || wordAudioUrl(playTerm, "us"),
    audio_uk_url: d.audio_uk_url || wordAudioUrl(playTerm, "uk"),
    audio_us_avail: d.audio_us_avail,
    audio_uk_avail: d.audio_uk_avail,
  };

  const sensesHtml = senses.length
    ? `<ul class="wc-senses">${senses.map((s) => `<li>${s.pos ? `<span class="wc-pos">${esc(s.pos)}</span>` : ""}<span>${esc(s.meaning_zh || "")}</span></li>`).join("")}</ul>`
    : d.meaning_zh
      ? `<div class="wc-meaning">${esc(d.meaning_zh)}</div>`
      : "";

  const styleHtml = style
    ? `<div class="wc-style">
        ${style.register ? `<span class="wd-pill wd-register">${icon("globe")} 语体：${esc(style.register)}</span>` : ""}
        ${style.tone ? `<span class="wd-pill wd-tone ${toneCls(style.tone)}">${icon("sparkles")} 语气：${esc(style.tone)}</span>` : ""}
        ${style.pragmatic ? `<p class="wc-pragmatic">${esc(style.pragmatic)}</p>` : ""}
      </div>`
    : "";

  const examplesHtml = examples.length
    ? `<div class="wc-section">
        <h4>${icon("fileText")} 例句</h4>
        <div class="wc-examples">${examples.map((ex) => `<div class="wc-example">
          <div class="wc-ex-en" lang="en">${highlightTerm(ex.en, lemma || term)}</div>
          ${ex.zh ? `<div class="wc-ex-zh">${esc(ex.zh)}</div>` : ""}
        </div>`).join("")}</div>
      </div>`
    : "";

  const addLabel = d.in_wordbook ? `${icon("check")} 已在单词本` : `${icon("bookmark")} 加入单词本`;
  const notFound = !d.found && !senses.length && !d.meaning_zh
    ? `<div class="wc-notfound">${icon("info")}<div><strong>离线词库暂未收录这个写法</strong><span>可以点「查看完整扩展页」让 AI 生成释义和例句，或直接加入单词本稍后再学。</span></div></div>`
    : "";

  return `<div class="wc-modal" data-wc-term="${esc(term)}">
    <div class="wc-head">
      <div class="wc-title-wrap">
        <div class="wc-title-line">
          <h2>${esc(term)}</h2>
          ${ipa ? `<span class="wc-ipa">${esc(ipa)}</span>` : ""}
          ${badgesHtml(d)}
        </div>
        <div class="wc-meta">
          ${lemma ? `<button type="button" class="wc-lemma" data-word-card="${esc(lemma)}" data-word-type="word">原形：${esc(lemma)}</button>` : ""}
          ${d.item_type === "phrase" ? `<span class="tiny muted">短语 / 固定搭配 · 点击例句里的词也能继续查</span>` : ""}
        </div>
      </div>
      <div class="wc-tools">
        ${speakerBtn(audioItem, "us", { cls: "pron-btn wc-say", inner: " 美音" })}
        ${speakerBtn(audioItem, "uk", { cls: "pron-btn wc-say", inner: " 英音" })}
        <button type="button" class="icon-btn flat" id="wcCloseX" title="关闭" aria-label="关闭">${icon("x")}</button>
      </div>
    </div>
    <div class="wc-body">
      ${notFound}
      ${styleHtml}
      ${sensesHtml}
      ${d.en_def ? `<div class="wc-endef" lang="en"><b>EN</b> ${esc(d.en_def)}</div>` : ""}
      ${d.usage_pattern ? `<div class="usage-line wc-usage"><span class="usage-tag">用法</span><span class="usage-text">${esc(d.usage_pattern)}</span></div>` : ""}
      ${examplesHtml}
      ${enriching ? `<div class="wc-pending"><span class="spinner" style="width:14px;height:14px"></span> 正在生成例句与语气用法…</div>` : ""}
    </div>
    <div class="wc-foot">
      <button type="button" class="btn sm ${d.in_wordbook ? "soft" : ""}" id="wcAddBtn" ${d.in_wordbook ? "disabled" : ""}>${addLabel}</button>
      <button type="button" class="btn outline sm" id="wcDetailBtn">${icon("bookOpen")} 查看完整扩展页</button>
    </div>
  </div>`;
}

function dispatchAdded(entry, added, existing) {
  try {
    window.dispatchEvent(new CustomEvent("lingua:wordbook-added", {
      detail: {
        term: entry.term || "",
        lemma: entry.lemma || "",
        term_key: entry.lemma_key || "",
        item_type: entry.item_type || "word",
        entry,
        added,
        existing,
      },
    }));
  } catch (e) { /* noop */ }
}

export function openWordCard(term, { itemType = "word", videoId = "", contextEn = "", contextZh = "" } = {}) {
  const clean = String(term || "").trim();
  if (!clean) return;
  const kind = itemType === "phrase" ? "phrase" : "word";
  const vid = videoId || routeVideoId();
  let state = { data: null, loading: true, error: "" };

  openModal(loadingHtml(clean), {
    width: "min(580px, 96vw)",
    onMount(panel, close) {
      let addBusy = false;

      const bind = () => {
        panel.querySelectorAll("[data-close-modal]").forEach((b) => b.addEventListener("click", close));
        panel.querySelector("#wcCloseX")?.addEventListener("click", close);
        panel.querySelector("#wcDetailBtn")?.addEventListener("click", () => {
          const d = state.data || {};
          openWordDetail(d.lemma || d.term || clean, { itemType: kind, videoId: vid });
        });
        const addBtn = panel.querySelector("#wcAddBtn");
        addBtn?.addEventListener("click", async () => {
          const d = state.data;
          if (!d || addBusy || d.in_wordbook) return;
          addBusy = true;
          addBtn.disabled = true;
          addBtn.innerHTML = "加入中…";
          try {
            const payload = {
              term: d.lemma || d.term || clean,
              item_type: d.item_type || kind,
              ipa: d.ipa || "",
              meaning_zh: d.meaning_zh || (d.senses?.[0]?.meaning_zh) || "",
              en_def: d.en_def || "",
              usage_pattern: d.usage_pattern || "",
              level: d.level || "",
              cet_tags: d.cet_tags || [],
              contexts: (d.examples || []).slice(0, 2).map((ex) => ({ text_en: ex.en, text_zh: ex.zh || "" })),
              source_video_id: vid || null,
            };
            const resp = await post("/wordbook", payload);
            d.in_wordbook = true;
            state.data = d;
            addBusy = false;
            const entry = resp.entry || {};
            markQuickAdded(entry.term || payload.term || d.term || clean);
            addBtn.classList.add("soft");
            addBtn.innerHTML = `${icon("check")} 已在单词本`;
            addBtn.disabled = true;
            const titleEl = panel.querySelector(".wc-title-line");
            if (titleEl && !panel.querySelector(".wc-added-note")) {
              const note = document.createElement("span");
              note.className = "badge ok wc-added-note";
              note.innerHTML = `${icon("check")} 已在单词本`;
              titleEl.appendChild(note);
            }
            dispatchAdded(entry, resp.added, resp.existing);
            toast(resp.added ? `已加入单词本：${entry.term || payload.term}` : `单词本里已有：${entry.term || payload.term}`);
          } catch (err) {
            addBusy = false;
            addBtn.disabled = false;
            addBtn.innerHTML = `${icon("bookmark")} 加入单词本`;
            toast(err.message || "加入单词本失败", "err");
          }
        });
      };

      const paint = () => {
        if (!document.body.contains(panel)) return;
        panel.innerHTML = state.loading ? loadingHtml(clean) : cardHtml(state.data || { term: clean, item_type: kind }, { enriching: state.enriching });
        bind();
      };

      const enrichInBackground = async (d) => {
        // Missing examples (or unknown words) are filled in by the rich detail endpoint; cached results are instant.
        try {
          const qs = new URLSearchParams({ term: d.lemma || d.term || clean, type: kind });
          if (vid) qs.set("video_id", vid);
          const detail = await get(`/words/detail?${qs.toString()}`, { timeout: 120000 });
          if (!document.body.contains(panel)) return;
          const cur = state.data;
          if (!cur) return;
          if (Array.isArray(detail.examples) && detail.examples.length) cur.examples = detail.examples.slice(0, 5);
          if (!(cur.senses || []).length && (detail.senses || []).length) {
            cur.senses = detail.senses.slice(0, 4);
            cur.meaning_zh = detail.meaning_zh || detail.senses[0].meaning_zh || cur.meaning_zh || "";
          }
          if (!cur.ipa && detail.ipa) cur.ipa = detail.ipa;
          if (!cur.en_def && detail.en_def) cur.en_def = detail.en_def;
          if (!cur.usage_pattern && detail.usage_pattern) cur.usage_pattern = detail.usage_pattern;
          if (!cur.style && detail.style) cur.style = detail.style;
          if (!cur.level && detail.level) cur.level = detail.level;
          if (detail.found !== false) cur.found = true;
          cur.detail_cached = true;
          state.enriching = false;
          paint();
        } catch (e) {
          if (!document.body.contains(panel)) return;
          state.enriching = false;
          paint();
        }
      };

      (async () => {
        try {
          const qs = new URLSearchParams({ term: clean, type: kind });
          if (vid) qs.set("video_id", vid);
          if (contextEn) qs.set("context_en", contextEn);
          if (contextZh) qs.set("context_zh", contextZh);
          const data = await get(`/words/quick?${qs.toString()}`, { timeout: 20000 });
          if (!document.body.contains(panel)) return;
          state = { data, loading: false, error: "", enriching: false };
          paint();
          const needEnrich = !!data.ai_enabled && !data.detail_cached && (
            !(data.examples || []).length || (!(data.senses || []).length && !data.meaning_zh)
          );
          if (needEnrich) {
            state.enriching = true;
            paint();
            enrichInBackground(data);
          }
        } catch (err) {
          if (!document.body.contains(panel)) return;
          state = {
            data: { term: clean, item_type: kind, found: false, senses: [], examples: [] },
            loading: false,
            error: err.message || "查询失败",
          };
          paint();
          const body = panel.querySelector(".wc-body");
          if (body) body.insertAdjacentHTML("afterbegin", `<div class="wc-notfound">${icon("alert")}<div><strong>查询失败</strong><span>${esc(state.error)}</span></div></div>`);
        }
      })();
    },
  });
}

// Direct "add to wordbook" button on confusable / related-word chips.
if (typeof document !== "undefined") {
  document.addEventListener("click", async (e) => {
    const btn = e.target.closest("[data-quick-add]");
    if (!btn) return;
    e.preventDefault();
    e.stopPropagation();
    if (btn.disabled || btn.dataset.busy) return;
    const term = (btn.dataset.quickAdd || "").trim();
    if (!term) return;
    const old = btn.innerHTML;
    btn.dataset.busy = "1";
    btn.disabled = true;
    btn.innerHTML = `<span class="spinner" style="width:11px;height:11px"></span>`;
    try {
      const resp = await post("/wordbook", {
        term,
        item_type: btn.dataset.quickType === "phrase" ? "phrase" : "word",
        meaning_zh: btn.dataset.quickMeaning || "",
        ipa: btn.dataset.quickIpa || "",
      });
      btn.classList.add("done");
      btn.innerHTML = icon("check");
      btn.title = "已在单词本";
      delete btn.dataset.busy;
      const entry = resp.entry || {};
      markQuickAdded(term);
      markQuickAdded(entry.term || "");
      dispatchAdded(entry, resp.added, resp.existing);
      toast(resp.added ? `已加入单词本：${entry.term || term}` : `单词本里已有：${entry.term || term}`);
    } catch (err) {
      btn.disabled = false;
      btn.innerHTML = old;
      delete btn.dataset.busy;
      toast(err.message || "加入单词本失败", "err");
    }
  });
}

// One global delegated listener: any [data-word-card] element anywhere in the UI opens the quick card.
if (typeof document !== "undefined") {
  document.addEventListener("click", (e) => {
    const el = e.target.closest("[data-word-card]");
    if (!el) return;
    if (e.target.closest("[data-play-term]")) return;
    const term = (el.dataset.wordCard || "").trim();
    if (!term) return;
    e.preventDefault();
    const ctx = contextFrom(el);
    openWordCard(term, {
      itemType: el.dataset.wordType === "phrase" ? "phrase" : "word",
      videoId: el.dataset.videoId || "",
      contextEn: ctx.en,
      contextZh: ctx.zh,
    });
  });
}

export { dispatchAdded };
