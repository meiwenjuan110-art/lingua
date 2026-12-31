// Single-page app shell, auth guard & router.
import { get, post, getToken, setToken } from "./api.js";
import { icon, closeModal, stopPronunciation, toast, esc } from "./ui.js";
import { renderHome, renderUpload, renderBatch, renderSources } from "./pages-library.js";
// 其余页面按需动态加载（首屏少下 ~150KB：pages-journey 92KB、pages-video 64KB、pages-admin 38KB…）
const lazyRenderers = {
  series: () => import("./pages-series.js").then((m) => m.renderSeries),
  read: () => import("./pages-reader.js").then((m) => m.renderReader),
  digest: () => import("./pages-digests.js").then((m) => m.renderDigest),
  practice: () => import("./pages-practice.js").then((m) => m.renderPractice),
  video: () => import("./pages-video.js").then((m) => m.renderVideo),
  journey: () => import("./pages-journey.js").then((m) => m.renderJourney),
  wordbook: () => import("./pages-wordbook.js").then((m) => m.renderWordbook),
  review: () => import("./pages-review.js").then((m) => m.renderReview),
  reviewSession: () => import("./pages-review.js").then((m) => m.renderReviewSession),
  share: () => import("./pages-share.js").then((m) => m.renderShare),
  tutor: () => import("./pages-tutor.js").then((m) => m.renderTutor),
  memos: () => import("./pages-tutor.js").then((m) => m.renderMemos),
  admin: () => import("./pages-admin.js").then((m) => m.renderAdmin),
  account: () => import("./pages-auth.js").then((m) => m.renderAccount),
  register: () => import("./pages-auth.js").then((m) => m.renderRegister),
};
import { renderLogin } from "./pages-auth.js";
import "./word-card.js";

const view = document.getElementById("view");
const crumbEl = document.getElementById("crumb");
const cleanups = [];
let shellStats = null;
let shellUser = null;
let shellReview = null; // F-06：今日复习统一口径 { total, hasTasks }（today_total / has_tasks，旧后端由前端兜底）
let routeSeq = 0; // 路由代次：过期路由的延迟 loading 提示不再出现
let authRestoring = false;

// 今日复习数字：首页 Hero、侧栏、底栏角标统一走这一处（0 或空时不显示数字）
function normalizeReview(total, hasTasks) {
  const num = Number(total);
  const n = Number.isFinite(num) && num > 0 ? Math.floor(num) : 0;
  const has = hasTasks != null ? !!hasTasks : n > 0;
  return { total: n, hasTasks: has };
}
function reviewFromSummary(home) {
  const tr = home && home.today_review;
  if (!tr) return null;
  const due = Number(tr.due_total || 0) || 0;
  const rec = Number(tr.recommended_new_count || 0) || 0;
  // 兼容旧后端（无 today_total / has_tasks）：按同一口径在前端兜底
  const total = tr.today_total != null ? tr.today_total : due + rec;
  const has = tr.has_tasks != null ? !!tr.has_tasks : !!(tr.has_due || Number(total) > 0);
  return normalizeReview(total, has);
}
function paintReviewBadge() {
  const show = !!(shellReview && shellReview.hasTasks && shellReview.total > 0);
  const text = show ? (shellReview.total > 99 ? "99+" : String(shellReview.total)) : "0";
  const label = show ? `今日复习 ${shellReview.total} 个任务` : "今日复习";
  ["navReviewCount", "mobileReviewCount"].forEach((id) => {
    const el = document.getElementById(id);
    if (!el) return;
    el.textContent = text;
    el.hidden = !show;
    const link = el.closest("a");
    if (link) link.setAttribute("aria-label", label);
  });
}

function applyUser() {
  const nameEl = document.getElementById("sideUserName");
  const avatarEl = document.getElementById("sideUserAvatar");
  const levelEl = document.getElementById("sideUserLevel");
  const adminItem = document.getElementById("navAdminItem");
  if (nameEl) nameEl.textContent = shellUser ? (shellUser.nickname || shellUser.email || shellUser.phone || "学习者") : "未登录";
  if (avatarEl) {
    const ch = shellUser ? (shellUser.nickname || shellUser.email || "L").trim().charAt(0).toUpperCase() : "L";
    avatarEl.textContent = ch || "L";
  }
  if (levelEl) levelEl.textContent = shellUser
    ? (shellUser.role === "admin" ? "管理员 · 全站管理权限" : "个人学习空间")
    : "登录后同步学习进度";
  if (adminItem) adminItem.style.display = shellUser && shellUser.role === "admin" ? "" : "none";
}

const appCtx = {
  onCleanup(fn) { if (typeof fn === "function") cleanups.push(fn); },
  navigate(hash) { if (location.hash === hash) handleRoute(); else location.hash = hash; },
  setCrumb(html) { crumbEl.innerHTML = html; },
  toast,
  getUser() { return shellUser; },
  setUser(user) { shellUser = user || null; applyUser(); },
  getStats() { return shellStats; },
  // F-06：首页算出今日复习口径后回写外壳角标（侧栏 + 底栏），保证 Hero / 侧栏 / 底栏三处一致
  setReviewBadge(total, hasTasks) {
    shellReview = normalizeReview(total, hasTasks);
    paintReviewBadge();
  },
  // 复用在飞的 /home/summary 请求：首页渲染与外壳角标共用一次请求
  _homePromise: null,
  refreshHomeSummary() {
    if (!shellUser) return Promise.resolve(null);
    if (appCtx._homePromise) return appCtx._homePromise;
    const run = get("/home/summary")
      .catch(() => null)
      .then((home) => {
        const rv = reviewFromSummary(home);
        if (rv) { shellReview = rv; paintReviewBadge(); }
        return home;
      })
      .finally(() => { appCtx._homePromise = null; });
    appCtx._homePromise = run;
    return run;
  },
  // 复用在飞的 /stats 请求：路由守卫 + 页面同时调用时只发一次。
  _statsPromise: null,
  async logout() {
    try { await post("/auth/logout", {}); } catch (e) { /* noop */ }
    setToken("");
    shellUser = null;
    shellStats = null;
    shellReview = null;
    applyUser();
    closeModal();
    if (location.hash === "#/login") handleRoute(); else location.hash = "#/login";
  },
  async refreshStats() {
    if (!shellUser) return null;
    if (appCtx._statsPromise) return appCtx._statsPromise;
    const run = (async () => {
      try {
        const statsPromise = get("/stats");
        // 直接落在非首页路由时，补拉一次 /home/summary 以拿到今日复习口径（每个会话只补一次；首页会自行刷新）
        if (shellReview === null) appCtx.refreshHomeSummary();
        shellStats = await statsPromise;
        updateShell();
        return shellStats;
      } catch (e) {
        return shellStats;
      } finally {
        appCtx._statsPromise = null;
      }
    })();
    appCtx._statsPromise = run;
    return run;
  },
};

async function ensureUser() {
  if (shellUser) return shellUser;
  if (!getToken() || authRestoring) return shellUser;
  authRestoring = true;
  try {
    const resp = await get("/auth/me");
    shellUser = resp.user || null;
    applyUser();
  } catch (e) {
    shellUser = null;
    setToken("");
  } finally {
    authRestoring = false;
  }
  return shellUser;
}

function hydrateIcons(root = document) {
  root.querySelectorAll("[data-ico]").forEach((el) => {
    if (el.dataset.icoDone) return;
    el.innerHTML = icon(el.dataset.ico);
    el.dataset.icoDone = "1";
  });
}

function updateShell() {
  applyUser();
  if (!shellStats || !shellUser) return;
  const count = document.getElementById("navWordCount");
  if (count) count.textContent = String(shellStats.wordbook?.total ?? 0);
  // 今日复习角标不再取 wordbook.due（口径与 Hero 不一致，F-06）：统一由 shellReview 绘制
  paintReviewBadge();
  const tip = document.getElementById("sideTipText");
  if (tip) {
    const active = shellStats.continue_session;
    if (active) {
      tip.textContent = `你有一节进行中的精听课（${active.stage === "listening" ? "听词认词" : (active.stage === "video" || active.stage === "recognition") ? "逐句精听" : active.stage === "summary" ? "英文复述" : "已完成"}），继续完成它吧。`;
    } else if (shellStats.wordbook?.new > 0) {
      tip.textContent = `单词本里还有 ${shellStats.wordbook.new} 个新词，学完视频后别忘了录一遍发音。`;
    } else {
      tip.textContent = "先听发音、看单词、看意思，再逐句精听：遮住字幕听完一句，核对完再进下一句。";
    }
  }
}

function runCleanups() {
  while (cleanups.length) {
    const fn = cleanups.pop();
    try { fn(); } catch (e) { /* noop */ }
  }
}

function parseRoute() {
  const raw = (location.hash || "#/home").replace(/^#\/?/, "");
  const [pathPart, queryPart = ""] = raw.split("?");
  const parts = pathPart.split("/").filter(Boolean);
  const query = Object.fromEntries(new URLSearchParams(queryPart));
  return { name: parts[0] || "home", param: parts[1] ? decodeURIComponent(parts[1]) : "", query };
}

function setActiveNav(name) {
  const map = { home: "home", video: "home", upload: "upload", wordbook: "wordbook", review: "review", tutor: "tutor", memos: "memos", batch: "batch", sources: "sources", journey: "home", admin: "admin", series: "series", account: "account", read: "read", digest: "review", practice: "review" };
  const active = map[name] || "home";
  document.querySelectorAll("[data-nav]").forEach((el) => {
    el.classList.toggle("active", el.dataset.nav === active);
  });
  const moreBtnEl = document.getElementById("mobileMoreBtn");
  if (moreBtnEl) moreBtnEl.classList.toggle("active", MORE_NAV_KEYS.has(active));
}

// 移动端底栏「更多」抽屉（PM-P0-1）：底栏 5 项常驻（视频库 / 复习 / 上传 / 单词本 / 更多），其余入口收进抽屉
const MORE_NAV_KEYS = new Set(["series", "tutor", "memos", "batch", "sources", "read"]);
const moreRoot = document.getElementById("mobileMore");
const moreBtn = document.getElementById("mobileMoreBtn");
// F-07：抽屉打开时给背景（主界面 + 底栏）加 inert，焦点只能在抽屉内
const MORE_INERT_TARGETS = [".app", ".mobile-bottom"];
function setMoreInert(on) {
  MORE_INERT_TARGETS.forEach((sel) => {
    const el = document.querySelector(sel);
    if (!el) return;
    if (on) el.setAttribute("inert", "");
    else el.removeAttribute("inert");
  });
}
function setMoreOpen(open) {
  if (!moreRoot || !moreBtn) return;
  if (open === !moreRoot.hidden) return; // 状态未变时不重复处理（避免路由切换时抢焦点）
  moreRoot.hidden = !open;
  moreBtn.setAttribute("aria-expanded", open ? "true" : "false");
  document.body.classList.toggle("more-open", open);
  setMoreInert(open);
  if (open) {
    const first = moreRoot.querySelector(".more-grid a") || moreRoot.querySelector(".more-sheet");
    if (first) first.focus({ preventScroll: true });
  } else if (moreRoot.contains(document.activeElement) || document.activeElement === document.body) {
    moreBtn.focus({ preventScroll: true });
  }
}

const CRUMBS = {
  home: "<span>视频库</span>",
  upload: "<span>视频库</span><span>/</span><strong>上传视频</strong>",
  wordbook: "<span>学习空间</span><span>/</span><strong>单词本</strong>",
  review: "<span>学习空间</span><span>/</span><strong>今日复习</strong>",
  tutor: "<span>学习空间</span><span>/</span><strong>AI 英语助手</strong>",
  memos: "<span>学习空间</span><span>/</span><strong>备忘录</strong>",
  batch: "<span>学习空间</span><span>/</span><strong>批量生成</strong>",
  sources: "<span>学习空间</span><span>/</span><strong>词库与来源</strong>",
  admin: "<span>管理端</span><span>/</span><strong>AI 模型与用户管理</strong>",
  series: "<span>学习空间</span><span>/</span><strong>系列课程</strong>",
  read: "<span>学习空间</span><span>/</span><strong>自适应阅读</strong>",
  digest: "<span>学习空间</span><span>/</span><strong>每日精选</strong>",
  practice: "<span>学习空间</span><span>/</span><strong>输出练习</strong>",
  account: "<span>学习空间</span><span>/</span><strong>账号设置</strong>",
  login: "<span>登录</span>",
  register: "<span>注册</span>",
};

function setAuthMode(on) {
  document.body.classList.toggle("auth-mode", !!on);
}

async function handleRoute() {
  routeSeq += 1;
  setMoreOpen(false);
  // H5 share landing: /s/{videoId} is a public page (no login required).
  if ((location.pathname || "").startsWith("/s/")) {
    setAuthMode(false);
    crumbEl.innerHTML = '<span>分享课程</span>';
    applyUser();
    document.querySelectorAll("[data-nav]").forEach((el) => el.classList.remove("active"));
    try {
      await (await lazyRenderers.share())(view);
    } catch (err) {
      view.innerHTML = `<div class="empty"><strong>分享页加载失败</strong><p>${esc(err.message || "")}</p></div>`;
    }
    hydrateIcons(document);
    return;
  }
  runCleanups();
  closeModal();
  stopPronunciation();
  const { name, param, query } = parseRoute();
  const isAuthPage = name === "login" || name === "register";
  let user = await ensureUser();

  if (isAuthPage) {
    if (user) {
      const target = (query.redirect && query.redirect.startsWith("#/")) ? query.redirect : "#/home";
      location.hash = target;
      return;
    }
    setAuthMode(true);
    crumbEl.innerHTML = CRUMBS[name];
    if (name === "login") await renderLogin(view, appCtx, query);
    else await (await lazyRenderers.register())(view, appCtx, query);
    return;
  }

  if (!user) {
    // Protected route: show login inline while keeping the requested hash for after login.
    setAuthMode(true);
    crumbEl.innerHTML = CRUMBS.login;
    const redirect = (location.hash && !location.hash.startsWith("#/login") && !location.hash.startsWith("#/register")) ? location.hash : "#/home";
    await renderLogin(view, appCtx, { redirect });
    hydrateIcons(document);
    return;
  }

  setAuthMode(false);
  setActiveNav(name);
  crumbEl.innerHTML = CRUMBS[name] || "<span>视频库</span>";
  // 切页过渡：不立刻清空旧页面（spinner 会让每次切页都「闪白」）。慢链路下旧内容先留着，
  // 超过 LOADING_DELAY_MS 还没画出来（renderer 自己负责渲染内容）才显示加载提示。
  const routeToken = routeSeq;
  const loadingTimer = setTimeout(() => {
    if (routeToken !== routeSeq) return;
    const cur = document.getElementById("view");
    if (cur && !cur.querySelector(".page-enter,.journey-wrap,.auth-page,.empty,.skeleton,.tutor-page,.memos-page,.account-page,.admin-page,.review-home,.review-session")) {
      cur.innerHTML = `<div style="padding:60px 0;display:grid;place-items:center;gap:12px;color:var(--muted)"><span class="spinner" style="width:26px;height:26px"></span><span>正在加载…</span></div>`;
    }
  }, 260);
  window.scrollTo({ top: 0, behavior: "instant" });
  applyUser();
  appCtx.refreshStats();
  try {
    if (name === "series") await (await lazyRenderers.series())(view, appCtx, param, query);
    else if (name === "read") await (await lazyRenderers.read())(view, appCtx, param, query);
    else if (name === "digest") await (await lazyRenderers.digest())(view, appCtx, param, query);
    else if (name === "practice") await (await lazyRenderers.practice())(view, appCtx, param, query);
    else if (name === "upload") await renderUpload(view, appCtx, query);
    else if (name === "wordbook") await (await lazyRenderers.wordbook())(view, appCtx, query);
    else if (name === "tutor") await (await lazyRenderers.tutor())(view, appCtx, query);
    else if (name === "memos") await (await lazyRenderers.memos())(view, appCtx, query);
    else if (name === "review" && param) await (await lazyRenderers.reviewSession())(view, appCtx, param);
    else if (name === "review") await (await lazyRenderers.review())(view, appCtx, query);
    else if (name === "batch") await renderBatch(view, appCtx, query);
    else if (name === "sources") await renderSources(view, appCtx, query);
    else if (name === "account") await (await lazyRenderers.account())(view, appCtx, query);
    else if (name === "admin") {
      document.title = "管理端 · LINGUA 精听工坊";
      if (user.role !== "admin") {
        view.innerHTML = `<div class="page-enter"><div class="empty" style="margin-top:30px"><span data-ico="lock" style="display:contents"></span><strong>需要管理员权限</strong><p>当前账号没有访问管理端的权限。</p><a class="btn outline" href="#/home">返回视频库</a></div></div>`;
        hydrateIcons(view);
        return;
      }
      await (await lazyRenderers.admin())(view, appCtx, query);
    }
    else if (name === "video" && param) await (await lazyRenderers.video())(view, appCtx, param, query);
    else if (name === "journey" && param) await (await lazyRenderers.journey())(view, appCtx, param, query);
    else await renderHome(view, appCtx, query);
  } catch (err) {
    console.error(err);
    if (err && err.status === 401) {
      setAuthMode(true);
      crumbEl.innerHTML = CRUMBS.login;
      await renderLogin(view, appCtx, { redirect: location.hash });
      hydrateIcons(document);
      return;
    }
    view.innerHTML = `<div class="page-enter"><div class="empty" style="margin-top:30px">
      <span data-ico="alert" style="display:contents"></span>
      <strong>页面加载失败</strong>
      <p style="margin:0;max-width:420px">${err.message || "发生未知错误"}</p>
      <div class="row" style="justify-content:center"><button class="btn soft" id="retryRoute">重新加载</button><a class="btn outline" href="#/home">返回视频库</a></div>
    </div></div>`;
    hydrateIcons(view);
    const retry = document.getElementById("retryRoute");
    if (retry) retry.addEventListener("click", handleRoute);
  } finally {
    clearTimeout(loadingTimer);
  }
  hydrateIcons(document);
}

window.addEventListener("lingua:unauthorized", () => {
  shellUser = null;
  shellStats = null;
  shellReview = null;
  applyUser();
  if (!location.hash.startsWith("#/login") && !location.hash.startsWith("#/register")) {
    setAuthMode(true);
    const redirect = location.hash || "#/home";
    crumbEl.innerHTML = CRUMBS.login;
    renderLogin(view, appCtx, { redirect }).then(() => hydrateIcons(document));
  }
});

document.getElementById("sideLogoutBtn")?.addEventListener("click", () => appCtx.logout());

// 更多抽屉：按钮开关、遮罩/关闭按钮/选项点击关闭、Esc 关闭
moreBtn?.addEventListener("click", () => setMoreOpen(moreRoot.hidden));
moreRoot?.addEventListener("click", (e) => {
  if (e.target.closest("[data-more-close]") || e.target.closest(".more-grid a")) setMoreOpen(false);
});
function moreFocusables() {
  if (!moreRoot) return [];
  return Array.from(moreRoot.querySelectorAll('a[href], button:not([disabled]), [tabindex]:not([tabindex="-1"])')).filter((el) => el.getClientRects().length > 0);
}
document.addEventListener("keydown", (e) => {
  if (!moreRoot || moreRoot.hidden) return;
  if (e.key === "Escape") { e.preventDefault(); setMoreOpen(false); return; }
  if (e.key !== "Tab") return;
  // F-07：焦点陷阱——Tab / Shift+Tab 只在「更多」抽屉内循环，不再跳到背景页面
  const list = moreFocusables();
  if (!list.length) { e.preventDefault(); return; }
  const first = list[0];
  const last = list[list.length - 1];
  const active = document.activeElement;
  if (!moreRoot.contains(active)) { e.preventDefault(); (e.shiftKey ? last : first).focus(); return; }
  if (e.shiftKey && active === first) { e.preventDefault(); last.focus(); }
  else if (!e.shiftKey && active === last) { e.preventDefault(); first.focus(); }
});

hydrateIcons(document);
applyUser();
if (!location.hash) history.replaceState(null, "", "#/home");
window.addEventListener("hashchange", handleRoute);
// 横竖屏旋转后视口高度变化，瞬时归零避免残留滚动位置（P0-M02 可选加固）。
window.addEventListener("orientationchange", () => {
  window.scrollTo({ top: 0, behavior: "instant" });
});
handleRoute();
