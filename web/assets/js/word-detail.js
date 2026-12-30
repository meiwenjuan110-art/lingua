// 单词 / 短语扩展页（扇贝式词卡）：释义、语气场景、日常用法、搭配、例句、派生词、近反义词、词源
import { get, post } from "./api.js";
import { icon, esc, openModal, closeModal, toast, highlightTerm, speakerBtn, isQuickAdded, markQuickAdded } from "./ui.js";

const TAG_LABELS = { cet4: "四级", cet6: "六级", tem4: "专四", tem8: "专八", ky: "考研", toefl: "托福", ielts: "雅思", gre: "GRE", gk: "高中", zk: "初中" };
const LEVEL_LABELS = { cet4: "四级", cet6: "六级", tem4: "专四", tem8: "专八", advanced: "进阶", basic: "基础", extended: "拓展" };

function toneInfo(tone) {
  const text = String(tone || "中性");
  if (/视语境|因语境|双刃/.test(text) || (/积极/.test(text) && /消极|冒犯/.test(text))) return { cls: "mixed", label: text };
  if (/积极|褒义/.test(text)) return { cls: "pos", label: text };
  if (/消极|冒犯|不耐烦|贬义|粗鲁/.test(text)) return { cls: "neg", label: text };
  return { cls: "neutral", label: text };
}

function badgesHtml(detail) {
  if (detail.item_type === "phrase") return `<span class="badge phrase">短语</span>`;
  const tags = detail.cet_tags || [];
  const html = tags.slice(0, 3).map((raw) => `<span class="badge ${esc(raw)}">${esc(TAG_LABELS[raw] || raw)}</span>`).join("");
  if (html) return html;
  return `<span class="badge extended">${esc(LEVEL_LABELS[detail.level] || "拓展")}</span>`;
}

function audioBtns(detail) {
  return `<div class="wd-audio-btns">
    ${speakerBtn(detail, "us", { cls: "pron-btn", inner: " 美音" })}
    ${speakerBtn(detail, "uk", { cls: "pron-btn", inner: " 英音" })}
  </div>`;
}


function relationChip(x, field, cls = "", allowCommon = true) {
  const word = String(x?.[field] || "").trim();
  if (!word) return "";
  const isWord = /^[A-Za-z][A-Za-z'’\-]*$/.test(word);
  const type = isWord ? "word" : "phrase";
  const ipa = x.ipa || "";
  const audioItem = { ...x, term: word };
  const common = allowCommon && x.common ? `<em class="wd-common">常用</em>` : "";
  const pos = field === "word" && x.pos ? `<i>${esc(x.pos)}</i>` : "";
  const meaning = x.meaning_zh || "";
  const added = isQuickAdded(word);
  return `<span class="wd-word-chip ${cls}">
    <button type="button" class="wd-word-main" data-word-card="${esc(word)}" data-word-type="${type}" title="点击查看释义、例句并加入单词本"><strong>${esc(word)}</strong>${pos}${common}${ipa ? `<em class="wd-word-ipa">${esc(ipa)}</em>` : ""}${meaning ? `<span>${esc(meaning)}</span>` : ""}</button>
    ${speakerBtn(audioItem, "us", { cls: "wd-say", inner: '<span class="acc">US</span>' })}
    ${speakerBtn(audioItem, "uk", { cls: "wd-say", inner: '<span class="acc">UK</span>' })}
    <button type="button" class="wd-add${added ? " done" : ""}" data-quick-add="${esc(word)}" data-quick-type="${type}" data-quick-meaning="${esc(meaning)}" data-quick-ipa="${esc(ipa)}" title="${added ? "已在单词本" : "加入单词本"}" aria-label="${added ? "已在单词本" : `把 ${esc(word)} 加入单词本`}" ${added ? "disabled" : ""}>${added ? icon("check") : icon("plus")}</button>
  </span>`;
}

function loadingHtml(term, itemType) {
  return `<div class="wd-modal">
    <div class="wd-loading">
      <span class="spinner" style="width:26px;height:26px"></span>
      <strong>正在生成「${esc(term)}」的扩展笔记…</strong>
      <p>${itemType === "phrase" ? "短语" : "单词"}的语气场景、日常用法、搭配、例句和近反义词都会一次整理好；首次约需 10 秒，之后会直接读取本地缓存。</p>
      <button type="button" class="btn ghost sm" data-close-modal>先关闭</button>
    </div>
  </div>`;
}

function detailHtml(d, itemType) {
  const term = d.term || "";
  const style = d.style || {};
  const tone = toneInfo(style.tone);
  const senses = d.senses || [];
  const usageNotes = d.usage_notes || [];
  const patterns = d.patterns || [];
  const examples = d.examples || [];
  const derivatives = d.derivatives || [];
  const synonyms = d.synonyms || [];
  const antonyms = d.antonyms || [];
  const usagePattern = d.usage_pattern || "";
  const blocks = [];

  if (senses.length) {
    blocks.push(`<section class="wd-section">
      <h3>${icon("bookOpen")} 释义</h3>
      <ol class="wd-senses">${senses.map((s) => `<li>${s.pos ? `<span class="wd-pos">${esc(s.pos)}</span>` : ""}<span>${esc(s.meaning_zh || "")}</span></li>`).join("")}</ol>
      ${d.en_def ? `<div class="wd-endef" lang="en"><b>EN</b> ${esc(d.en_def)}</div>` : ""}
    </section>`);
  }

  const hasStyle = style.register || style.tone || style.register_note || style.tone_note || style.pragmatic;
  if (hasStyle) {
    blocks.push(`<section class="wd-section wd-style-section">
      <h3>${icon("message")} 语气与使用场景</h3>
      <div class="wd-pills">
        ${style.register ? `<span class="wd-pill wd-register">${icon("globe")} 语体：${esc(style.register)}</span>` : ""}
        ${style.tone ? `<span class="wd-pill wd-tone ${tone.cls}">${icon("sparkles")} 语气：${esc(tone.label)}</span>` : ""}
      </div>
      <div class="wd-style-rows">
        ${style.register_note ? `<div class="wd-style-row"><span class="wd-row-key">口语 / 书面</span><span>${esc(style.register_note)}</span></div>` : ""}
        ${style.tone_note ? `<div class="wd-style-row"><span class="wd-row-key">情绪色彩</span><span>${esc(style.tone_note)}</span></div>` : ""}
      </div>
      ${style.pragmatic ? `<div class="wd-pragmatic"><strong>${icon("alert")} 潜台词与使用提醒</strong><p>${esc(style.pragmatic)}</p></div>` : ""}
    </section>`);
  }

  if (usageNotes.length) {
    blocks.push(`<section class="wd-section">
      <h3>${icon("sparkles")} 日常用法</h3>
      <ul class="wd-notes">${usageNotes.map((n) => `<li>${esc(n)}</li>`).join("")}</ul>
    </section>`);
  }

  if (usagePattern || patterns.length) {
    const patternRows = patterns.map((p) => `<div class="wd-pattern">
      <div class="wd-pattern-head"><strong>${esc(p.pattern || "")}</strong>${p.meaning_zh ? `<span>${esc(p.meaning_zh)}</span>` : ""}</div>
      ${p.example_en ? `<div class="wd-pattern-ex"><span class="wd-ex-en" lang="en">${highlightTerm(p.example_en, term)}</span>${p.example_zh ? `<span class="wd-ex-zh">${esc(p.example_zh)}</span>` : ""}</div>` : ""}
    </div>`).join("");
    blocks.push(`<section class="wd-section">
      <h3>${icon("list")} 词组搭配与用法</h3>
      ${usagePattern ? `<div class="wd-usage-pattern"><span class="usage-tag">用法</span><span>${esc(usagePattern)}</span></div>` : ""}
      ${patternRows ? `<div class="wd-patterns">${patternRows}</div>` : ""}
    </section>`);
  }

  if (examples.length) {
    blocks.push(`<section class="wd-section">
      <h3>${icon("fileText")} 例句</h3>
      <div class="wd-examples">${examples.map((ex) => `<div class="wd-example">
        <div class="wd-example-en" lang="en">${highlightTerm(ex.en, term)}</div>
        ${ex.zh ? `<div class="wd-example-zh">${esc(ex.zh)}</div>` : ""}
      </div>`).join("")}</div>
    </section>`);
  }

  if (derivatives.length) {
    blocks.push(`<section class="wd-section">
      <h3>${icon("layers")} 同根词 / 派生词</h3>
      <div class="wd-word-chips">${derivatives.map((x) => relationChip(x, "word", "", false)).join("")}</div>
    </section>`);
  }

  if (synonyms.length || antonyms.length) {
    const rel = (title, list, cls) => `<div class="wd-rel-group">
      <h4>${title}</h4>
      <div class="wd-word-chips">${list.map((x) => relationChip(x, "term", cls, true)).join("")}</div>
    </div>`;
    blocks.push(`<section class="wd-section">
      <h3>${icon("globe")} 近义词 / 反义词</h3>
      <div class="wd-relation">${synonyms.length ? rel("近义词", synonyms, "") : ""}${antonyms.length ? rel("反义词", antonyms, "ant") : ""}</div>
    </section>`);
  }

  if (d.etymology) {
    blocks.push(`<section class="wd-section wd-etymology">
      <h3>${icon("zap")} 词源与记忆</h3>
      <p>${esc(d.etymology)}</p>
    </section>`);
  }

  if (!blocks.length) {
    blocks.push(`<div class="empty" style="padding:28px 16px"><span data-ico="info" style="display:contents"></span><strong>暂时没有更多内容</strong><p>可以点右上角「重新生成」再试一次，或稍后再来看。</p></div>`);
  }

  const sourceNote = d.source === "ai"
    ? `${icon("sparkles")} 由 ${esc(d.model || "AI 模型")} 生成 · 本地缓存${d.cached ? "" : "（新生成）"} · 内容仅供学习参考`
    : `${icon("info")} 离线词库内容 · 在管理端启用 AI 后可生成更丰富的语气、搭配与用法`;

  return `<div class="wd-modal">
    <div class="wd-head">
      <div class="wd-head-main">
        <div class="wd-term-line">
          <h2>${esc(term)}</h2>
          ${d.ipa ? `<span class="wd-ipa">${esc(d.ipa)}</span>` : ""}
          ${badgesHtml(d)}
        </div>
        <div class="wd-head-tools">${audioBtns(d)}<button type="button" class="icon-btn flat" id="wdCloseX" title="关闭" aria-label="关闭">${icon("x")}</button></div>
      </div>
      ${d.ai_error ? `<div class="wd-ai-warn">${icon("alert")} ${esc(d.ai_error)}</div>` : ""}
    </div>
    <div class="wd-body">${blocks.join("")}</div>
    <div class="wd-foot">
      <span class="wd-source">${sourceNote}</span>
      <div class="row wrap">
        <button type="button" class="btn sm ${d.in_wordbook ? "soft" : ""}" id="wdAddBtn" ${d.in_wordbook ? "disabled" : ""}>${d.in_wordbook ? `${icon("check")} 已在单词本` : `${icon("bookmark")} 加入单词本`}</button>
        <button type="button" class="btn ghost sm" id="wdRefreshBtn">${icon("refresh")} 重新生成</button>
        <button type="button" class="btn soft sm" data-close-modal>关闭</button>
      </div>
    </div>
  </div>`;
}

export function openWordDetail(term, { itemType = "word", videoId = "" } = {}) {
  const clean = String(term || "").trim();
  if (!clean) return;
  const kind = itemType === "phrase" ? "phrase" : "word";
  let closed = false;

  openModal(loadingHtml(clean, kind), {
    width: "min(860px, 96vw)",
    onMount(panel, close) {
      const state = { loading: true, detail: null };

      const bind = () => {
        panel.querySelectorAll("[data-close-modal]").forEach((b) => b.addEventListener("click", close));
        panel.querySelector("#wdCloseX")?.addEventListener("click", close);
        panel.querySelector("#wdRefreshBtn")?.addEventListener("click", () => load(true));
        const addBtn = panel.querySelector("#wdAddBtn");
        addBtn?.addEventListener("click", async () => {
          const d = state.detail;
          if (!d || addBtn.disabled) return;
          addBtn.disabled = true;
          addBtn.innerHTML = "加入中…";
          try {
            const payload = {
              term: d.lemma || d.term || clean,
              item_type: d.item_type || kind,
              ipa: d.ipa || "",
              meaning_zh: (d.senses?.[0]?.meaning_zh) || d.meaning_zh || "",
              en_def: d.en_def || "",
              usage_pattern: d.usage_pattern || "",
              level: d.level || "",
              cet_tags: d.cet_tags || [],
              contexts: (d.examples || []).slice(0, 2).map((ex) => ({ text_en: ex.en, text_zh: ex.zh || "" })),
              source_video_id: videoId || null,
            };
            const resp = await post("/wordbook", payload);
            d.in_wordbook = true;
            state.detail = d;
            addBtn.classList.add("soft");
            addBtn.innerHTML = `${icon("check")} 已在单词本`;
            addBtn.disabled = true;
            const entry = resp.entry || {};
            markQuickAdded(entry.term || d.term || clean);
            window.dispatchEvent(new CustomEvent("lingua:wordbook-added", {
              detail: {
                term: entry.term || d.term || clean,
                lemma: entry.lemma || "",
                term_key: entry.lemma_key || "",
                item_type: entry.item_type || d.item_type || kind,
                entry,
                added: resp.added,
                existing: resp.existing,
              },
            }));
            toast(resp.added ? `已加入单词本：${entry.term || d.term || clean}` : `单词本里已有：${entry.term || d.term || clean}`);
          } catch (err) {
            addBtn.disabled = false;
            addBtn.innerHTML = `${icon("bookmark")} 加入单词本`;
            toast(err.message || "加入单词本失败", "err");
          }
        });
      };

      const paint = () => {
        if (closed) return;
        panel.innerHTML = state.loading ? loadingHtml(clean, kind) : detailHtml(state.detail || {}, kind);
        bind();
      };

      const load = async (refresh = false) => {
        state.loading = true;
        state.detail = null;
        paint();
        try {
          const qs = new URLSearchParams({ term: clean, type: kind });
          if (videoId) qs.set("video_id", videoId);
          if (refresh) qs.set("refresh", "1");
          const detail = await get(`/words/detail?${qs.toString()}`, { timeout: 120000 });
          if (closed) return;
          state.detail = detail;
          state.loading = false;
          paint();
          if (refresh) toast(detail.source === "ai" ? "已重新生成扩展笔记" : "AI 暂不可用，已展示离线内容", detail.source === "ai" ? "ok" : "err");
        } catch (err) {
          if (closed) return;
          state.loading = false;
          state.detail = {
            term: clean,
            item_type: kind,
            ai_error: err.message || "扩展笔记加载失败",
            senses: [],
          };
          paint();
        }
      };

      // Track modal closure so late responses do not touch detached nodes.
      const root = panel.closest(".modal-backdrop");
      const observer = new MutationObserver(() => {
        if (!document.body.contains(panel)) {
          closed = true;
          observer.disconnect();
        }
      });
      if (root) observer.observe(root.parentElement || document.body, { childList: true, subtree: false });
      const origClose = close;
      panel.addEventListener("click", (e) => {
        if (e.target.closest("[data-close-modal], #wdCloseX")) {
          closed = true;
          observer.disconnect();
        }
      });
      void origClose;

      load(false);
    },
  });
}

export { closeModal };
