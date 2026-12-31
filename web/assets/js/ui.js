// Shared UI helpers: icons, formatting, toast, modal, audio playback, recorder.

export const ICONS = {
  library: '<rect x="3" y="4" width="7" height="16" rx="1.6"/><rect x="14" y="4" width="7" height="16" rx="1.6"/><path d="M6.5 8h0M17.5 8h0"/>',
  upload: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="17 8 12 3 7 8"/><line x1="12" y1="3" x2="12" y2="15"/>',
  book: '<path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20"/><path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z"/>',
  layers: '<polygon points="12 2 2 7 12 12 22 7 12 2"/><polyline points="2 17 12 22 22 17"/><polyline points="2 12 12 17 22 12"/>',
  info: '<circle cx="12" cy="12" r="10"/><line x1="12" y1="16" x2="12" y2="12"/><line x1="12" y1="8" x2="12.01" y2="8"/>',
  play: '<polygon points="6 3 20 12 6 21 6 3" fill="currentColor" stroke="none"/>',
  pause: '<rect x="6" y="4" width="4" height="16" fill="currentColor" stroke="none"/><rect x="14" y="4" width="4" height="16" fill="currentColor" stroke="none"/>',
  headphones: '<path d="M3 18v-6a9 9 0 0 1 18 0v6"/><path d="M21 19a2 2 0 0 1-2 2h-1a2 2 0 0 1-2-2v-3a2 2 0 0 1 2-2h3zM3 19a2 2 0 0 0 2 2h1a2 2 0 0 0 2-2v-3a2 2 0 0 0-2-2H3z"/>',
  mic: '<path d="M12 1a3 3 0 0 0-3 3v8a3 3 0 0 0 6 0V4a3 3 0 0 0-3-3z"/><path d="M19 10v2a7 7 0 0 1-14 0v-2"/><line x1="12" y1="19" x2="12" y2="23"/><line x1="8" y1="23" x2="16" y2="23"/>',
  check: '<polyline points="20 6 9 17 4 12"/>',
  x: '<line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/>',
  plus: '<line x1="12" y1="5" x2="12" y2="19"/><line x1="5" y1="12" x2="19" y2="12"/>',
  trash: '<polyline points="3 6 5 6 21 6"/><path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"/><path d="M10 11v6M14 11v6"/><path d="M9 6V4a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2"/>',
  arrowRight: '<line x1="5" y1="12" x2="19" y2="12"/><polyline points="12 5 19 12 12 19"/>',
  arrowLeft: '<line x1="19" y1="12" x2="5" y2="12"/><polyline points="12 19 5 12 12 5"/>',
  clock: '<circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/>',
  award: '<circle cx="12" cy="8" r="7"/><polyline points="8.21 13.89 7 23 12 20 17 23 15.79 13.88"/>',
  search: '<circle cx="11" cy="11" r="8"/><line x1="21" y1="21" x2="16.65" y2="16.65"/>',
  refresh: '<polyline points="23 4 23 10 17 10"/><path d="M20.49 15a9 9 0 1 1-2.12-9.36L23 10"/>',
  eye: '<path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z"/><circle cx="12" cy="12" r="3"/>',
  eyeOff: '<path d="M17.94 17.94A10.07 10.07 0 0 1 12 20c-7 0-11-8-11-8a18.45 18.45 0 0 1 5.06-5.94M9.9 4.24A9.12 9.12 0 0 1 12 4c7 0 11 8 11 8a18.5 18.5 0 0 1-2.16 3.19m-6.72-1.07a3 3 0 1 1-4.24-4.24"/><line x1="1" y1="1" x2="23" y2="23"/>',
  film: '<rect x="2" y="2" width="20" height="20" rx="2.18"/><line x1="7" y1="2" x2="7" y2="22"/><line x1="17" y1="2" x2="17" y2="22"/><line x1="2" y1="12" x2="22" y2="12"/><line x1="2" y1="7" x2="7" y2="7"/><line x1="2" y1="17" x2="7" y2="17"/><line x1="17" y1="17" x2="22" y2="17"/><line x1="17" y1="7" x2="22" y2="7"/>',
  link: '<path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71"/><path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71"/>',
  fileText: '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/><line x1="16" y1="13" x2="8" y2="13"/><line x1="16" y1="17" x2="8" y2="17"/>',
  sparkles: '<path d="M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9z"/><path d="M19 15l.9 2.1L22 18l-2.1.9L19 21l-.9-2.1L16 18l2.1-.9z"/>',
  skip: '<polygon points="5 4 15 12 5 20 5 4" fill="currentColor" stroke="none"/><line x1="19" y1="5" x2="19" y2="19"/>',
  rotate: '<polyline points="1 4 1 10 7 10"/><path d="M3.51 15a9 9 0 1 0 2.13-9.36L1 10"/>',
  alert: '<circle cx="12" cy="12" r="10"/><line x1="12" y1="8" x2="12" y2="12"/><line x1="12" y1="16" x2="12.01" y2="16"/>',
  edit: '<path d="M12 20h9"/><path d="M16.5 3.5a2.12 2.12 0 0 1 3 3L7 19l-4 1 1-4z"/>',
  globe: '<circle cx="12" cy="12" r="10"/><line x1="2" y1="12" x2="22" y2="12"/><path d="M12 2a15.3 15.3 0 0 1 4 10 15.3 15.3 0 0 1-4 10 15.3 15.3 0 0 1-4-10 15.3 15.3 0 0 1 4-10z"/>',
  zap: '<polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2"/>',
  download: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/>',
  chevronRight: '<polyline points="9 18 15 12 9 6"/>',
  chevronDown: '<polyline points="6 9 12 15 18 9"/>',
  chevronLeft: '<polyline points="15 18 9 12 15 6"/>',
  external: '<path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/><polyline points="15 3 21 3 21 9"/><line x1="10" y1="14" x2="21" y2="3"/>',
  bookmark: '<path d="M19 21l-7-5-7 5V5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2z"/>',
  checkSquare: '<polyline points="9 11 12 14 22 4"/><path d="M21 12v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11"/>',
  square: '<rect x="3" y="3" width="18" height="18" rx="3"/>',
  volume: '<polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"/><path d="M15.54 8.46a5 5 0 0 1 0 7.07"/><path d="M19.07 4.93a10 10 0 0 1 0 14.14"/>',
  volumeOff: '<polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"/><line x1="22" y1="9" x2="16" y2="15"/><line x1="16" y1="9" x2="22" y2="15"/>',
  message: '<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>',
  list: '<line x1="8" y1="6" x2="21" y2="6"/><line x1="8" y1="12" x2="21" y2="12"/><line x1="8" y1="18" x2="21" y2="18"/><line x1="3" y1="6" x2="3.01" y2="6"/><line x1="3" y1="12" x2="3.01" y2="12"/><line x1="3" y1="18" x2="3.01" y2="18"/>',
  skipForward: '<polygon points="5 4 15 12 5 20 5 4" fill="currentColor" stroke="none"/><line x1="19" y1="5" x2="19" y2="19"/>',
  lock: '<rect x="3" y="11" width="18" height="11" rx="2"/><path d="M7 11V7a5 5 0 0 1 10 0v4"/>',
  wave: '<line x1="3" y1="12" x2="3" y2="12"/><line x1="7" y1="8" x2="7" y2="16"/><line x1="11" y1="4" x2="11" y2="20"/><line x1="15" y1="7" x2="15" y2="17"/><line x1="19" y1="10" x2="19" y2="14"/>',
  bookOpen: '<path d="M2 3h6a4 4 0 0 1 4 4v14a3 3 0 0 0-3-3H2z"/><path d="M22 3h-6a4 4 0 0 0-4 4v14a3 3 0 0 1 3-3h7z"/>',
  sliders: '<line x1="4" y1="21" x2="4" y2="14"/><line x1="4" y1="10" x2="4" y2="3"/><line x1="12" y1="21" x2="12" y2="12"/><line x1="12" y1="8" x2="12" y2="3"/><line x1="20" y1="21" x2="20" y2="16"/><line x1="20" y1="12" x2="20" y2="3"/><line x1="1" y1="14" x2="7" y2="14"/><line x1="9" y1="8" x2="15" y2="8"/><line x1="17" y1="16" x2="23" y2="16"/>',
};
export function icon(name, cls = "") {
  return `<svg class="icon ${cls}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONS[name] || ""}</svg>`;
}

export function esc(value) {
  return String(value ?? "")
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
}

export function fmtDuration(ms, short = false) {
  const total = Math.max(0, Math.round((Number(ms) || 0) / 1000));
  const m = Math.floor(total / 60), s = total % 60;
  if (short && m === 0) return `${s} 秒`;
  return `${m}:${String(s).padStart(2, "0")}`;
}
export function fmtMinutes(ms) {
  const m = Math.round((Number(ms) || 0) / 60000 * 10) / 10;
  return m >= 10 ? String(Math.round(m)) : String(m);
}
export function fmtTime(ms) {
  const total = Math.max(0, Math.floor((Number(ms) || 0) / 1000));
  const m = Math.floor(total / 60), s = total % 60;
  return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
}
export function fmtDate(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  const now = new Date();
  const sameDay = d.toDateString() === now.toDateString();
  const hm = `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
  return sameDay ? `今天 ${hm}` : `${d.getMonth() + 1}月${d.getDate()}日 ${hm}`;
}

const TAG_CLASS = { cet4: "cet4", cet6: "cet6", tem4: "tem4", tem8: "tem8", ky: "ky", toefl: "toefl", ielts: "ielts", gre: "gre", gk: "basic", zk: "basic" };
export function tagBadge(label, raw) {
  const cls = TAG_CLASS[raw] || "basic";
  return `<span class="badge ${cls}">${esc(label)}</span>`;
}
// PROP-01 v2: 六类知识中文标签单一映射源（服务端仅下发 code 元数据）。
export const KNOWLEDGE_LABELS = {
  word: "单词", phrase: "短语", collocation: "搭配",
  pattern: "句型", expression: "表达", phrasal_verb: "短语动词",
};
export function wordBadges(item, { editable = false } = {}) {
  if (item.item_type === "phrase") {
    const code = KNOWLEDGE_LABELS[item.knowledge_type] ? item.knowledge_type : "phrase";
    const label = KNOWLEDGE_LABELS[code];
    if (!editable) return `<span class="badge phrase">${esc(label)}</span>`;
    return `<button type="button" class="badge phrase wb-kind-badge" data-set-kind="${esc(item.id)}" title="点击修改类型" aria-haspopup="menu" aria-expanded="false">${esc(label)}</button>`;
  }
  const labels = item.tag_labels || [];
  const raws = item.cet_tags || [];
  if (!labels.length) return `<span class="badge extended">拓展</span>`;
  return labels.slice(0, 3).map((label, i) => tagBadge(label, raws[i] || "")).join("");
}
export function wordAudioUrl(term, accent = "us") {
  return `/api/v1/audio/word?text=${encodeURIComponent(String(term || ""))}&accent=${accent === "uk" ? "uk" : "us"}`;
}
// Availability + URL for one accent of a word-like payload (audio_us_avail / audio_uk_avail).
export function accentInfo(item, accent = "us") {
  const k = accent === "uk" ? "uk" : "us";
  const term = String(item?.term ?? item?.word ?? "").trim();
  const flag = item ? item[k === "uk" ? "audio_uk_avail" : "audio_us_avail"] : undefined;
  const rawUrl = item ? item[k === "uk" ? "audio_uk_url" : "audio_us_url"] : undefined;
  let avail = flag === false ? false : flag === true ? true : rawUrl !== null;
  if (!term) avail = false;
  if (!avail) return { term, accent: k, avail: false, url: "" };
  return { term, accent: k, avail: true, url: rawUrl || wordAudioUrl(term, k) };
}
// Two-accent speaker button: available accent plays audio, missing accent is disabled, grey and slashed.
export function speakerBtn(item, accent = "us", { cls = "", inner = "", title = "" } = {}) {
  const k = accent === "uk" ? "uk" : "us";
  const cn = k === "uk" ? "英式" : "美式";
  const st = accentInfo(item, k);
  if (!st.avail) {
    return `<button class="${cls} is-off" type="button" disabled aria-disabled="true" title="暂无${cn}发音" aria-label="暂无${cn}发音">${icon("volumeOff")}${inner}</button>`;
  }
  const us = accentInfo(item, "us").url, uk = accentInfo(item, "uk").url;
  return `<button class="${cls}" type="button" title="${esc(title || `${cn}发音`)}" aria-label="${esc(title || `播放${cn}发音`)}" data-play-term="${esc(st.term)}" data-accent="${k}" data-audio-us="${esc(us)}" data-audio-uk="${esc(uk)}">${icon("volume")}${inner}</button>`;
}
export function audioButtons(item, { small = true } = {}) {
  const cls = `audio-mini icon-btn ${small ? "sm " : ""}flat`;
  return `<div class="v-audio">
    ${speakerBtn(item, "us", { cls, inner: '<span class="accent">US</span>' })}
    ${speakerBtn(item, "uk", { cls, inner: '<span class="accent">UK</span>' })}
  </div>`;
}
export function pronButtons(item) {
  return `<div class="reveal-audio">
    ${speakerBtn(item, "us", { cls: "pron-btn", inner: " 美音" })}
    ${speakerBtn(item, "uk", { cls: "pron-btn", inner: " 英音" })}
  </div>`;
}

/* ---------------- example sentence highlighting ---------------- */
function _escapeRegExp(value) {
  return String(value).replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}
function _wordForms(word) {
  const base = String(word || "").trim();
  if (!base) return "";
  const forms = new Set([base, base + "s", base + "es", base + "ed", base + "d", base + "ing", base + "'s", base + "’s"]);
  if (/y$/i.test(base) && base.length > 1) {
    const stem = base.slice(0, -1);
    [stem + "ies", stem + "ied", stem + "ier", stem + "iest", stem + "ily"].forEach((f) => forms.add(f));
  }
  if (/e$/i.test(base) && base.length > 2) forms.add(base.slice(0, -1) + "ing");
  if (/[^aeiou][aeiou][bdgmnprt]$/i.test(base)) {
    const last = base.slice(-1);
    forms.add(base + last + "ed");
    forms.add(base + last + "ing");
  }
  return Array.from(forms).filter(Boolean).sort((a, b) => b.length - a.length).map(_escapeRegExp).join("|");
}
// Wrap every English word in a clickable button (opens the quick word card), and mark the target
// word / phrase (accepting inflections) with <mark class="term-hit">.
function _tapText(text, hit = false) {
  const raw = String(text || "");
  const re = /[A-Za-z]+(?:['’][A-Za-z]+)*/g;
  let out = "", last = 0, m;
  while ((m = re.exec(raw))) {
    out += esc(raw.slice(last, m.index));
    const w = m[0];
    out += `<button type="button" class="word-tap${hit ? " is-hit" : ""}" data-word-card="${esc(w)}" data-word-type="word">${hit ? `<mark class="term-hit">${esc(w)}</mark>` : esc(w)}</button>`;
    last = m.index + w.length;
  }
  out += esc(raw.slice(last));
  return out;
}
export function clickableEnglish(text) {
  return _tapText(text, false);
}
export function highlightTerm(text, term) {
  const raw = String(text || "");
  if (!raw) return "";
  const phrase = String(term || "").trim();
  if (!phrase) return _tapText(raw, false);
  const words = phrase.split(/\s+/).filter(Boolean);
  const groups = words.map(_wordForms);
  if (!groups.length || groups.some((g) => !g)) return _tapText(raw, false);
  const body = words.length === 1 ? groups[0] : groups.join("[\\s-]+");
  let re;
  try {
    re = new RegExp(`(?<![A-Za-z])(${body})(?![A-Za-z])`, "gi");
  } catch (e) {
    return _tapText(raw, false);
  }
  let out = "", last = 0, m;
  while ((m = re.exec(raw))) {
    if (!m[0]) { re.lastIndex += 1; continue; }
    out += _tapText(raw.slice(last, m.index), false) + _tapText(m[0], true);
    last = m.index + m[0].length;
  }
  out += _tapText(raw.slice(last), false);
  return out;
}

/* ---------------- 近似音 / 近似形 / 用法 rendering ---------------- */
const _quickAdded = new Set();
function _qKey(term) {
  return String(term || "").trim().toLowerCase().replace(/[\u2019]/g, "'");
}
export function markQuickAdded(term) {
  const k = _qKey(term);
  if (k) _quickAdded.add(k);
}
export function isQuickAdded(term) {
  const k = _qKey(term);
  return !!k && _quickAdded.has(k);
}
function _cfChip(h) {
  const common = h.common ? `<em class="cf-common" title="相对当前词更常用（按词频与考试词表估算）">更常用</em>` : "";
  const meaning = h.meaning_zh || "", ipa = h.ipa || "";
  const added = !!h.in_wordbook || isQuickAdded(h.term);
  return `<span class="cf-chip" title="${esc(h.note || "")}">
    <button type="button" class="cf-chip-main" data-word-card="${esc(h.term)}" data-word-type="word" title="${esc(h.note || "点击查看释义、例句并加入单词本")}"><strong>${esc(h.term)}</strong>${common}${h.ipa ? `<i>${esc(h.ipa)}</i>` : ""}<span>${esc(meaning)}</span></button>
    ${speakerBtn(h, "us", { cls: "cf-speak", inner: '<span class="acc">US</span>' })}
    ${speakerBtn(h, "uk", { cls: "cf-speak", inner: '<span class="acc">UK</span>' })}
    <button type="button" class="cf-add${added ? " done" : ""}" data-quick-add="${esc(h.term)}" data-quick-type="word" data-quick-meaning="${esc(meaning)}" data-quick-ipa="${esc(ipa)}" title="${added ? "已在单词本" : "加入单词本"}" aria-label="${added ? "已在单词本" : `把 ${esc(h.term)} 加入单词本`}" ${added ? "disabled" : ""}>${added ? icon("check") : icon("plus")}</button>
  </span>`;
}
function _cfChipRow(list, compact) {
  const chips = list.map(_cfChip).join("");
  const note = (list.find((x) => x.note) || {}).note || "";
  return `<div class="cf-body"><div class="cf-chips">${chips}</div>${compact || !note ? "" : `<div class="cf-note">${esc(note)}</div>`}</div>`;
}
export function confusableHtml(c, { compact = false } = {}) {
  if (!c) return "";
  const rows = [];
  const sounds = c.sounds || c.homophones || [];
  const forms = c.forms || [];
  const heteronyms = c.heteronyms || c.homographs || [];
  if (sounds.length) {
    rows.push(`<div class="cf-row"><span class="cf-tag cf-sound">近似音</span>${_cfChipRow(sounds, compact)}</div>`);
  }
  if (forms.length) {
    rows.push(`<div class="cf-row"><span class="cf-tag cf-form">近似形</span>${_cfChipRow(forms, compact)}</div>`);
  }
  if (heteronyms.length) {
    const g = heteronyms[0];
    const hterm = g.term || "";
    const hItem = { ...g, term: hterm };
    const pair = `<span class="cf-variant-speakers">${speakerBtn(hItem, "us", { cls: "cf-variant-play", inner: '<span class="acc">US</span>' })}${speakerBtn(hItem, "uk", { cls: "cf-variant-play", inner: '<span class="acc">UK</span>' })}</span>`;
    const variants = (g.variants || []).map((v) => `<div class="cf-variant">${pair}<span class="cf-ipa">${esc(v.ipa || "")}</span>${v.pos ? `<b class="cf-pos">${esc(v.pos)}</b>` : ""}<span>${esc(v.meaning_zh || "")}</span>${v.example ? `<em class="cf-example">${esc(v.example)}</em>` : ""}</div>`).join("");
    rows.push(`<div class="cf-row"><span class="cf-tag cf-hetero">一词多音</span><div class="cf-body"><div class="cf-variants">${variants}</div>${compact || !g.tip ? "" : `<div class="cf-note">${esc(g.tip)}</div>`}</div></div>`);
  }
  if ((c.senses || []).length) {
    const list = (compact ? c.senses.slice(0, 3) : c.senses.slice(0, 4)).map((s) => `<span class="cf-sense-item">${s.pos ? `<b>${esc(s.pos)}</b> ` : ""}${esc(s.meaning_zh)}</span>`).join("");
    rows.push(`<div class="cf-row"><span class="cf-tag cf-sense">一词多义</span><div class="cf-body"><div class="cf-senses">${list}</div>${compact ? "" : `<div class="cf-note">同一个单词在不同语境下可能是不同词性或不同意思，结合句子判断。</div>`}</div></div>`);
  }
  if (!rows.length) return "";
  return `<div class="cf-box${compact ? " compact" : ""}">${rows.join("")}</div>`;
}

export function usageHtml(item) {
  if (!item || !item.usage_pattern) return "";
  return `<div class="usage-line"><span class="usage-tag">用法</span><span class="usage-text">${esc(item.usage_pattern)}</span></div>`;
}

/* ---------------- toast ---------------- */
let toastWrap;
export function toast(message, kind = "ok", ms = 2600) {
  if (!toastWrap) {
    toastWrap = document.createElement("div");
    toastWrap.className = "toast-wrap";
    document.body.appendChild(toastWrap);
  }
  const el = document.createElement("div");
  el.className = `toast ${kind === "err" ? "err" : "ok"}`;
  el.innerHTML = `${icon(kind === "err" ? "alert" : "check")}<span>${esc(message)}</span>`;
  toastWrap.appendChild(el);
  setTimeout(() => { el.classList.add("leaving"); setTimeout(() => el.remove(), 280); }, ms);
}

/* ---------------- modal ---------------- */
let modalRoot = null;
let modalKeyHandler = null;
let modalOpener = null; // 打开弹窗前的焦点元素，关闭时还原（F-05）
let modalCancelHandler = null; // 关闭弹窗时的兜底回调（confirmDialog 取消 Promise 清理）
const MODAL_FOCUSABLE = 'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

// DEF-03：优先复用 index.html 中的静态 #modalRoot，保证全站只有一个弹窗根节点；
// pages-video.js / pages-tutor.js / confirmDialog 都按 ID 查找该节点。
function getModalRoot() {
  let root = document.getElementById("modalRoot");
  if (!root) {
    root = document.createElement("div");
    root.id = "modalRoot";
    document.body.appendChild(root);
  }
  return root;
}

function modalFocusables(panel) {
  if (!panel) return [];
  return Array.from(panel.querySelectorAll(MODAL_FOCUSABLE)).filter((el) => el.getClientRects().length > 0 && !el.hasAttribute("disabled"));
}
export function openModal(html, { onMount, width = "" } = {}) {
  closeModal();
  const opener = document.activeElement && document.activeElement !== document.body && typeof document.activeElement.focus === "function" ? document.activeElement : null;
  modalRoot = getModalRoot();
  modalRoot.innerHTML = `<div class="modal-backdrop"><div class="modal-panel" role="dialog" aria-modal="true" tabindex="-1" ${width ? `style="width:${width}"` : ""}>${html}</div></div>`;
  const backdrop = modalRoot.firstElementChild;
  const panel = backdrop.querySelector(".modal-panel");
  const close = () => closeModal();
  modalOpener = opener;
  requestAnimationFrame(() => backdrop.classList.add("open"));
  document.body.style.overflow = "hidden";
  // preventDefault：避免点遮罩时浏览器把焦点挪到 body，关闭后仍能还给触发元素（F-05）
  backdrop.addEventListener("mousedown", (e) => { if (e.target === backdrop) { e.preventDefault(); close(); } });
  // F-05：Esc 关闭 + Tab 焦点陷阱（只在弹窗内循环；背景不可达）
  modalKeyHandler = (e) => {
    if (e.key === "Escape") { e.preventDefault(); close(); return; }
    if (e.key !== "Tab") return;
    const list = modalFocusables(panel);
    if (!list.length) { e.preventDefault(); panel.focus({ preventScroll: true }); return; }
    const first = list[0];
    const last = list[list.length - 1];
    const active = document.activeElement;
    if (!panel.contains(active)) { e.preventDefault(); (e.shiftKey ? last : first).focus({ preventScroll: true }); return; }
    if (e.shiftKey && (active === first || active === panel)) { e.preventDefault(); last.focus({ preventScroll: true }); }
    else if (!e.shiftKey && active === last) { e.preventDefault(); first.focus({ preventScroll: true }); }
  };
  document.addEventListener("keydown", modalKeyHandler);
  panel.querySelectorAll("[data-close-modal]").forEach((b) => b.addEventListener("click", close));
  if (onMount) onMount(panel, close);
  // 打开后把焦点移入弹窗（onMount 已自行聚焦某个控件时尊重它）
  if (!panel.contains(document.activeElement)) panel.focus({ preventScroll: true });
  return close;
}
export function closeModal() {
  if (!modalRoot) return;
  const restore = modalOpener;
  const cancel = modalCancelHandler;
  modalOpener = null;
  modalCancelHandler = null;
  modalRoot.innerHTML = "";
  document.body.style.overflow = "";
  if (modalKeyHandler) { document.removeEventListener("keydown", modalKeyHandler); modalKeyHandler = null; }
  // F-05：关闭后把焦点还给触发元素（若它仍在文档中）
  if (restore && restore.isConnected && typeof restore.focus === "function") {
    try { restore.focus({ preventScroll: true }); } catch (e) { /* noop */ }
  }
  // Esc / 点遮罩 / 程序清理关闭时兜底 resolve，避免 confirmDialog 的 Promise 悬挂。
  if (cancel) { try { cancel(); } catch (e) { /* noop */ } }
}
export function confirmDialog({ title, message, confirmText = "确认", cancelText = "取消", danger = false }) {
  return new Promise((resolve) => {
    let settled = false;
    const finish = (val) => { if (settled) return; settled = true; resolve(val); closeModal(); };
    openModal(`
      <div class="modal-head">
        <div><h2>${esc(title)}</h2><p>${esc(message)}</p></div>
        <button class="icon-btn flat" type="button" id="cfClose">${icon("x")}</button>
      </div>
      <div class="modal-foot" style="justify-content:flex-end">
        <button class="btn outline" type="button" id="cfCancel">${esc(cancelText)}</button>
        <button class="btn ${danger ? "danger-solid" : ""}" type="button" id="cfOk">${esc(confirmText)}</button>
      </div>`, {
      width: "460px",
      onMount(panel) {
        panel.querySelector("#cfClose").addEventListener("click", () => finish(false));
        panel.querySelector("#cfCancel").addEventListener("click", () => finish(false));
        panel.querySelector("#cfOk").addEventListener("click", () => finish(true));
        panel.closest(".modal-backdrop").addEventListener("mousedown", (e) => { if (e.target === e.currentTarget) finish(false); });
        modalCancelHandler = () => finish(false);
      },
    });
  });
}

/* ---------------- pronunciation playback ---------------- */
let activeAudio = null;
let activeBtn = null;
let audioToken = 0;

function clearAudioUi() {
  if (activeBtn) activeBtn.classList.remove("playing");
  activeBtn = null;
  const el = document.querySelector(".audio-mini.playing, .pron-btn.playing");
  if (el) el.classList.remove("playing");
}
export function stopPronunciation() {
  audioToken += 1;
  // 只暂停「剪辑播放元素」；复用出来的预取元素（activeClipEl）不能暂停，
  // 否则点「听整句」时 playClipAudio 内部的 stopPronunciation 会把刚开播的池元素停掉。
  if (clipAudioEl) { try { clipAudioEl.pause(); } catch (e) { /* noop */ } }
  if (activeAudio) {
    try { activeAudio.pause(); activeAudio.removeAttribute("src"); activeAudio.load(); } catch (e) { /* noop */ }
    activeAudio = null;
  }
  if ("speechSynthesis" in window) { try { window.speechSynthesis.cancel(); } catch (e) { /* noop */ } }
  clearAudioUi();
}
function speakFallback(text, accent, done) {
  if (!("speechSynthesis" in window) || !text) { done(); return; }
  try {
    window.speechSynthesis.cancel();
    const utter = new SpeechSynthesisUtterance(text);
    utter.lang = accent === "uk" ? "en-GB" : "en-US";
    utter.rate = 0.92;
    const voices = window.speechSynthesis.getVoices ? window.speechSynthesis.getVoices() : [];
    const match = voices.find((v) => v.lang && v.lang.toLowerCase().startsWith(utter.lang.toLowerCase().slice(0, 2)) && v.lang.toLowerCase().includes(accent === "uk" ? "gb" : "us"));
    if (match) utter.voice = match;
    let finished = false;
    const finish = () => { if (finished) return; finished = true; done(); };
    utter.onend = finish;
    utter.onerror = finish;
    window.speechSynthesis.speak(utter);
    setTimeout(finish, Math.min(9000, 1600 + text.length * 90));
  } catch (e) { done(); }
}
// 预加载池：提前把接下来会用到的发音文件下载到浏览器缓存（并保留已解码的 Audio 元素），
// 真正点击播放时直接复用，省掉网络往返与首次解码的等待。最多保留 PRELOAD_MAX 个，超出时淘汰最早的一个。
const preloadedAudio = new Map();
const PRELOAD_MAX = 18;

export function preloadAudioUrl(url) {
  const key = String(url || "");
  if (!key || preloadedAudio.has(key)) return preloadedAudio.get(key) || null;
  try {
    const audio = new Audio();
    audio.preload = "auto";
    audio.src = key;
    try { audio.load(); } catch (e) { /* noop */ }
    preloadedAudio.set(key, audio);
    while (preloadedAudio.size > PRELOAD_MAX) {
      const oldest = preloadedAudio.keys().next().value;
      if (oldest === key) break;
      const victim = preloadedAudio.get(oldest);
      preloadedAudio.delete(oldest);
      try { victim.pause(); victim.removeAttribute("src"); victim.load(); } catch (e) { /* noop */ }
    }
    return audio;
  } catch (e) {
    return null;
  }
}

// 该 URL 是否已在内存预取池里（不论是否下载完）——在池里就不再发第二条请求。
export function hasPreloadedAudio(url) {
  const key = String(url || "");
  return !!key && preloadedAudio.has(key);
}

// 从预取池里取出已下载完成的元素（真正播放时复用，避免同一 URL 再下第二次）。
// 只返回 readyState >= HAVE_CURRENT_DATA 的元素；未下载完的留在池里继续加载。
// 从预取池里取出「已可播」的元素（HAVE_CURRENT_DATA 即可，不必等 HAVE_FUTURE_DATA——
// 鼠标点击有用户手势时 readyState=1（HAVE_METADATA）也能立刻播）。
export function takePreloadedAudio(url) {
  const key = String(url || "");
  if (!key) return null;
  const audio = preloadedAudio.get(key);
  if (!audio) return null;
  if (audio.readyState < 1) return null;
  preloadedAudio.delete(key);
  return audio;
}

// 清空预取池（离开该阶段/重新开始时）——释放所有元素。
export function clearPreloadedAudio() {
  for (const audio of preloadedAudio.values()) {
    try { audio.pause(); audio.removeAttribute("src"); audio.load(); } catch (e) { /* noop */ }
  }
  preloadedAudio.clear();
}

// 取消尚未下载完的预取（从内存池移除并 abort），但保留已下载完成的元素（readyState >= 2 已可播）。
// 用于切换听词口音 / 移出听词环节时，避免未开始的请求继续占用慢链路带宽。
export function cancelPreloadedAudio() {
  for (const [url, audio] of Array.from(preloadedAudio.entries())) {
    if (audio && audio.readyState >= 2) continue; // 已下载完成：留给命中播放
    try { audio.pause(); audio.removeAttribute("src"); audio.load(); } catch (e) { /* noop */ }
    preloadedAudio.delete(url);
  }
}

export function playPronunciation({ url, accent = "us", text = "", btn = null, onStart = null, onEnd = null, onError = null, usePreload = true } = {}) {
  stopPronunciation();
  const token = ++audioToken;
  activeBtn = btn;
  if (btn) btn.classList.add("playing");
  if (onStart) onStart();
  const done = () => {
    if (token !== audioToken) return;
    if (activeBtn) activeBtn.classList.remove("playing");
    activeBtn = null;
    activeAudio = null;
    if (onEnd) onEnd();
  };
  if (url) {
    try {
      // 命中原先预加载的元素就直接播放；否则重新建一个（仍可命中 HTTP 缓存）。
      let audio = null;
      if (usePreload) {
        const pooled = preloadedAudio.get(String(url));
        if (pooled) {
          preloadedAudio.delete(String(url));
          audio = pooled;
          try { audio.currentTime = 0; } catch (e) { /* noop */ }
        }
      }
      if (!audio) audio = new Audio(url);
      activeAudio = audio;
      let fellBack = false;
      const fallback = () => {
        if (fellBack || token !== audioToken) return;
        fellBack = true;
        activeAudio = null;
        if (onError) { try { onError(); } catch (e) { /* noop */ } }
        // A generated/cached pronunciation URL failing means this accent truly has no audio:
        // grey out & slash every matching speaker instead of pretending with browser speech.
        if (text && /\/api\/v1\/audio\/word|\/media\/audio\/words\//.test(String(url))) {
          markAccentOff(text, accent);
          done();
          return;
        }
        speakFallback(text, accent, done);
      };
      audio.onended = done;
      audio.onerror = fallback;
      audio.play().catch(fallback);
    } catch (e) {
      speakFallback(text, accent, done);
    }
  } else {
    speakFallback(text, accent, done);
  }
}
/* ---------------- clip audio (sentence .m4a / .mp4 slices) ----------------
 * A single long-lived <audio> element (appended to the DOM, preload="auto") is far more reliable
 * on mobile Safari / WeChat than a detached ``new Audio(url)`` reused from a preloading pool:
 * - private /media/** files need the session cookie or ?access_token=;
 * - the element lives inside the document so iOS keeps it unlocked after the first user gesture.
 * Falls back to the legacy playPronunciation path (which reports errors via onError) when needed.
 */
let clipAudioEl = null;
let clipAudioToken = 0;
let activeClipEl = null; // 当前出声的剪辑元素（可能是复用的预取元素，stop 时要一并停）

function ensureClipAudio() {
  if (clipAudioEl) return clipAudioEl;
  const el = document.createElement("audio");
  el.id = "linguaClipAudio";
  el.preload = "auto";
  el.setAttribute("playsinline", "");
  el.style.display = "none";
  try { document.body.appendChild(el); } catch (e) { /* noop */ }
  clipAudioEl = el;
  return el;
}

export function stopClipAudio() {
  clipAudioToken += 1;
  if (clipAudioEl) {
    try { clipAudioEl.pause(); clipAudioEl.removeAttribute("src"); clipAudioEl.load(); } catch (e) { /* noop */ }
  }
  if (activeClipEl && activeClipEl !== clipAudioEl) {
    try { activeClipEl.pause(); activeClipEl.currentTime = 0; } catch (e) { /* noop */ }
  }
  activeClipEl = null;
}

export function playClipAudio({ url, onStart = null, onEnd = null, onError = null, fallbackUrl = null, element = null } = {}) {
  const src = String(url || "").trim();
  if (!src) { if (onError) onError(); return; }
  stopPronunciation();
  const token = ++clipAudioToken;
  const el = ensureClipAudio();
  let fellBack = false;
  let active = el; // 当前真正在出声的元素（可能是复用的预取元素，也可能是隐藏的 #linguaClipAudio）
  activeClipEl = null;

  const finish = () => {
    if (token !== clipAudioToken) return;
    if (active !== el) { try { active.pause(); } catch (e) { /* noop */ } }
    if (onEnd) { try { onEnd(); } catch (e) { /* noop */ } }
  };
  const handleError = () => {
    if (token !== clipAudioToken) return;
    if (!fellBack && fallbackUrl) {
      fellBack = true;
      try {
        const fb = ensureClipAudio();
        active = fb;
        fb.onended = finish;
        fb.onerror = handleError;
        fb.src = fallbackUrl;
        fb.load();
        const p = fb.play();
        if (p && p.catch) p.catch(handleError);
        return;
      } catch (e) { /* fall through */ }
    }
    if (onError) { try { onError(); } catch (e) { /* noop */ } }
  };
  const begin = () => {
    active = el;
    el.onended = finish;
    el.onerror = handleError;
    try { el.pause(); el.currentTime = 0; } catch (e) { /* noop */ }
    el.src = src;
    try { el.load(); } catch (e) { /* noop */ }
    if (onStart) { try { onStart(); } catch (e) { /* noop */ } }
    const p = el.play();
    if (p && p.catch) {
      p.catch((err) => {
        // NotAllowedError = autoplay policy (user has not interacted yet); onError lets callers show a hint.
        if (token !== clipAudioToken) return;
        if (onError) { try { onError(err); } catch (e) { /* noop */ } }
      });
    }
  };

  // 预取命中：池里已下载完成的 <audio> 直接播（零等待），同样走 fallback / onEnd / stopClipAudio。
  // 注意：element.pause() 会把元素打回 paused 状态，必须马上 play()；某些浏览器 pause() 后立刻 play()
  // 会被拒绝（NotAllowedError / AbortError），所以这里统一用「play 成功才算开始」的写法并保留原路径兜底。
  if (element) {
    active = element;
    activeClipEl = element;
    element.onended = finish;
    element.onerror = () => {
      if (token !== clipAudioToken) return;
      try { element.pause(); } catch (e) { /* noop */ }
      begin(); // 预取元素坏了：退回标准网络播放路径（仍可命中浏览器 HTTP 缓存）
    };
    try { element.currentTime = 0; } catch (e) { /* noop */ }
    const p = element.play();
    if (p && p.then) {
      p.then(() => { if (token === clipAudioToken && onStart) { try { onStart(); } catch (e) { /* noop */ } } })
       .catch((err) => {
          if (token !== clipAudioToken) return;
          // 预取元素 play() 被拒：退回标准路径（#linguaClipAudio）再试；标准路径失败再由 onError 兜底。
          try { element.pause(); element.currentTime = 0; } catch (e) { /* noop */ }
          begin();
        });
    } else if (onStart) { try { onStart(); } catch (e) { /* noop */ } }
    return;
  }
  begin();
}

export function disableSpeaker(btn, accent = "us") {
  if (!btn || btn.classList.contains("is-off")) return;
  const k = accent === "uk" ? "uk" : "us";
  const cn = k === "uk" ? "英式" : "美式";
  btn.classList.add("is-off");
  btn.disabled = true;
  btn.setAttribute("aria-disabled", "true");
  btn.title = `暂无${cn}发音`;
  btn.setAttribute("aria-label", `暂无${cn}发音`);
  btn.removeAttribute("data-play-term");
  const svg = btn.querySelector("svg.icon");
  if (svg) {
    const holder = document.createElement("span");
    holder.innerHTML = icon("volumeOff");
    const next = holder.firstElementChild;
    next.classList.add("icon");
    svg.replaceWith(next);
  }
}
export function markAccentOff(term, accent = "us") {
  const k = accent === "uk" ? "uk" : "us";
  document.querySelectorAll("[data-play-term]").forEach((btn) => {
    if (btn.dataset.playTerm !== term) return;
    if ((btn.dataset.accent === "uk" ? "uk" : "us") !== k) return;
    disableSpeaker(btn, k);
  });
}
// Delegated clicks for any pronunciation button.
document.addEventListener("click", (e) => {
  const btn = e.target.closest("[data-play-term]");
  if (!btn) return;
  if (btn.disabled || btn.classList.contains("is-off")) { e.preventDefault(); return; }
  e.preventDefault();
  e.stopPropagation();
  const accent = btn.dataset.accent === "uk" ? "uk" : "us";
  const url = accent === "uk" ? btn.dataset.audioUk : btn.dataset.audioUs;
  playPronunciation({ url, accent, text: btn.dataset.playTerm, btn });
});

/* ---------------- audio recorder ---------------- */
export class RecorderError extends Error {}
export class AudioRecorder {
  constructor() {
    this.mediaRecorder = null;
    this.stream = null;
    this.chunks = [];
    this.blob = null;
    this.mime = "";
    this.startedAt = 0;
    this._timer = null;
    this.active = false;
  }
  static get supported() {
    return !!(navigator.mediaDevices && navigator.mediaDevices.getUserMedia && window.MediaRecorder);
  }
  async start({ onTick } = {}) {
    if (!AudioRecorder.supported) throw new RecorderError("当前浏览器不支持录音，请改用键盘输入");
    let timer = null;
    try {
      const streamPromise = navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } });
      this.stream = await Promise.race([
        streamPromise,
        new Promise((_, reject) => { timer = setTimeout(() => reject(new RecorderError("打开麦克风超时，请检查浏览器麦克风权限（或系统正在占用麦克风），也可以改用键盘输入")), 12000); }),
      ]);
    } catch (err) {
      const name = err && err.name;
      if (err instanceof RecorderError) throw err;
      if (name === "NotAllowedError" || name === "SecurityError") throw new RecorderError("麦克风权限被拒绝，请在浏览器地址栏允许麦克风访问后重试");
      if (name === "NotFoundError" || name === "DevicesNotFoundError") throw new RecorderError("没有检测到可用的麦克风");
      throw new RecorderError("无法打开麦克风：" + (err.message || "未知错误"));
    } finally {
      if (timer) clearTimeout(timer);
    }
    const candidates = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4", "audio/ogg;codecs=opus"];
    let mimeType = "";
    for (const c of candidates) {
      if (window.MediaRecorder.isTypeSupported && window.MediaRecorder.isTypeSupported(c)) { mimeType = c; break; }
    }
    try {
      this.mediaRecorder = mimeType ? new MediaRecorder(this.stream, { mimeType }) : new MediaRecorder(this.stream);
    } catch (err) {
      this._cleanup();
      throw new RecorderError("浏览器录音初始化失败，请改用键盘输入");
    }
    this.mime = this.mediaRecorder.mimeType || mimeType || "audio/webm";
    this.chunks = [];
    this.blob = null;
    this.mediaRecorder.ondataavailable = (ev) => { if (ev.data && ev.data.size > 0) this.chunks.push(ev.data); };
    this.mediaRecorder.start();
    this.startedAt = performance.now();
    this.active = true;
    if (onTick) {
      this._timer = setInterval(() => onTick(Math.round(performance.now() - this.startedAt)), 100);
    }
  }
  async stop() {
    if (!this.active || !this.mediaRecorder) return null;
    const rec = this.mediaRecorder;
    const durationMs = Math.round(performance.now() - this.startedAt);
    const blob = await new Promise((resolve) => {
      rec.onstop = () => resolve(new Blob(this.chunks, { type: this.mime || "audio/webm" }));
      try { rec.stop(); } catch (e) { resolve(new Blob(this.chunks, { type: this.mime || "audio/webm" })); }
      setTimeout(() => resolve(new Blob(this.chunks, { type: this.mime || "audio/webm" })), 1600);
    });
    this._cleanup();
    this.blob = blob;
    this.active = false;
    return { blob, durationMs, mime: this.mime || blob.type || "audio/webm" };
  }
  cancel() {
    if (this.mediaRecorder && this.active) { try { this.mediaRecorder.onstop = null; this.mediaRecorder.stop(); } catch (e) { /* noop */ } }
    this._cleanup();
    this.active = false;
  }
  _cleanup() {
    if (this._timer) { clearInterval(this._timer); this._timer = null; }
    if (this.stream) { this.stream.getTracks().forEach((t) => { try { t.stop(); } catch (e) { /* noop */ } }); this.stream = null; }
    this.mediaRecorder = null;
  }
}
export function extFromMime(mime, fallback = "webm") {
  const m = (mime || "").toLowerCase();
  if (m.includes("webm")) return "webm";
  if (m.includes("mp4") || m.includes("m4a")) return "mp4";
  if (m.includes("ogg")) return "ogg";
  if (m.includes("wav")) return "wav";
  return fallback;
}
export function formatBytes(bytes) {
  const n = Number(bytes) || 0;
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / 1024 / 1024).toFixed(1)} MB`;
}
