// 自适应阅读器（Adaptive Reader）：保留英文原文，对重点词做行内中文释义 + 音标，
// 点击词弹出带「原文语境」的词汇卡片（发音 / 收藏复用现有单词本）；辅助程度与语言优先级持久化到 localStorage。
import { get, post } from "./api.js";
import { icon, esc, openModal, toast, speakerBtn, wordAudioUrl, highlightTerm, markQuickAdded } from "./ui.js";
import { openWordCard, dispatchAdded } from "./word-card.js";

/* ---------------- 本地持久化 ---------------- */
const PREFS_KEY = "lingua_reader_prefs_v1";
const PROGRESS_KEY = "lingua_reader_progress_v1";
const SAVED_KEY = "lingua_reader_saved_v1";

function readJson(key, fallback) {
  try {
    const raw = localStorage.getItem(key);
    if (!raw) return fallback;
    const val = JSON.parse(raw);
    return val === null || val === undefined ? fallback : val;
  } catch (e) { return fallback; }
}
function writeJson(key, val) {
  try { localStorage.setItem(key, JSON.stringify(val)); } catch (e) { /* noop */ }
}
function loadPrefs() {
  const p = readJson(PREFS_KEY, {});
  return {
    level: ["light", "balanced", "detailed"].includes(p && p.level) ? p.level : "balanced",
    lang: p && p.lang === "zh" ? "zh" : "en",
  };
}
function loadProgress() {
  const all = readJson(PROGRESS_KEY, {});
  return all && typeof all === "object" && !Array.isArray(all) ? all : {};
}
function saveProgress(id, patch) {
  const all = loadProgress();
  const cur = all[id] && typeof all[id] === "object" ? all[id] : {};
  all[id] = { pct: 0, read: false, ...cur, ...patch, ts: Date.now() };
  writeJson(PROGRESS_KEY, all);
  return all[id];
}
function localSavedList() {
  const arr = readJson(SAVED_KEY, []);
  return Array.isArray(arr) ? arr : [];
}
function isLocalSaved(term) {
  return localSavedList().includes(String(term || "").toLowerCase());
}
function markLocalSaved(term) {
  const key = String(term || "").toLowerCase();
  if (!key) return;
  const arr = localSavedList();
  if (!arr.includes(key)) { arr.push(key); writeJson(SAVED_KEY, arr); }
}
function unmarkLocalSaved(term) {
  const key = String(term || "").toLowerCase();
  if (!key) return;
  const arr = localSavedList().filter((t) => t !== key);
  writeJson(SAVED_KEY, arr);
}

/* ---------------- 选项定义 ---------------- */
const LEVELS = [
  { id: "light", label: "Light", zh: "轻量" },
  { id: "balanced", label: "Balanced", zh: "均衡" },
  { id: "detailed", label: "Detailed", zh: "详细" },
];
const LANGS = [
  { id: "en", label: "English First", zh: "英文优先" },
  { id: "zh", label: "Chinese First", zh: "中文优先" },
];

function modeHint(level, lang) {
  const lv = {
    light: "重点词只跟一行中文小字，不显示音标与段落译文",
    balanced: "重点词行内显示中文释义 + 音标",
    detailed: "重点词行内显示中文释义 + 音标，并给出段落中文参考译文",
  }[level] || "";
  const lg = lang === "zh"
    ? "中文释义加粗靠前，段落译文放在英文之上"
    : "英文原文为主，中文释义弱化，段落译文放在英文之下";
  return `${lv} · ${lg}`;
}

/* ---------------- 内置示例文章（无后端文章接口时的数据源） ----------------
 * 正文用 [[surface|lemma]] 标记重点词：surface 是文中出现的写法，lemma 对应 words 里的词条。 */
const ARTICLES = [
  {
    id: "demo",
    title: "The Quiet Power of Listening",
    subtitle: "为什么真正的倾听，比善于表达更稀缺",
    level: "B1 · 中级",
    minutes: 3,
    source: "LINGUA 原创示例",
    paragraphs: [
      {
        sentences: [
          { en: "Most people believe that good communication starts with speaking well, but the opposite is often true.", zh: "大多数人认为良好的沟通始于善于表达，但事实往往相反。" },
          { en: "In a world full of noise, the rarest gift you can give someone is your full attention.", zh: "在一个充满噪音的世界里，你能给别人的最珍贵的礼物，就是全神贯注。" },
        ],
      },
      {
        sentences: [
          { en: "We are constantly [[distracted|distracted]] by notifications, headlines and unfinished tasks.", zh: "我们不断被通知、标题和未完成的任务分散注意力。" },
          { en: "Even when we sit face to face with a friend, our minds are already planning what to say next.", zh: "即使与朋友面对面坐着，我们的大脑也已经在盘算接下来要说什么。" },
          { en: "As a result, we [[interrupt|interrupt]] before the other person has finished their sentence, or we offer quick advice that nobody asked for.", zh: "于是，我们常常在对方话还没说完时就打断，或者给出没人需要的快速建议。" },
        ],
      },
      {
        sentences: [
          { en: "Real listening begins with [[curiosity|curiosity]].", zh: "真正的倾听始于好奇心。" },
          { en: "Instead of waiting for your turn to talk, you become interested in how the other person sees the world.", zh: "与其等着轮到自己发言，不如去了解对方眼中的世界。" },
          { en: "This kind of [[genuine|genuine]] interest cannot be faked; people can feel the difference immediately.", zh: "这种真诚的兴趣无法伪装，人们立刻就能感受到其中的差别。" },
        ],
      },
      {
        sentences: [
          { en: "Listening well also means learning to be comfortable with silence.", zh: "善于倾听还意味着学会与沉默相处。" },
          { en: "A short [[pause|pause]] is often more powerful than a clever reply, because it gives the speaker room to think and to go deeper.", zh: "短暂的停顿往往比聪明的回应更有力量，因为它给了说话者思考和深入的空间。" },
          { en: "When we listen poorly, we [[misunderstand|misunderstand]] each other, and small disagreements slowly grow into long arguments.", zh: "当我们听得不好时，彼此就会产生误解，小分歧也会慢慢演变成长时间的争吵。" },
        ],
      },
      {
        sentences: [
          { en: "The good news is that listening is a skill, not a personality trait.", zh: "好消息是，倾听是一种技能，而不是天生的性格。" },
          { en: "Every conversation is a chance to practise: put your phone away, look at the person, and ask one more question than you normally would.", zh: "每一次交谈都是练习的机会：收起手机，看着对方，比平时多问一个问题。" },
          { en: "Being [[attentive|attentive]] is not passive; it is one of the most active things a human being can do.", zh: "专注并不是被动，它是人类所能做的最积极的事情之一。" },
          { en: "Over time, these small habits build [[connection|connection]] and trust that words alone can never create.", zh: "久而久之，这些微小的习惯会建立起仅靠言语永远无法创造的联结与信任。" },
        ],
      },
    ],
    words: {
      distracted: {
        term: "distracted", ipa: "/dɪˈstræktɪd/", pos: "adj.", zh: "分心的；注意力被分散的",
        en_def: "unable to concentrate because your mind is pulled away by something else",
        examples: [
          { en: "She felt too distracted to finish the report.", zh: "她心烦意乱，没法完成报告。" },
          { en: "Drivers who are distracted by their phones cause far more accidents.", zh: "被手机分散注意力的司机造成的事故要多得多。" },
        ],
      },
      interrupt: {
        term: "interrupt", ipa: "/ˌɪntəˈrʌpt/", pos: "v.", zh: "打断；中断",
        en_def: "to stop someone while they are speaking or doing something",
        examples: [
          { en: "Please don't interrupt me while I'm on the phone.", zh: "我打电话的时候请不要打断我。" },
          { en: "The storm interrupted the power supply for three hours.", zh: "暴风雨使供电中断了三个小时。" },
        ],
      },
      curiosity: {
        term: "curiosity", ipa: "/ˌkjʊəriˈɒsəti/", pos: "n.", zh: "好奇心",
        en_def: "a strong wish to know or learn about something",
        examples: [
          { en: "Children learn quickly because they are driven by curiosity.", zh: "孩子学得快，是因为他们被好奇心驱动。" },
          { en: "Out of curiosity, he opened the old box.", zh: "出于好奇，他打开了那只旧箱子。" },
        ],
      },
      genuine: {
        term: "genuine", ipa: "/ˈdʒenjuɪn/", pos: "adj.", zh: "真诚的；真正的",
        en_def: "real and sincere, not pretended",
        examples: [
          { en: "He showed a genuine interest in her painting.", zh: "他对她的画表现出真诚的兴趣。" },
          { en: "This bag is made of genuine leather.", zh: "这个包是用真皮做的。" },
        ],
      },
      pause: {
        term: "pause", ipa: "/pɔːz/", pos: "n. / v.", zh: "停顿；暂停",
        en_def: "a short moment of silence or rest before continuing",
        examples: [
          { en: "After a short pause, she answered the question.", zh: "短暂停顿之后，她回答了问题。" },
          { en: "He paused the video to take notes.", zh: "他暂停视频去记笔记。" },
        ],
      },
      misunderstand: {
        term: "misunderstand", ipa: "/ˌmɪsʌndəˈstænd/", pos: "v.", zh: "误解；误会",
        en_def: "to fail to understand someone or something correctly",
        examples: [
          { en: "I think you misunderstood what I meant.", zh: "我想你误解了我的意思。" },
          { en: "Tone is easy to misunderstand in a text message.", zh: "在短信里，语气很容易被误解。" },
        ],
      },
      attentive: {
        term: "attentive", ipa: "/əˈtentɪv/", pos: "adj.", zh: "专注的；留心的",
        en_def: "listening to or watching something very carefully",
        examples: [
          { en: "The audience was silent and attentive throughout the talk.", zh: "整场演讲中，观众安静而专注。" },
          { en: "An attentive waiter noticed that her glass was empty.", zh: "一位细心的服务员注意到她的杯子空了。" },
        ],
      },
      connection: {
        term: "connection", ipa: "/kəˈnekʃn/", pos: "n.", zh: "联系；联结",
        en_def: "a feeling of closeness or a link between people or things",
        examples: [
          { en: "Shared meals create a sense of connection.", zh: "一起吃饭会带来一种联结感。" },
          { en: "There is a clear connection between sleep and memory.", zh: "睡眠和记忆之间有明显的联系。" },
        ],
      },
    },
  },
  {
    id: "habits",
    title: "The Science of Small Habits",
    subtitle: "为什么微小的习惯，比强大的意志力更可靠",
    level: "B1 · 中级",
    minutes: 3,
    source: "LINGUA 原创示例",
    paragraphs: [
      {
        sentences: [
          { en: "Many people believe that change requires a huge amount of motivation.", zh: "许多人认为，改变需要巨大的动力。" },
          { en: "They wait for a Monday, a new year, or a sudden burst of energy before they begin.", zh: "他们等着某个周一、新的一年，或突然涌现的能量，才肯开始。" },
          { en: "Yet research on behaviour suggests that a small, [[consistent|consistent]] routine beats motivation almost every time.", zh: "然而行为研究表明，小小而稳定的日常惯例，几乎总能在与动力的较量中胜出。" },
        ],
      },
      {
        sentences: [
          { en: "Every habit follows a simple loop: a [[cue|cue]], a routine and a reward.", zh: "每个习惯都遵循一个简单的回路：提示、惯例和奖励。" },
          { en: "The cue is a signal that tells the brain to start, such as the smell of coffee or the sound of a notification.", zh: "提示是告诉大脑开始的信号，比如咖啡的香气或通知的提示音。" },
          { en: "If the [[reward|reward]] feels good, the brain remembers the loop and repeats it automatically next time.", zh: "如果奖励让人感觉良好，大脑就会记住这个回路，并在下次自动重复。" },
        ],
      },
      {
        sentences: [
          { en: "This is why your environment matters more than willpower.", zh: "这就是为什么环境比意志力更重要。" },
          { en: "If you want to read more, put a book on your pillow instead of keeping your phone by your bed.", zh: "如果你想多读书，就把书放在枕头上，而不是把手机放在床边。" },
          { en: "A visible [[reminder|reminder]] makes the right action easier to start, while a hidden temptation becomes easier to ignore.", zh: "看得见的提醒让正确的行动更容易开始，而藏起来的诱惑则更容易被忽略。" },
        ],
      },
      {
        sentences: [
          { en: "At first, the [[effort|effort]] may seem small and even pointless.", zh: "起初，这份努力看起来可能很微小，甚至毫无意义。" },
          { en: "One page a night does not feel like progress, and missing a single day can easily turn into a week.", zh: "每晚读一页并不像什么进步，而漏掉一天很容易就变成一周。" },
          { en: "The trick is to keep the habit small enough that you never need to skip it, and to recover quickly after a slip instead of quitting.", zh: "诀窍在于把习惯定得足够小，小到你永远不必跳过它；偶尔中断后迅速恢复，而不是就此放弃。" },
          { en: "Over months, the person who reads ten pages a night becomes someone others call well-read; the change is not in the goal, but in the [[identity|identity]].", zh: "几个月后，每晚读十页的人会变成别人眼中博览群书的人；改变的并不是目标，而是自我认同。" },
        ],
      },
    ],
    words: {
      consistent: {
        term: "consistent", ipa: "/kənˈsɪstənt/", pos: "adj.", zh: "一贯的；稳定的",
        en_def: "happening or behaving in the same way over time",
        examples: [
          { en: "Her test results have been consistent all year.", zh: "她全年的考试成绩一直很稳定。" },
          { en: "Consistent practice matters more than long study sessions.", zh: "稳定的练习比长时间的学习更重要。" },
        ],
      },
      cue: {
        term: "cue", ipa: "/kjuː/", pos: "n.", zh: "提示；暗示",
        en_def: "a signal that tells you when to start doing something",
        examples: [
          { en: "The bell is a cue for the actors to go on stage.", zh: "铃声是演员上台的提示。" },
          { en: "He took off his glasses as a cue that the meeting was over.", zh: "他摘下眼镜，暗示会议结束了。" },
        ],
      },
      reward: {
        term: "reward", ipa: "/rɪˈwɔːd/", pos: "n. / v.", zh: "奖励；回报",
        en_def: "something good that you receive because of what you have done",
        examples: [
          { en: "A cup of tea was her reward after a long day.", zh: "忙碌一天后，一杯茶就是她给自己的奖励。" },
          { en: "The company rewards employees who share new ideas.", zh: "公司会奖励那些提出新想法的员工。" },
        ],
      },
      reminder: {
        term: "reminder", ipa: "/rɪˈmaɪndə(r)/", pos: "n.", zh: "提醒物；提示",
        en_def: "something that makes you remember to do something",
        examples: [
          { en: "The note on the door was a reminder to take his keys.", zh: "门上的便条提醒他带钥匙。" },
          { en: "Set a reminder so you don't miss the deadline.", zh: "设个提醒，免得你错过截止时间。" },
        ],
      },
      effort: {
        term: "effort", ipa: "/ˈefət/", pos: "n.", zh: "努力；付出",
        en_def: "the physical or mental energy needed to do something",
        examples: [
          { en: "Learning a language takes time and effort.", zh: "学一门语言需要时间和努力。" },
          { en: "She made a real effort to speak slowly and clearly.", zh: "她真的很努力说得又慢又清楚。" },
        ],
      },
      identity: {
        term: "identity", ipa: "/aɪˈdentəti/", pos: "n.", zh: "身份；自我认同",
        en_def: "who you are and the qualities that make you different from others",
        examples: [
          { en: "His sense of identity is closely tied to his work.", zh: "他的自我认同与工作紧密相连。" },
          { en: "The small town has kept its own identity for centuries.", zh: "这座小镇几个世纪以来一直保持着自己独特的风格。" },
        ],
      },
    },
  },
];

/* ---------------- 正文渲染 ---------------- */
const MARK_RE = /\[\[([^\]|]+)\|([^\]]+)\]\]/g;

function annotHtml(surface, lemma, words) {
  const w = words[lemma] || {};
  const ipa = w.ipa || "";
  const zh = w.zh || "";
  return `<span class="rd-annot" data-rd-annot="${esc(lemma)}">` +
    `<button type="button" class="rd-word" data-rd-word="${esc(lemma)}" data-rd-surface="${esc(surface)}" title="点击查看词义与原文语境">${esc(surface)}</button>` +
    `<span class="rd-gloss" aria-hidden="true">${zh ? `<span class="rd-zh">${esc(zh)}</span>` : ""}${ipa ? `<span class="rd-ipa">${esc(ipa)}</span>` : ""}</span>` +
    `</span>`;
}

// F-04：正文只把「重点词」渲染成 <button class="rd-word">（每篇约 5–8 个），
// 其余英文词是纯文本——不再生成 200+ 个 <32px 的逐词按钮（与 #9 沉浸模式同一规则：正文不是按钮墙）。
function sentenceHtml(text, words) {
  const raw = String(text || "");
  let out = "";
  let last = 0;
  let m;
  MARK_RE.lastIndex = 0;
  while ((m = MARK_RE.exec(raw))) {
    out += esc(raw.slice(last, m.index));
    out += annotHtml(m[1], m[2], words);
    last = m.index + m[0].length;
  }
  out += esc(raw.slice(last));
  return out;
}

function articleBodyHtml(article) {
  return (article.paragraphs || []).map((p, i) => {
    const sents = p.sentences || [];
    const en = sents.map((s) => {
      const plain = String(s.en || "").replace(/\[\[([^\]|]+)\|[^\]]+\]\]/g, "$1");
      return `<span class="rd-s" data-rd-en="${esc(plain)}" data-rd-zh="${esc(s.zh || "")}">${sentenceHtml(s.en, article.words || {})}</span>`;
    }).join(" ");
    const zh = sents.map((s) => s.zh || "").filter(Boolean).join("");
    return `<div class="rd-para">
      <div class="rd-en-block" lang="en" data-rd-p="${i + 1}">${en}</div>
      ${zh ? `<div class="rd-zh-block" lang="zh-CN">${esc(zh)}</div>` : ""}
    </div>`;
  }).join("");
}

/* ---------------- 阅读列表 #/read ---------------- */
function renderList(view, ctx) {
  document.title = "自适应阅读 · LINGUA 精听工坊";
  const progress = loadProgress();
  const cards = ARTICLES.map((a) => {
    const pr = progress[a.id] || {};
    const pct = Math.max(0, Math.min(100, Math.round(Number(pr.pct) || 0)));
    const read = !!pr.read;
    const wordCount = Object.keys(a.words || {}).length;
    const cta = read ? "再读一遍" : (pct >= 8 ? `继续阅读 ${pct}%` : "开始阅读");
    const badge = read ? `<span class="badge ok">${icon("check")} 已读</span>` : (pct >= 8 ? `<span class="badge">读到 ${pct}%</span>` : "");
    return `<a class="rd-card" href="#/read/${encodeURIComponent(a.id)}">
      <div class="rd-card-main">
        <div class="rd-card-meta">
          <span class="badge ok">${esc(a.level || "示例")}</span>
          <span class="badge">${icon("clock")} ${esc(a.minutes || 3)} 分钟</span>
          <span class="badge">${wordCount} 个重点词</span>
          ${badge}
        </div>
        <h3>${esc(a.title)}</h3>
        <p>${esc(a.subtitle || "")}</p>
        <div class="rd-card-progress" aria-hidden="true"><span style="width:${read ? 100 : pct}%"></span></div>
      </div>
      <span class="rd-card-go">${esc(cta)} ${icon("arrowRight")}</span>
    </a>`;
  }).join("");

  view.innerHTML = `<div class="page-enter rd-page rd-list-page" id="rdList">
    <header class="rd-hero">
      <span class="badge ok">${icon("bookOpen")} Adaptive Reader</span>
      <h1>自适应阅读</h1>
      <p>保留英文原文，只对重点词做<strong>行内中文释义 + 音标</strong>；点重点词看词汇卡片与原文语境。辅助程度（Light / Balanced / Detailed）与语言优先级（English First / Chinese First）随时切换，设置与阅读进度保存在本机。</p>
    </header>
    <div class="rd-list">${cards}</div>
    <p class="rd-list-note">${icon("info")} 当前为内置示例文章（后端暂无文章接口）；阅读进度与「已读」状态按文章保存在本机浏览器。</p>
  </div>`;
}

/* ---------------- 阅读后词汇汇总（Vocabulary Collection） ----------------
 * 把文章重点词按出现顺序整理成带勾选框的候选词清单，支持全选 / 取消全选 / 单个勾选，
 * 一键批量加入单词本（复用 POST /wordbook，逐词提交并统计 成功 / 已存在 / 失败 / 暂存本机）。 */
const VOCAB_NONE = "none";
const VOCAB_LOCAL = "local";
const VOCAB_SERVER = "server";
const MARK_RE_ALL = /\[\[([^\]|]+)\|([^\]]+)\]\]/g;

let activeCollection = null;

function articleVocab(article) {
  const words = (article && article.words) || {};
  const norm = {};
  Object.keys(words).forEach((k) => { norm[String(k).toLowerCase()] = words[k] || {}; });
  const order = [];
  const ctxByKey = {};
  const addKey = (rawKey, ctxItem) => {
    const key = String(rawKey || "").trim().toLowerCase();
    if (!key || !norm[key]) return;
    if (!order.includes(key)) order.push(key);
    if (ctxItem && !ctxByKey[key]) ctxByKey[key] = ctxItem;
  };
  (article.paragraphs || []).forEach((p) => {
    (p.sentences || []).forEach((s) => {
      const raw = String(s.en || "");
      if (!raw) return;
      const plain = raw.replace(/\[\[([^\]|]+)\|[^\]]+\]\]/g, "$1");
      const ctxItem = { text_en: plain, text_zh: String(s.zh || "") };
      let m;
      MARK_RE_ALL.lastIndex = 0;
      while ((m = MARK_RE_ALL.exec(raw))) addKey(m[2], ctxItem);
    });
  });
  Object.keys(norm).forEach((key) => addKey(key, null));
  return order.map((key) => {
    const w = norm[key];
    return {
      key,
      term: String(w.term || key),
      ipa: String(w.ipa || ""),
      pos: String(w.pos || ""),
      zh: String(w.zh || ((Array.isArray(w.senses) && w.senses[0] && w.senses[0].meaning_zh) || "")),
      en_def: String(w.en_def || ""),
      context: ctxByKey[key] || null,
    };
  });
}

/* ---------------- 阅读页 #/read/:id ---------------- */
function renderArticle(view, ctx, article) {
  document.title = `${article.title} · LINGUA 精听工坊`;
  const prefs = loadPrefs();
  const progress = loadProgress();
  const pr = progress[article.id] || {};
  const state = {
    prefs: { ...prefs },
    read: !!pr.read,
    savedPct: Math.max(0, Math.min(100, Math.round(Number(pr.pct) || 0))),
    autoMarked: !!pr.read,
    lastSaved: Math.max(0, Math.min(100, Math.round(Number(pr.pct) || 0))),
    words: article.words || {},
    raf: 0,
    lastY: 0,      // 上一帧滚动位置（判断设置栏是否随滚动隐藏）
    barTop: 0,     // 设置栏在文档中的自然位置（未吸顶时）
    landing: false, // 程序化滚动落点期间保持设置栏可见，保证落点计算准确
  };
  const wordCount = Object.keys(state.words).length;

  view.innerHTML = `<div class="page-enter rd-page rd-reader" id="rdRoot" data-rd-level="${esc(state.prefs.level)}" data-rd-lang="${esc(state.prefs.lang)}">
    <div class="rd-top">
      <a class="link rd-back" href="#/read">${icon("arrowLeft")} 全部文章</a>
      <button type="button" class="btn sm soft rd-readbtn" id="rdReadToggle"></button>
    </div>
    <header class="rd-head">
      <div class="rd-kicker">
        <span class="badge ok">Adaptive Reader</span>
        <span class="badge">${esc(article.level || "示例")}</span>
        <span class="badge">${esc(article.minutes || 3)} 分钟</span>
        <span class="badge">${wordCount} 个重点词</span>
      </div>
      <h1>${esc(article.title)}</h1>
      <p class="rd-sub">${esc(article.subtitle || "")}</p>
    </header>
    <div class="rd-bar" role="region" aria-label="阅读设置">
      <button type="button" class="rd-bar-toggle" id="rdBarToggle" aria-expanded="false" aria-controls="rdBarPanel">
        <span class="rd-bar-toggle-ico" aria-hidden="true">${icon("sliders")}</span>
        <span class="rd-bar-toggle-text"><b id="rdBarSummary">均衡 · 英文优先</b><small>阅读设置 · 点此调整辅助程度与语言优先级</small></span>
        <span class="rd-bar-toggle-act" aria-hidden="true">${icon("chevronDown")}</span>
      </button>
      <div class="rd-bar-panel" id="rdBarPanel">
        <div class="rd-bar-row">
          <span class="rd-bar-label">辅助程度</span>
          <div class="rd-seg" role="group" aria-label="辅助程度">
            ${LEVELS.map((l) => `<button type="button" class="rd-seg-btn" data-rd-level-set="${l.id}" aria-pressed="${state.prefs.level === l.id}">${l.label}<small>${l.zh}</small></button>`).join("")}
          </div>
        </div>
        <div class="rd-bar-row">
          <span class="rd-bar-label">语言优先级</span>
          <div class="rd-seg" role="group" aria-label="语言优先级">
            ${LANGS.map((l) => `<button type="button" class="rd-seg-btn" data-rd-lang-set="${l.id}" aria-pressed="${state.prefs.lang === l.id}">${l.label}<small>${l.zh}</small></button>`).join("")}
          </div>
        </div>
      </div>
      <div class="rd-progress" aria-hidden="true"><span id="rdProgressBar" style="width:0%"></span></div>
    </div>
    <div class="rd-modehint" id="rdModeHint" aria-live="polite"></div>
    <div class="rd-resume" id="rdResume" hidden></div>
    <article class="rd-paper" id="rdArticle" lang="en">${articleBodyHtml(article)}</article>
    <section class="rd-vocab" id="rdVocab" hidden aria-labelledby="rdVocabTitle">
      <div class="rd-vocab-head">
        <div class="rd-vocab-head-main">
          <h2 class="rd-vocab-title" id="rdVocabTitle">${icon("bookOpen")} 本文词汇 <span class="rd-vocab-en">Vocabulary Collection</span></h2>
          <p class="rd-vocab-sub">勾选想记住的词，批量加入单词本；已在单词本里的词会自动标注，不会重复添加。</p>
        </div>
        <span class="badge ok rd-vocab-savedbadge" id="rdVocabSavedBadge"></span>
      </div>
      <div class="rd-vocab-tools">
        <label class="rd-vocab-all"><input type="checkbox" id="rdVocabAll" aria-label="全选本文重点词"> <span>全选</span></label>
        <button type="button" class="rd-vocab-clear" id="rdVocabClear" hidden>取消全选</button>
        <span class="rd-vocab-sel" id="rdVocabSel" aria-live="polite">已选择 0 / 0</span>
        <span class="rd-vocab-checking" id="rdVocabChecking" hidden><span class="spinner" style="width:12px;height:12px"></span> 正在核对单词本…</span>
      </div>
      <div class="rd-vocab-offline" id="rdVocabOffline" hidden>${icon("info")}<span>单词本服务暂时不可用，当前显示的是本机收藏状态；服务恢复后重新勾选加入即可同步。</span></div>
      <ul class="rd-vocab-list" id="rdVocabList"></ul>
      <div class="rd-vocab-empty" id="rdVocabEmpty" hidden>${icon("checkSquare")}<span>本文重点词已全部在单词本中，去单词本里复习吧。</span></div>
      <div class="rd-vocab-result" id="rdVocabResult" role="status" aria-live="polite" hidden></div>
      <div class="rd-vocab-foot">
        <button type="button" class="btn sm" id="rdVocabAdd" disabled>${icon("bookmark")} 批量加入单词本</button>
        <a class="btn outline sm" id="rdVocabGo" href="#/wordbook" hidden>${icon("book")} 去单词本查看</a>
      </div>
    </section>
    <footer class="rd-foot">
      <div class="rd-foot-note">${icon("info")} 提示：带虚线下划线的词为重点词，点击可看词性、音标、原文语境与例句，并可直接收藏到单词本；其余英文词为普通正文。读完全文后，文末会汇总本文重点词汇，支持批量加入单词本。</div>
      <div class="rd-foot-actions">
        <button type="button" class="btn sm rd-finishbtn" id="rdFinishBtn"></button>
        <a class="btn outline sm" href="#/read">${icon("arrowLeft")} 返回文章列表</a>
        <a class="btn outline sm" href="#/wordbook">${icon("book")} 去单词本复习</a>
      </div>
    </footer>
  </div>`;

  const root = view.querySelector("#rdRoot");
  const hintEl = root.querySelector("#rdModeHint");
  const readBtn = root.querySelector("#rdReadToggle");
  const finishBtn = root.querySelector("#rdFinishBtn");
  const resumeEl = root.querySelector("#rdResume");
  const barEl = root.querySelector("#rdProgressBar");
  const articleEl = root.querySelector("#rdArticle");
  const vocabEl = root.querySelector("#rdVocab");
  const barWrap = root.querySelector(".rd-bar");
  const barToggle = root.querySelector("#rdBarToggle");
  const barSummary = root.querySelector("#rdBarSummary");
  const compactMq = window.matchMedia("(max-width: 640px)");

  const paintReadBtn = () => {
    readBtn.classList.toggle("is-read", state.read);
    readBtn.classList.toggle("soft", !state.read);
    readBtn.classList.toggle("outline", state.read);
    readBtn.innerHTML = state.read ? `${icon("checkSquare")} 已读（点击取消）` : `${icon("square")} 标记为已读`;
    readBtn.setAttribute("aria-pressed", state.read ? "true" : "false");
    if (finishBtn) {
      finishBtn.innerHTML = state.read ? `${icon("bookOpen")} 查看本文词汇` : `${icon("checkSquare")} 完成阅读`;
      finishBtn.title = state.read ? "跳到文末的「本文词汇」汇总" : "标记为已读，并汇总本文重点词汇";
    }
  };

  const applyPrefs = () => {
    root.dataset.rdLevel = state.prefs.level;
    root.dataset.rdLang = state.prefs.lang;
    root.querySelectorAll("[data-rd-level-set]").forEach((b) => b.setAttribute("aria-pressed", b.dataset.rdLevelSet === state.prefs.level ? "true" : "false"));
    root.querySelectorAll("[data-rd-lang-set]").forEach((b) => b.setAttribute("aria-pressed", b.dataset.rdLangSet === state.prefs.lang ? "true" : "false"));
    hintEl.textContent = modeHint(state.prefs.level, state.prefs.lang);
    // F-02：移动端折叠态的单行摘要（当前档位 · 语言优先级）
    if (barSummary) {
      const lv = LEVELS.find((l) => l.id === state.prefs.level) || LEVELS[1];
      const lg = LANGS.find((l) => l.id === state.prefs.lang) || LANGS[0];
      barSummary.textContent = `${lv.zh} · ${lg.zh}`;
    }
    writeJson(PREFS_KEY, state.prefs);
  };

  const maxScroll = () => Math.max(0, document.documentElement.scrollHeight - window.innerHeight);
  const scrollPct = () => {
    const max = maxScroll();
    if (max <= 8) return 100;
    return Math.max(0, Math.min(100, Math.round((window.scrollY / max) * 100)));
  };
  const paintBar = (pct) => { if (barEl) barEl.style.width = `${pct}%`; };

  const persist = (patch) => {
    saveProgress(article.id, patch);
  };

  /* ---------------- 本文词汇 Vocabulary Collection：状态 / 渲染 / 批量加入 ---------------- */
  const vocab = articleVocab(article);
  const vocabByKey = {};
  vocab.forEach((v) => { vocabByKey[v.key] = v; });
  const collection = {
    open: false,
    busy: false,
    checking: false,
    offline: false,
    selected: new Set(), // 已勾选的词（key）
    status: {},          // key -> none | local（本机已存，待同步） | server（已在单词本）
    result: null,        // { kind: ok|warn|err, text }
  };
  vocab.forEach((v) => { collection.status[v.key] = isLocalSaved(v.term) ? VOCAB_LOCAL : VOCAB_NONE; });
  let disposed = false;

  const selectableVocab = () => vocab.filter((v) => collection.status[v.key] !== VOCAB_SERVER);

  const vocabItemHtml = (v) => {
    const st = collection.status[v.key] || VOCAB_NONE;
    const saved = st === VOCAB_SERVER;
    const checked = !saved && collection.selected.has(v.key);
    const badge = saved
      ? `<span class="rd-vocab-state is-server">${icon("check")} 已在单词本</span>`
      : st === VOCAB_LOCAL
        ? `<span class="rd-vocab-state is-local">${icon("clock")} 本机已存 · 待同步</span>`
        : "";
    const audio = { term: v.term, audio_us_url: wordAudioUrl(v.term, "us"), audio_uk_url: wordAudioUrl(v.term, "uk") };
    return `<li class="rd-vocab-item${saved ? " is-saved" : ""}${checked ? " is-selected" : ""}" data-rd-vocab-item="${esc(v.key)}">
      <label class="rd-vocab-label">
        <input type="checkbox" class="rd-vocab-cb" data-rd-vocab-check="${esc(v.key)}"${checked ? " checked" : ""}${saved ? " disabled" : ""} aria-label="选择 ${esc(v.term)}">
        <span class="rd-vocab-main">
          <span class="rd-vocab-termline">
            <strong class="rd-vocab-term" lang="en">${esc(v.term)}</strong>
            ${v.ipa ? `<span class="rd-vocab-ipa">${esc(v.ipa)}</span>` : ""}
            ${v.pos ? `<span class="rd-vocab-pos">${esc(v.pos)}</span>` : ""}
          </span>
          <span class="rd-vocab-zh">${esc(v.zh || "暂无释义")}</span>
        </span>
      </label>
      <span class="rd-vocab-side">
        ${badge}
        ${speakerBtn(audio, "us", { cls: "icon-btn sm flat rd-vocab-speak" })}
      </span>
    </li>`;
  };

  // 只刷新计数 / 全选框 / 按钮等控件，不动列表 DOM（保持勾选框焦点与交互稳定）
  const updateVocabControls = () => {
    if (!vocabEl || disposed) return;
    const can = selectableVocab();
    const allowed = new Set(can.map((v) => v.key));
    Array.from(collection.selected).forEach((k) => { if (!allowed.has(k)) collection.selected.delete(k); });
    const n = collection.selected.size;
    const m = can.length;
    const selEl = vocabEl.querySelector("#rdVocabSel");
    if (selEl) selEl.textContent = `已选择 ${n} / ${m}`;
    const allCb = vocabEl.querySelector("#rdVocabAll");
    if (allCb) {
      allCb.disabled = m === 0 || collection.busy;
      allCb.checked = m > 0 && n === m;
      allCb.indeterminate = n > 0 && n < m;
    }
    const clearBtn = vocabEl.querySelector("#rdVocabClear");
    if (clearBtn) clearBtn.hidden = n === 0 || collection.busy;
    const addBtn = vocabEl.querySelector("#rdVocabAdd");
    if (addBtn && !collection.busy) {
      addBtn.disabled = n === 0;
      addBtn.innerHTML = `${icon("bookmark")} 批量加入单词本${n ? `（${n}）` : ""}`;
    }
    const goEl = vocabEl.querySelector("#rdVocabGo");
    if (goEl) goEl.hidden = can.length === vocab.length; // 还没有已收藏的词时先不显示「去单词本查看」
    const emptyEl = vocabEl.querySelector("#rdVocabEmpty");
    if (emptyEl) emptyEl.hidden = m > 0;
  };

  const paintVocab = () => {
    if (!vocabEl || disposed) return;
    const can = selectableVocab();
    const savedCount = vocab.length - can.length;
    const badgeEl = vocabEl.querySelector("#rdVocabSavedBadge");
    if (badgeEl) badgeEl.textContent = savedCount ? `已在单词本 ${savedCount} / ${vocab.length}` : `共 ${vocab.length} 个重点词`;
    const listEl = vocabEl.querySelector("#rdVocabList");
    if (listEl) listEl.innerHTML = vocab.map(vocabItemHtml).join("");
    const checkingEl = vocabEl.querySelector("#rdVocabChecking");
    if (checkingEl) checkingEl.hidden = !collection.checking;
    const offlineEl = vocabEl.querySelector("#rdVocabOffline");
    if (offlineEl) offlineEl.hidden = !collection.offline;
    const resEl = vocabEl.querySelector("#rdVocabResult");
    if (resEl) {
      const r = collection.result;
      if (r && r.text) {
        resEl.hidden = false;
        resEl.className = `rd-vocab-result ${r.kind || "ok"}`;
        resEl.innerHTML = `${icon(r.kind === "ok" ? "check" : "info")}<span>${esc(r.text)}</span>`;
      } else {
        resEl.hidden = true;
        resEl.innerHTML = "";
      }
    }
    updateVocabControls();
  };

  // 核对单词本里是否已有这些词（逐词调用 /words/quick 的 in_wordbook，最多 7~8 个词）
  const syncVocabStatus = async () => {
    if (collection.checking) return;
    const pending = vocab.filter((v) => collection.status[v.key] !== VOCAB_SERVER);
    if (!pending.length) { collection.offline = false; updateVocabControls(); return; }
    collection.checking = true;
    paintVocab();
    let offline = false;
    await Promise.all(pending.map(async (v) => {
      try {
        const qs = new URLSearchParams({ term: v.term, type: "word" });
        const live = await get(`/words/quick?${qs.toString()}`, { timeout: 15000 });
        if (live && live.in_wordbook) {
          collection.status[v.key] = VOCAB_SERVER;
          collection.selected.delete(v.key);
          if (isLocalSaved(v.term)) unmarkLocalSaved(v.term);
        }
      } catch (err) { offline = true; }
    }));
    collection.checking = false;
    collection.offline = offline;
    if (!disposed && collection.open) paintVocab();
  };

  // 词汇卡片里单个收藏成功后，同步汇总面板里的状态
  const markVocabSaved = (term, mode) => {
    const key = String(term || "").trim().toLowerCase();
    const item = vocabByKey[key] || vocab.find((v) => v.term.toLowerCase() === key);
    if (!item) return;
    if (mode === "local") {
      if (collection.status[item.key] !== VOCAB_SERVER) collection.status[item.key] = VOCAB_LOCAL;
    } else {
      collection.status[item.key] = VOCAB_SERVER;
      collection.selected.delete(item.key);
    }
    if (collection.open) paintVocab();
  };
  activeCollection = { articleId: article.id, markSaved: markVocabSaved };

  // F-01：滚到「本文词汇」时按设置栏的「实际底边」补偿（不再用固定 84px——桌面会盖 67px、移动会盖 145px）。
  // 落点前先把设置栏恢复成紧凑可见态并临时关掉过渡，量到的就是停稳后的真实底边。
  let landingTimer = 0;
  const scrollToVocab = () => {
    if (disposed || !vocabEl || vocabEl.hidden) return;
    if (barWrap) {
      barWrap.classList.add("is-measure");
      barWrap.classList.remove("is-tucked", "is-open");
      if (barToggle) barToggle.setAttribute("aria-expanded", "false");
    }
    const barBottom = barWrap ? Math.max(0, Math.round(barWrap.getBoundingClientRect().bottom)) : 0;
    const top = window.scrollY + vocabEl.getBoundingClientRect().top - barBottom - 12;
    if (barWrap) barWrap.classList.remove("is-measure");
    state.landing = true;
    clearTimeout(landingTimer);
    landingTimer = setTimeout(() => { state.landing = false; }, 900);
    window.scrollTo({ top: Math.max(0, top), behavior: "smooth" });
  };

  const revealVocab = (opts = {}) => {
    if (!vocabEl || disposed) return;
    const first = !collection.open;
    collection.open = true;
    if (vocabEl.hidden) vocabEl.hidden = false;
    if (first) {
      paintVocab();
      syncVocabStatus();
    }
    if (opts.scroll) {
      requestAnimationFrame(() => {
        if (disposed || !vocabEl || vocabEl.hidden) return;
        scrollToVocab();
      });
    }
  };

  const submitVocab = async () => {
    if (!vocabEl || collection.busy || disposed) return;
    const keys = vocab.filter((v) => collection.selected.has(v.key) && collection.status[v.key] !== VOCAB_SERVER).map((v) => v.key);
    if (!keys.length) return;
    collection.busy = true;
    collection.result = null;
    paintVocab();
    const setBusyLabel = (cur, total) => {
      const b = vocabEl && vocabEl.querySelector("#rdVocabAdd");
      if (!b) return;
      b.disabled = true;
      b.innerHTML = `<span class="spinner light" style="width:14px;height:14px"></span> 正在加入 ${cur} / ${total}…`;
    };
    let ok = 0, exist = 0, fail = 0, localSaved = 0, aborted = false, lastErr = "";
    for (let i = 0; i < keys.length; i++) {
      setBusyLabel(i + 1, keys.length);
      const item = vocabByKey[keys[i]];
      if (!item) { fail += 1; continue; }
      const ctxs = item.context && item.context.text_en
        ? [{ text_en: item.context.text_en, text_zh: item.context.text_zh || "" }]
        : [];
      const payload = {
        term: item.term,
        item_type: "word",
        ipa: item.ipa || "",
        meaning_zh: item.zh || "",
        en_def: item.en_def || "",
        contexts: ctxs,
      };
      try {
        const resp = await post("/wordbook", payload);
        if (resp && resp.added) ok += 1; else exist += 1;
        collection.status[item.key] = VOCAB_SERVER;
        collection.selected.delete(item.key);
        if (isLocalSaved(item.term)) unmarkLocalSaved(item.term);
        markQuickAdded(item.term);
        try { dispatchAdded(resp.entry || { term: item.term }, resp.added, resp.existing); } catch (e) { /* noop */ }
      } catch (err) {
        const code = err && typeof err.status === "number" ? err.status : 0;
        if (code === 401) { aborted = true; lastErr = "登录状态已失效，请重新登录后再试"; break; }
        if (!code || code >= 500) {
          // 接口不可用（断网 / 超时 / 5xx）：本地降级暂存，不丢用户的选择
          markLocalSaved(item.term);
          localSaved += 1;
          collection.status[item.key] = VOCAB_LOCAL;
          lastErr = (err && err.message) || "单词本接口暂时不可用";
        } else {
          fail += 1;
          lastErr = (err && err.message) || "请求失败";
        }
      }
    }
    if (aborted) fail = Math.max(0, keys.length - ok - exist - localSaved);
    collection.busy = false;

    const bits = [`成功 ${ok} 个`, `已存在 ${exist} 个`, `失败 ${fail} 个`];
    if (localSaved) bits.push(`暂存本机 ${localSaved} 个`);
    let text = `批量加入结果：${bits.join("，")}。`;
    if (localSaved) text += " 单词本服务暂时不可用，暂存本机的词已记录在本机，服务恢复后重新勾选「批量加入单词本」即可同步。";
    if (aborted) text += ` ${lastErr}。`;
    else if (fail && lastErr) text += ` 失败原因：${lastErr}。`;
    const kind = (fail || localSaved) ? ((ok || exist) ? "warn" : "err") : "ok";
    collection.result = { kind, text };
    if (!disposed) paintVocab();

    if (ok > 0) {
      toast(`已加入单词本 ${ok} 个${exist ? `，${exist} 个已存在` : ""}${fail ? `，${fail} 个失败` : ""}${localSaved ? `，${localSaved} 个暂存本机` : ""}`);
      if (ctx && typeof ctx.refreshStats === "function") { try { ctx.refreshStats(); } catch (e) { /* noop */ } }
    } else if (exist > 0 && !fail && !localSaved && !aborted) {
      toast(`这 ${exist} 个词已在单词本中，无需重复添加`);
    } else if (localSaved > 0) {
      toast(`单词本接口暂时不可用，已把 ${localSaved} 个词暂存在本机`, "err");
    } else {
      toast(lastErr || "加入单词本失败，请稍后重试", "err");
    }
  };

  const onVocabChange = (e) => {
    const t = e.target;
    if (!(t instanceof HTMLInputElement)) return;
    if (t.id === "rdVocabAll") {
      const can = selectableVocab();
      if (t.checked) can.forEach((v) => collection.selected.add(v.key));
      else collection.selected.clear();
      vocabEl.querySelectorAll("[data-rd-vocab-check]").forEach((cb) => {
        const key = cb.dataset.rdVocabCheck;
        if (!key || collection.status[key] === VOCAB_SERVER) return;
        cb.checked = collection.selected.has(key);
        const li = cb.closest(".rd-vocab-item");
        if (li) li.classList.toggle("is-selected", cb.checked);
      });
      updateVocabControls();
      return;
    }
    const key = t.dataset ? t.dataset.rdVocabCheck : "";
    if (!key || !vocabByKey[key]) return;
    if (collection.status[key] === VOCAB_SERVER) { t.checked = false; return; }
    if (t.checked) collection.selected.add(key); else collection.selected.delete(key);
    const li = t.closest(".rd-vocab-item");
    if (li) li.classList.toggle("is-selected", t.checked);
    updateVocabControls();
  };

  const onVocabClick = (e) => {
    const t = e.target instanceof Element ? e.target : null;
    if (!t) return;
    if (t.closest("#rdVocabClear")) {
      collection.selected.clear();
      vocabEl.querySelectorAll("[data-rd-vocab-check]").forEach((cb) => {
        const key = cb.dataset.rdVocabCheck;
        if (!key || collection.status[key] === VOCAB_SERVER) return;
        cb.checked = false;
        const li = cb.closest(".rd-vocab-item");
        if (li) li.classList.remove("is-selected");
      });
      updateVocabControls();
      return;
    }
    if (t.closest("#rdVocabAdd")) submitVocab();
  };

  // 其他入口（完整词卡 / 快捷词卡）加入单词本时同步面板状态
  const onWordbookAdded = (e) => {
    const d = (e && e.detail) || {};
    const key = String(d.term || d.lemma || "").trim().toLowerCase();
    if (key) markVocabSaved(key, "server");
  };
  window.addEventListener("lingua:wordbook-added", onWordbookAdded);

  // F-02：移动端向下阅读时把设置栏收起（向上滚动 / 回到顶部 / 键盘焦点在栏内时恢复）；
  // 展开的「调整」面板在继续向下滚动时自动折叠，避免长期占屏。
  const updateBarTuck = (y, dy) => {
    if (!barWrap) return;
    if (!compactMq.matches) { barWrap.classList.remove("is-tucked"); return; }
    if (barWrap.classList.contains("is-open")) {
      if (dy > 6) { barWrap.classList.remove("is-open"); if (barToggle) barToggle.setAttribute("aria-expanded", "false"); }
      barWrap.classList.remove("is-tucked");
      return;
    }
    if (barWrap.contains(document.activeElement)) { barWrap.classList.remove("is-tucked"); return; }
    if (state.landing) return;
    const stuck = state.barTop > 0 && y + 60 >= state.barTop; // 设置栏已经吸顶（top:60px）
    if (dy > 6 && stuck && y > 160) barWrap.classList.add("is-tucked");
    else if (dy < -6 || y <= 120) barWrap.classList.remove("is-tucked");
  };

  const onScroll = () => {
    if (state.raf) return;
    state.raf = requestAnimationFrame(() => {
      state.raf = 0;
      const y = window.scrollY;
      const dy = y - state.lastY;
      state.lastY = y;
      updateBarTuck(y, dy);
      const pct = scrollPct();
      paintBar(pct);
      // 只记录「最远读到哪」：不回退已保存的进度，也避免刚打开页面（未滚动）就把旧进度清零。
      if (pct > state.lastSaved + 1) {
        state.lastSaved = pct;
        persist({ pct, read: state.read });
      }
      if (pct >= 90 && !state.read && !state.autoMarked) {
        state.autoMarked = true;
        state.read = true;
        state.lastSaved = pct;
        persist({ pct, read: true });
        paintReadBtn();
        revealVocab();
        toast("已读完整篇，已为你汇总本文重点词汇");
      }
    });
  };

  if (state.savedPct >= 8 && state.savedPct <= 92 && !state.read) {
    resumeEl.hidden = false;
    resumeEl.innerHTML = `<span>上次读到 <strong>${state.savedPct}%</strong></span>
      <button type="button" class="btn sm" id="rdResumeBtn">继续阅读</button>
      <button type="button" class="icon-btn sm flat" id="rdResumeClose" aria-label="关闭继续阅读提示">${icon("x")}</button>`;
  }

  const onClick = (e) => {
    const t = e.target instanceof Element ? e.target : null;
    if (!t) return;
    const toggleBtn = t.closest("#rdBarToggle");
    if (toggleBtn && root.contains(toggleBtn)) {
      if (!barWrap) return;
      const open = barWrap.classList.toggle("is-open");
      barWrap.classList.remove("is-tucked");
      if (barToggle) barToggle.setAttribute("aria-expanded", open ? "true" : "false");
      // 鼠标/触摸点按后把焦点从按钮上移走，这样继续向下阅读时设置栏可以正常收起；键盘操作保留焦点
      const pointer = e.detail > 0 || (e.sourceCapabilities && e.sourceCapabilities.firesTouchEvents);
      if (pointer && barToggle) barToggle.blur();
      return;
    }
    const lvBtn = t.closest("[data-rd-level-set]");
    if (lvBtn && root.contains(lvBtn)) {
      const val = lvBtn.dataset.rdLevelSet;
      if (LEVELS.some((l) => l.id === val) && state.prefs.level !== val) {
        state.prefs.level = val;
        if (barWrap) barWrap.classList.remove("is-tucked");
        applyPrefs();
      }
      return;
    }
    const lgBtn = t.closest("[data-rd-lang-set]");
    if (lgBtn && root.contains(lgBtn)) {
      const val = lgBtn.dataset.rdLangSet;
      if (LANGS.some((l) => l.id === val) && state.prefs.lang !== val) {
        state.prefs.lang = val;
        if (barWrap) barWrap.classList.remove("is-tucked");
        applyPrefs();
      }
      return;
    }
    const wordBtn = t.closest("[data-rd-word]");
    if (wordBtn && articleEl.contains(wordBtn)) {
      e.preventDefault();
      const sEnt = wordBtn.closest(".rd-s");
      openReaderCard(article, {
        lemma: wordBtn.dataset.rdWord || "",
        surface: wordBtn.dataset.rdSurface || wordBtn.textContent || "",
        contextEn: sEnt ? (sEnt.dataset.rdEn || "") : "",
        contextZh: sEnt ? (sEnt.dataset.rdZh || "") : "",
      });
      return;
    }
    if (t.closest("#rdReadToggle")) {
      state.read = !state.read;
      state.lastSaved = Math.max(state.lastSaved, scrollPct());
      persist({ pct: state.lastSaved, read: state.read });
      paintReadBtn();
      if (state.read) revealVocab();
      toast(state.read ? "已标记为「已读」" : "已取消「已读」标记");
      return;
    }
    if (t.closest("#rdFinishBtn")) {
      if (!state.read) {
        state.read = true;
        state.autoMarked = true;
        state.lastSaved = 100;
        persist({ pct: 100, read: true });
        paintBar(100);
        paintReadBtn();
        toast("已完成阅读，已为你汇总本文重点词汇");
      }
      revealVocab({ scroll: true });
      return;
    }
    if (t.closest("#rdResumeBtn")) {
      const max = maxScroll();
      const top = Math.round((state.savedPct / 100) * max);
      resumeEl.hidden = true;
      window.scrollTo({ top, behavior: "smooth" });
      return;
    }
    if (t.closest("#rdResumeClose")) {
      resumeEl.hidden = true;
    }
  };

  root.addEventListener("click", onClick);
  if (vocabEl) {
    vocabEl.addEventListener("change", onVocabChange);
    vocabEl.addEventListener("click", onVocabClick);
  }
  window.addEventListener("scroll", onScroll, { passive: true });
  ctx.onCleanup(() => {
    disposed = true;
    window.removeEventListener("scroll", onScroll);
    window.removeEventListener("lingua:wordbook-added", onWordbookAdded);
    root.removeEventListener("click", onClick);
    if (vocabEl) {
      vocabEl.removeEventListener("change", onVocabChange);
      vocabEl.removeEventListener("click", onVocabClick);
    }
    if (activeCollection && activeCollection.articleId === article.id) activeCollection = null;
    if (state.raf) { cancelAnimationFrame(state.raf); state.raf = 0; }
    clearTimeout(landingTimer);
    if (state.lastSaved !== state.savedPct) persist({ pct: state.lastSaved, read: state.read });
  });

  paintReadBtn();
  applyPrefs();
  paintBar(state.savedPct);
  // 已读过的文章：直接展示文末「本文词汇」汇总面板；未读的等读到底部（≥90%）或点「完成阅读」再出现
  if (state.read) revealVocab();
  if (barWrap) state.barTop = barWrap.getBoundingClientRect().top + window.scrollY; // 设置栏未吸顶时的自然位置
  onScroll();
}

/* ---------------- 阅读词汇卡片（词性 / 释义 / 音标 / 原文语境 / 例句 / 发音 / 收藏） ---------------- */
function normalizeLocal(local) {
  const w = local || {};
  const senses = Array.isArray(w.senses) && w.senses.length
    ? w.senses
    : (w.zh ? [{ pos: w.pos || "", meaning_zh: w.zh }] : []);
  return {
    term: w.term || "",
    lemma: w.term || "",
    ipa: w.ipa || "",
    pos: w.pos || "",
    zh: w.zh || "",
    en_def: w.en_def || "",
    senses,
    examples: Array.isArray(w.examples) ? w.examples : [],
    in_wordbook: false,
    audio_term: w.term || "",
  };
}

function mergeLive(base, live) {
  const out = { ...base };
  if (!live || typeof live !== "object") return out;
  if (live.ipa) out.ipa = live.ipa;
  const liveSenses = Array.isArray(live.senses) ? live.senses.filter((s) => s && s.meaning_zh) : [];
  if (liveSenses.length) {
    out.senses = liveSenses.slice(0, 4);
    out.zh = liveSenses[0].meaning_zh || out.zh;
    out.pos = liveSenses[0].pos || out.pos;
  } else if (live.meaning_zh) {
    out.senses = [{ pos: out.pos || "", meaning_zh: live.meaning_zh }];
    out.zh = live.meaning_zh;
  }
  if (Array.isArray(live.examples) && live.examples.length) out.examples = live.examples.slice(0, 3);
  if (live.en_def) out.en_def = live.en_def;
  if (live.lemma) out.lemma = live.lemma;
  if (live.audio_term) out.audio_term = live.audio_term;
  out.in_wordbook = !!live.in_wordbook;
  out.audio_us_url = live.audio_us_url || "";
  out.audio_uk_url = live.audio_uk_url || "";
  out.audio_us_avail = live.audio_us_avail;
  out.audio_uk_avail = live.audio_uk_avail;
  return out;
}

function readerCardHtml(state, info) {
  const d = state.data;
  const zhFirst = state.lang === "zh";
  const audioItem = {
    term: d.audio_term || info.lemma,
    audio_us_url: d.audio_us_url || wordAudioUrl(d.audio_term || info.lemma, "us"),
    audio_uk_url: d.audio_uk_url || wordAudioUrl(d.audio_term || info.lemma, "uk"),
    audio_us_avail: d.audio_us_avail,
    audio_uk_avail: d.audio_uk_avail,
  };
  const senses = (d.senses || []).filter((s) => s && s.meaning_zh);
  const examples = d.examples || [];
  const headZh = senses.map((s) => `<li>${s.pos ? `<span class="wc-pos">${esc(s.pos)}</span>` : ""}<span>${esc(s.meaning_zh)}</span></li>`).join("");

  const contextHtml = info.contextEn
    ? `<div class="rd-card-ctx">
        <h4>${icon("fileText")} 原文语境</h4>
        <div class="rd-ctx-en" lang="en">${highlightTerm(info.contextEn, info.surface || info.lemma)}</div>
        ${info.contextZh ? `<div class="rd-ctx-zh">${esc(info.contextZh)}</div>` : ""}
      </div>`
    : "";

  const sensesHtml = senses.length
    ? `<ul class="wc-senses rd-card-senses">${headZh}</ul>`
    : "";

  const examplesHtml = examples.length
    ? `<div class="wc-section">
        <h4>${icon("fileText")} 例句</h4>
        <div class="wc-examples">${examples.map((ex) => `<div class="wc-example">
          <div class="wc-ex-en" lang="en">${highlightTerm(ex.en, d.lemma || info.lemma)}</div>
          ${ex.zh ? `<div class="wc-ex-zh">${esc(ex.zh)}</div>` : ""}
        </div>`).join("")}</div>
      </div>`
    : "";

  const offlineNote = state.offline
    ? `<div class="wc-notfound rd-card-note">${icon("info")}<div><strong>词库服务暂时不可用</strong><span>已展示内置释义；发音与收藏可能无法同步到单词本（收藏会先记录在本机）。</span></div></div>`
    : "";

  const fav = d.in_wordbook
    ? `<button type="button" class="btn sm soft" id="rdFavBtn" disabled>${icon("check")} 已在单词本</button>`
    : state.localSaved
      ? `<button type="button" class="btn sm soft" id="rdFavBtn" disabled>${icon("check")} 已在本机收藏（待同步）</button>`
      : `<button type="button" class="btn sm" id="rdFavBtn">${icon("bookmark")} 收藏到单词本</button>`;

  const mergeNote = state.loading
    ? `<div class="wc-pending"><span class="spinner" style="width:14px;height:14px"></span> 正在核对词库…</div>`
    : "";

  const enDefHtml = d.en_def ? `<div class="wc-endef" lang="en"><b>EN</b> ${esc(d.en_def)}</div>` : "";

  return `<div class="wc-modal rd-card" data-rd-card="${esc(info.lemma)}">
    <div class="wc-head">
      <div class="wc-title-wrap">
        <div class="wc-title-line">
          <h2>${esc(d.lemma || info.lemma)}</h2>
          ${d.ipa ? `<span class="wc-ipa">${esc(d.ipa)}</span>` : ""}
          ${d.pos ? `<span class="badge">${esc(d.pos)}</span>` : ""}
        </div>
        ${info.surface && info.surface.toLowerCase() !== String(d.lemma || info.lemma).toLowerCase() ? `<div class="wc-meta"><span class="tiny muted">文中写法：${esc(info.surface)}</span></div>` : ""}
      </div>
      <div class="wc-tools">
        ${speakerBtn(audioItem, "us", { cls: "pron-btn wc-say", inner: " 美音" })}
        ${speakerBtn(audioItem, "uk", { cls: "pron-btn wc-say", inner: " 英音" })}
        <button type="button" class="icon-btn flat" id="rdCardClose" title="关闭" aria-label="关闭">${icon("x")}</button>
      </div>
    </div>
    <div class="wc-body">
      ${offlineNote}
      ${contextHtml}
      <div class="rd-card-order${zhFirst ? " zh-first" : ""}">
        ${zhFirst ? sensesHtml + enDefHtml : enDefHtml + sensesHtml}
      </div>
      ${examplesHtml}
      ${mergeNote}
    </div>
    <div class="wc-foot">
      ${fav}
      <button type="button" class="btn outline sm" id="rdFullCardBtn">${icon("bookOpen")} 打开完整词卡</button>
    </div>
  </div>`;
}

function openReaderCard(article, { lemma, surface = "", contextEn = "", contextZh = "" }) {
  const key = String(lemma || "").trim().toLowerCase();
  const local = (article.words || {})[key] || {};
  const info = { lemma: key, surface: surface || local.term || key, contextEn: String(contextEn || "").slice(0, 380), contextZh: String(contextZh || "").slice(0, 380) };
  const base = normalizeLocal({ ...local, term: local.term || key });
  const favKey = base.lemma || key;
  let state = {
    data: { ...base, lemma: favKey },
    loading: true,
    offline: false,
    localSaved: isLocalSaved(favKey),
    lang: loadPrefs().lang,
    favBusy: false,
  };
  let panelRef = null;
  let closeFn = null;

  const paint = () => {
    if (!panelRef || !document.body.contains(panelRef)) return;
    // F-05：词库数据回来后会整块重绘卡片——若焦点原本在弹窗内，重绘后还回同一个控件（失效则回到弹窗本身）
    const active = document.activeElement;
    const hadFocus = !!(active && panelRef.contains(active));
    const keepId = hadFocus && active.id ? active.id : "";
    panelRef.innerHTML = readerCardHtml(state, info);
    bind();
    if (hadFocus) {
      let again = null;
      if (keepId) again = Array.from(panelRef.querySelectorAll("[id]")).find((el) => el.id === keepId) || null;
      if (again && !again.disabled) again.focus({ preventScroll: true });
      else if (typeof panelRef.focus === "function") panelRef.focus({ preventScroll: true }); // 回到弹窗本身（tabindex=-1）
    }
  };

  const updateFavUi = () => {
    if (!panelRef) return;
    const foot = panelRef.querySelector(".wc-foot");
    if (!foot) return;
    const old = foot.querySelector("#rdFavBtn");
    if (!old) return;
    let html;
    if (state.data.in_wordbook) html = `<button type="button" class="btn sm soft" id="rdFavBtn" disabled>${icon("check")} 已在单词本</button>`;
    else if (state.localSaved) html = `<button type="button" class="btn sm soft" id="rdFavBtn" disabled>${icon("check")} 已在本机收藏（待同步）</button>`;
    else html = `<button type="button" class="btn sm" id="rdFavBtn">${icon("bookmark")} 收藏到单词本</button>`;
    old.outerHTML = html;
    const btn = panelRef.querySelector("#rdFavBtn");
    if (btn) btn.addEventListener("click", onFav);
  };

  const onFav = async () => {
    if (state.favBusy || state.data.in_wordbook) return;
    const btn = panelRef && panelRef.querySelector("#rdFavBtn");
    state.favBusy = true;
    if (btn) { btn.disabled = true; btn.innerHTML = "收藏中…"; }
    const d = state.data;
    const term = d.lemma || favKey;
    const payload = {
      term,
      item_type: "word",
      ipa: d.ipa || "",
      meaning_zh: d.zh || (d.senses && d.senses[0] && d.senses[0].meaning_zh) || "",
      en_def: d.en_def || "",
      contexts: (info.contextEn ? [{ text_en: info.contextEn, text_zh: info.contextZh || "" }] : []),
    };
    try {
      const resp = await post("/wordbook", payload);
      state.favBusy = false;
      state.data.in_wordbook = true;
      if (state.localSaved) { unmarkLocalSaved(term); state.localSaved = false; }
      markQuickAdded(term);
      if (activeCollection) activeCollection.markSaved(term, "server");
      const entry = resp.entry || { term };
      try { dispatchAdded(entry, resp.added, resp.existing); } catch (e) { /* noop */ }
      if (panelRef) {
        updateFavUi();
        const titleEl = panelRef.querySelector(".wc-title-line");
        if (titleEl && !panelRef.querySelector(".wc-added-note")) {
          const note = document.createElement("span");
          note.className = "badge ok wc-added-note";
          note.innerHTML = `${icon("check")} 已在单词本`;
          titleEl.appendChild(note);
        }
      }
      toast(resp.added ? `已加入单词本：${entry.term || term}` : `单词本里已有：${entry.term || term}`);
    } catch (err) {
      state.favBusy = false;
      markLocalSaved(term);
      state.localSaved = true;
      if (activeCollection) activeCollection.markSaved(term, "local");
      if (panelRef) {
        updateFavUi();
        const body = panelRef.querySelector(".wc-body");
        if (body && !panelRef.querySelector(".rd-card-save-note")) {
          body.insertAdjacentHTML("beforeend", `<div class="wc-notfound rd-card-save-note rd-card-note">${icon("info")}<div><strong>单词本接口暂时不可用</strong><span>已先记录在本机（${esc(term)}），接口恢复后可重新收藏；${esc(err.message || "请稍后重试")}</span></div></div>`);
        }
      }
      toast("单词本接口不可用，已先在本机记录收藏", "err");
    }
  };

  const bind = () => {
    if (!panelRef) return;
    // F-05：语境 / 例句里的可点词保留鼠标点击，但移出 Tab 顺序——键盘只需经过「美音 / 英音 / 关闭 / 收藏 / 打开完整词卡」
    panelRef.querySelectorAll(".word-tap").forEach((el) => el.setAttribute("tabindex", "-1"));
    panelRef.querySelectorAll("[data-close-modal]").forEach((b) => b.addEventListener("click", () => closeFn && closeFn()));
    panelRef.querySelector("#rdCardClose")?.addEventListener("click", () => closeFn && closeFn());
    panelRef.querySelector("#rdFavBtn")?.addEventListener("click", onFav);
    panelRef.querySelector("#rdFullCardBtn")?.addEventListener("click", () => {
      if (closeFn) closeFn();
      openWordCard(state.data.lemma || favKey, { itemType: "word", contextEn: info.contextEn, contextZh: info.contextZh });
    });
  };

  openModal(readerCardHtml(state, info), {
    width: "min(580px, 96vw)",
    onMount(panel, close) {
      panelRef = panel;
      closeFn = close;
      bind();
      (async () => {
        try {
          const qs = new URLSearchParams({ term: favKey, type: "word" });
          if (info.contextEn) qs.set("context_en", info.contextEn);
          if (info.contextZh) qs.set("context_zh", info.contextZh);
          const live = await get(`/words/quick?${qs.toString()}`, { timeout: 20000 });
          if (!panelRef || !document.body.contains(panelRef)) return;
          state.data = { ...mergeLive(state.data, live), lemma: favKey, term: state.data.term || favKey };
          if (state.data.in_wordbook) {
            markQuickAdded(favKey);
            if (state.localSaved) { unmarkLocalSaved(favKey); state.localSaved = false; }
          }
          state.loading = false;
          state.offline = false;
          paint();
          // 之前接口不通时记在本机的收藏：词库恢复后自动补交到单词本
          if (!state.data.in_wordbook && state.localSaved) onFav();
        } catch (err) {
          if (!panelRef || !document.body.contains(panelRef)) return;
          state.loading = false;
          state.offline = true;
          paint();
        }
      })();
    },
  });
}

/* ---------------- 页面入口 ---------------- */
export async function renderReader(view, ctx, param, query) {
  const id = String(param || "").trim();
  const article = id ? ARTICLES.find((a) => a.id === id) : null;
  if (article) {
    renderArticle(view, ctx, article);
    return;
  }
  if (id) toast("未找到这篇文章，已返回文章列表", "err");
  renderList(view, ctx);
}
