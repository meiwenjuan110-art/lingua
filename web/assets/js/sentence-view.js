// Shared sentence rendering helpers: clickable words, hard-word IPA, phrase highlights (EN + ZH),
// phrase speaker / add tools and per-sentence term chips. Used by the course page sentence list
// and by the journey "逐句精听" step so both look and behave the same.
import { esc, icon, speakerBtn } from "./ui.js";

function _tokenButtons(seg, baseOffset, hardMap, videoId, { clickable = true } = {}) {
  const raw = String(seg || "");
  const re = /[A-Za-z]+(?:['’][A-Za-z]+)*/g;
  let out = "", last = 0, m;
  while ((m = re.exec(raw))) {
    out += esc(raw.slice(last, m.index));
    const word = m[0];
    if (!clickable) {
      out += esc(word);
      last = m.index + word.length;
      continue;
    }
    const absS = baseOffset + m.index, absE = absS + word.length;
    const hw = hardMap && hardMap.get(`${absS}:${absE}`);
    if (hw && hw.ipa) {
      out += `<button type="button" class="word-tap hard-word" data-word-card="${esc(word)}" data-word-type="word" data-video-id="${esc(videoId)}" title="难听懂的重点词 · ${esc(hw.ipa)}"><span class="hw-text">${esc(word)}</span><small class="ipa-inline">${esc(hw.ipa)}</small></button>`;
    } else {
      out += `<button type="button" class="word-tap" data-word-card="${esc(word)}" data-word-type="word" data-video-id="${esc(videoId)}">${esc(word)}</button>`;
    }
    last = m.index + word.length;
  }
  out += esc(raw.slice(last));
  return out;
}

// 沉浸模式（wordMode=false）：不生成任何逐词按钮，只把短语与难词（含内联 IPA）标成不可点的文本高亮
function _immersiveAnnotated(text, phrases, hardMap) {
  const wrapWords = (seg, base) => {
    const re = /[A-Za-z]+(?:['’][A-Za-z]+)*/g;
    let o = "", last = 0, m;
    while ((m = re.exec(seg))) {
      o += esc(seg.slice(last, m.index));
      const absS = base + m.index, absE = absS + m[0].length;
      const hw = hardMap.get(`${absS}:${absE}`);
      o += hw && hw.ipa
        ? `<span class="hard-mark">${esc(m[0])}<small class="ipa-inline">${esc(hw.ipa)}</small></span>`
        : esc(m[0]);
      last = m.index + m[0].length;
    }
    o += esc(seg.slice(last));
    return o;
  };
  let out = "", pos = 0, pi = 0;
  while (pos < text.length) {
    while (pi < phrases.length && phrases[pi].end <= pos) pi += 1;
    while (pi < phrases.length && phrases[pi].start < pos) pi += 1;
    const p = pi < phrases.length ? phrases[pi] : null;
    if (p && p.start === pos) {
      out += `<span class="phrase-mark">${esc(text.slice(p.start, p.end))}${p.ipa ? `<small class="ipa-inline">${esc(p.ipa)}</small>` : ""}</span>`;
      pos = p.end;
      pi += 1;
    } else {
      const nextStart = p ? p.start : text.length;
      out += wrapWords(text.slice(pos, nextStart), pos);
      pos = nextStart;
    }
  }
  return out;
}

export function annotatedEnglishHtml(s, { videoId = "", withTools = false, wordMode = true } = {}) {
  const text = s.text_en || "";
  if (!text) return "";
  const ann = s.annotations || {};
  const phrases = (ann.phrases || [])
    .filter((p) => typeof p.start === "number" && typeof p.end === "number" && p.end > p.start && p.end <= text.length)
    .sort((a, b) => a.start - b.start);
  const hardMap = new Map();
  for (const h of ann.hard_words || []) {
    if (h && typeof h.start === "number" && typeof h.end === "number" && h.ipa) hardMap.set(`${h.start}:${h.end}`, h);
  }
  if (!wordMode) return _immersiveAnnotated(text, phrases, hardMap);
  let out = "", pos = 0, pi = 0;
  while (pos < text.length) {
    while (pi < phrases.length && phrases[pi].end <= pos) pi += 1;
    while (pi < phrases.length && phrases[pi].start < pos) pi += 1;
    const p = pi < phrases.length ? phrases[pi] : null;
    if (p && p.start === pos) {
      const term = p.term || text.slice(p.start, p.end);
      const rawPhrase = text.slice(p.start, p.end);
      out += `<span class="phrase-span" data-word-card="${esc(term)}" data-word-type="phrase" data-video-id="${esc(videoId)}" title="点击查看短语释义、发音并加入单词本">${esc(rawPhrase)}${p.ipa ? `<small class="ipa-inline">${esc(p.ipa)}</small>` : ""}</span>`;
      if (withTools) {
        const meaning = p.meaning_zh || p.zh || "";
        const pAudio = {
          term,
          audio_us_url: p.audio_us_url, audio_uk_url: p.audio_uk_url,
          audio_us_avail: p.audio_us_avail, audio_uk_avail: p.audio_uk_avail,
        };
        out += `<span class="phrase-tools">${speakerBtn(pAudio, "us", { cls: "phrase-tool", inner: '<span class="acc">US</span>', title: "重听这个短语（美音）" })}${speakerBtn(pAudio, "uk", { cls: "phrase-tool", inner: '<span class="acc">UK</span>', title: "重听这个短语（英音）" })}<button type="button" class="phrase-tool ${p.in_wordbook ? "done" : ""}" data-phrase-add="${esc(term)}" data-phrase-zh="${esc(meaning)}" data-phrase-ipa="${esc(p.ipa || "")}" data-sidx="${s.idx}" title="${p.in_wordbook ? "已在单词本" : "把这个短语加入单词本"}" ${p.in_wordbook ? "disabled" : ""}>${p.in_wordbook ? icon("check") : icon("plus")}</button></span>`;
      }
      pos = p.end;
      pi += 1;
    } else {
      const nextStart = p ? p.start : text.length;
      out += _tokenButtons(text.slice(pos, nextStart), pos, hardMap, videoId);
      pos = nextStart;
    }
  }
  return out || _tokenButtons(text, 0, hardMap, videoId);
}

export function zhLineHtml(s, { videoId = "", inline = false, wordMode = true } = {}) {
  const raw = s.text_zh || "（暂无中文翻译）";
  const gloss = raw.startsWith("离线关键词：") || raw.startsWith("（离线直译）") || s.zh_source === "lexicon";
  const body = gloss ? raw.replace(/^离线关键词：/, "").replace(/^（离线直译）/, "") : raw;
  const spans = gloss ? [] : ((s.annotations && s.annotations.phrases) || [])
    .filter((p) => typeof p.zh_start === "number" && typeof p.zh_end === "number" && p.zh_end > p.zh_start && p.zh_end <= body.length)
    .sort((a, b) => a.zh_start - b.zh_start);
  let html = "", pos = 0;
  for (const p of spans) {
    if (p.zh_start < pos) continue;
    html += esc(body.slice(pos, p.zh_start));
    html += wordMode
      ? `<span class="phrase-zh-hit" data-word-card="${esc(p.term || p.zh || "")}" data-word-type="phrase" data-video-id="${esc(videoId)}" title="译文中对应的短语：${esc(p.en || p.term || "")}">${esc(body.slice(p.zh_start, p.zh_end))}</span>`
      : `<span class="phrase-zh-mark">${esc(body.slice(p.zh_start, p.zh_end))}</span>`;
    pos = p.zh_end;
  }
  html += esc(body.slice(pos));
  const tag = gloss ? `<span class="gloss-tag">离线关键词 · 非完整翻译</span>` : "";
  if (inline) return `${tag}${html}`;
  return gloss ? `<div class="s-zh is-gloss">${tag}${html}</div>` : `<div class="s-zh">${html}</div>`;
}

export function termChipHtml(t, { videoId = "" } = {}) {
  return `<button type="button" class="s-term ${t.item_type === "phrase" ? "phrase" : esc(t.level)} ${t.in_wordbook ? "inbook" : ""}" data-word-card="${esc(t.term)}" data-word-type="${esc(t.item_type || "word")}" data-video-id="${esc(videoId)}" title="${t.in_wordbook ? "已在单词本 · 点击查看释义和例句" : "点击查看释义、例句并加入单词本"}"><span class="dot"></span>${esc(t.term)}${t.in_wordbook ? " ✓" : " +"}</button>`;
}
