// 管理端：AI 模型切换与接口配置（保存后立即生效，无需重启服务）
import { get, post, put, patch, del } from "./api.js";
import { icon, esc, toast, confirmDialog } from "./ui.js";

function hydrate(root) {
  root.querySelectorAll("[data-ico]").forEach((el) => {
    if (el.dataset.icoDone) return;
    el.innerHTML = icon(el.dataset.ico);
    el.dataset.icoDone = "1";
  });
}

function maskSource(source) {
  return { remote: "已从 /models 实时获取", "remote-cache": "模型列表缓存（5 分钟内）", cache: "上游暂时不可用，显示上次缓存", fallback: "上游暂时不可用，显示内置常用模型" }[source] || source || "";
}

function statusBadge(cfg) {
  if (cfg.enabled) return `<span class="badge ok">${icon("check")} AI 已启用</span>`;
  if (cfg.configured) return `<span class="badge status-processing">AI 已暂停</span>`;
  return `<span class="badge status-failed">未配置</span>`;
}

function toneClass(ok) { return ok ? "ok" : "err"; }

export async function renderAdmin(view, ctx) {
  document.title = "管理端 · LINGUA 精听工坊";
  let data;
  try {
    data = await get("/system/ai/config");
  } catch (err) {
    view.innerHTML = `<div class="empty" style="margin-top:30px"><span data-ico="alert" style="display:contents"></span><strong>管理端加载失败</strong><p>${esc(err.message || "请确认服务已启动")}</p></div>`;
    hydrate(view);
    return;
  }
  let cfg = data.config || {};
  let models = data.models || { chat_models: [], source: "" };
  let testResult = null;
  let saving = false;
  let testing = false;
  let coverage = null;
  try { coverage = await get("/audio/coverage"); } catch (e) { coverage = null; }
  let preload = null;
  try { preload = await get("/audio/preload/status"); } catch (e) { preload = null; }
  let preloadTimer = null;
  let preloadRenderedKey = "";
  if (ctx && typeof ctx.onCleanup === "function") {
    ctx.onCleanup(() => { if (preloadTimer) { clearInterval(preloadTimer); preloadTimer = null; } });
  }
  let covKey = "";
  let covWords = null;
  let covLoading = false;
  let covFilter = "";
  let adminOverview = null;
  let adminUsers = [];
  let adminUserTotal = 0;
  let adminUserQuery = "";
  let adminVideos = [];
  try {
    const [ov, us] = await Promise.all([get("/admin/overview"), get("/admin/users?limit=200")]);
    adminOverview = ov;
    adminUsers = us.items || [];
    adminUserTotal = us.total || adminUsers.length;
  } catch (e) { adminOverview = null; adminUsers = []; }
  try {
    const vs = await get("/admin/videos?limit=200");
    adminVideos = vs.items || [];
  } catch (e) { adminVideos = []; }

  function fmtClockMs(iso) {
    if (!iso) return "—";
    try {
      const d = new Date(iso);
      return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")} ${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
    } catch (e) { return String(iso); }
  }

  function usersCardHtml() {
    const ov = adminOverview;
    const stats = ov ? `<div class="admin-facts" style="margin-bottom:12px">
      <div><dt>用户</dt><dd>${ov.users.total}（活跃 ${ov.users.active} · 管理员 ${ov.users.admins}）</dd></div>
      <div><dt>课程</dt><dd>${ov.videos.total}（公开演示 ${ov.videos.public_demo} · 私有 ${ov.videos.private}）</dd></div>
      <div><dt>单词本条目</dt><dd>${ov.wordbook_entries}</dd></div>
      <div><dt>精听会话 / 批量任务</dt><dd>${ov.journey_sessions} / ${ov.batch_jobs}</dd></div>
      <div><dt>备忘录 / 拒绝回答</dt><dd>${ov.memos ?? 0} 条 / ${ov.users.refuse_non_english_on ?? 0} 人开启</dd></div>
    </div>` : "";
    const rows = adminUsers.map((u) => {
      const ident = [
        u.email ? `${icon("message")} ${esc(u.email)}` : "",
        u.phone ? `${icon("headphones")} ${esc(u.phone)}` : "",
        u.wechat_bound ? "微信已绑定" : "",
      ].filter(Boolean).join(" · ") || "仅微信登录";
      const active = u.status === "active";
      const admin = u.role === "admin";
      const counts = u.counts ? `单词 ${u.counts.wordbook} · 备忘录 ${u.counts.memos ?? 0} · 课程 ${u.counts.videos} · 精听 ${u.counts.journeys}` : "";
      const refuse = !!u.refuse_non_english;
      return `<tr data-uid="${u.id}">
        <td style="padding:8px"><strong>${esc(u.nickname || "未命名")}</strong><div class="tiny muted">#${u.id} · ${ident}</div></td>
        <td><span class="badge ${admin ? "cet6" : "basic"}">${admin ? "管理员" : "用户"}</span></td>
        <td><span class="badge ${active ? "ok" : "err"}">${active ? "正常" : "已停用"}</span></td>
        <td><span class="badge ${refuse ? "lime" : "basic"}" title="开启后 AI 只回答英语学习范围内的问题，范围外的问题会被拒绝回答；默认关闭">${icon("lock")} 拒绝回答${refuse ? " · 开" : " · 关"}</span></td>
        <td class="small muted">${counts || "—"}</td>
        <td class="small muted">${fmtClockMs(u.created_at)}<br/>${u.last_login_at ? "登录 " + fmtClockMs(u.last_login_at) : "从未登录"}</td>
        <td><div class="row" style="gap:4px;flex-wrap:wrap">
          <button class="btn ghost sm" data-user-action="toggle-role" data-uid="${u.id}" data-role="${admin ? "user" : "admin"}" type="button">${admin ? "设为用户" : "设为管理员"}</button>
          <button class="btn ghost sm" data-user-action="toggle-status" data-uid="${u.id}" data-status="${active ? "disabled" : "active"}" type="button">${active ? "停用" : "启用"}</button>
          <button class="btn ghost sm" data-user-action="toggle-refuse" data-uid="${u.id}" data-refuse="${refuse ? "0" : "1"}" type="button">${refuse ? "关闭拒绝回答" : "开启拒绝回答"}</button>
          <button class="btn ghost sm" data-user-action="reset-pwd" data-uid="${u.id}" type="button">重置密码</button>
          <button class="btn ghost sm" data-user-action="delete" data-uid="${u.id}" data-name="${esc(u.nickname || u.email || u.phone || ("#" + u.id))}" type="button" style="color:#b2523c">删除</button>
        </div></td>
      </tr>`;
    }).join("");
    return `<section class="admin-card" style="margin-top:18px" id="adminUsersCard">
      <div class="admin-card-head">
        <div><h2>${icon("bookOpen")} 用户管理</h2><p>支持邮箱 / 手机号 + 密码以及微信小程序登录；每位用户的课程、单词本、精听记录、批量任务与录音互相隔离。</p></div>
        <div class="row" style="gap:8px">
          <input class="field" id="adminUserSearch" type="search" placeholder="搜索邮箱 / 手机号 / 昵称" value="${esc(adminUserQuery)}" style="width:220px;height:36px" />
          <button class="btn soft sm" id="adminUserSearchBtn" type="button">${icon("search")} 搜索</button>
        </div>
      </div>
      ${stats}
      <div style="overflow:auto"><table class="admin-table" style="width:100%;border-collapse:collapse;font-size:12.5px">
        <thead><tr style="text-align:left;color:var(--muted)"><th style="padding:6px 8px">用户</th><th>角色</th><th>状态</th><th>拒绝回答</th><th>数据</th><th>注册 / 最近登录</th><th>操作</th></tr></thead>
        <tbody>${rows || `<tr><td colspan="7" class="muted" style="padding:12px 8px">暂无用户</td></tr>`}</tbody>
      </table></div>
      <div class="tiny muted" style="margin-top:8px">共 ${adminUserTotal} 个账号 · 初始管理员可通过 .env 的 ADMIN_EMAIL / ADMIN_PASSWORD 配置</div>
    </section>`;
  }

  function videosCardHtml() {
    const STATUS_LABEL = { ready: "已完成", processing: "处理中", queued: "排队中", failed: "失败" };
    const rows = adminVideos.map((v) => {
      const owner = v.owner || null;
      const ownerLabel = (v.is_demo || v.owner_user_id == null)
        ? "演示课"
        : (owner ? (owner.nickname || owner.email || owner.phone || `#${owner.id}`) : `#${v.owner_user_id}`);
      const visible = !!(v.is_shared && v.shared_approved);
      const pending = !!(v.is_shared && !v.shared_approved);
      const tag = v.is_demo
        ? `<span class="badge ok">演示课 · 全员可见</span>`
        : visible
          ? `<span class="badge ok">对所有用户可见</span>`
          : pending
            ? `<span class="badge processing">用户已勾选共享 · 待审核</span>`
            : `<span class="badge basic">仅上传者可见</span>`;
      const action = v.is_demo
        ? `<span class="tiny muted">—</span>`
        : `<button class="btn ${visible ? "ghost" : "soft"} sm" data-video-action="toggle-visible" data-vid="${esc(v.id)}" data-next="${visible ? "0" : "1"}" type="button">${visible ? "隐藏（取消共享）" : "设为所有人可见"}</button>`;
      return `<tr data-vid="${esc(v.id)}">
        <td style="padding:8px"><strong>${esc(v.title || "未命名")}</strong><div class="tiny muted">${esc(v.id)} · ${STATUS_LABEL[v.status] || v.status || "—"} · ${v.sentences_count || 0} 句</div></td>
        <td class="small">${esc(ownerLabel)}${owner && owner.role === "admin" ? ` <span class="badge cet6">管理员</span>` : ""}</td>
        <td>${tag}</td>
        <td>${action}</td>
      </tr>`;
    }).join("");
    const sharedCount = adminVideos.filter((v) => v.is_shared && v.shared_approved && !v.is_demo).length;
    const pendingCount = adminVideos.filter((v) => v.is_shared && !v.shared_approved && !v.is_demo).length;
    return `<section class="admin-card" style="margin-top:18px" id="adminVideosCard">
      <div class="admin-card-head">
        <div><h2>${icon("film")} 视频共享管理</h2><p>管理员可以看到所有人的上传视频。用户上传时勾选「共享给其他用户」后会进入待审核；点击「设为所有人可见」后，这节课程会出现在所有用户的视频库中（学习进度、单词本仍各自独立）。</p></div>
      </div>
      <div class="tiny muted" style="margin-bottom:8px">共 ${adminVideos.length} 节课程 · 已共享 ${sharedCount} 节 · 待审核 ${pendingCount} 节</div>
      <div style="overflow:auto"><table class="admin-table" style="width:100%;border-collapse:collapse;font-size:12.5px">
        <thead><tr style="text-align:left;color:var(--muted)"><th style="padding:6px 8px">课程</th><th>上传者</th><th>可见范围</th><th>操作</th></tr></thead>
        <tbody>${rows || `<tr><td colspan="4" class="muted" style="padding:12px 8px">暂无视频</td></tr>`}</tbody>
      </table></div>
    </section>`;
  }

  async function loadAdminUsers(q) {
    try {
      const [ov, us] = await Promise.all([
        get("/admin/overview"),
        get(`/admin/users?limit=200${q ? `&q=${encodeURIComponent(q)}` : ""}`),
      ]);
      adminOverview = ov;
      adminUsers = us.items || [];
      adminUserTotal = us.total || adminUsers.length;
      adminUserQuery = q || "";
      render();
    } catch (err) { toast(err.message || "加载用户失败", "err"); }
  }

  const COV_LABELS = { complete: "齐全（美音+英音都有）", missing_uk: "缺英音（只有美音）", missing_us: "缺美音（只有英音）", missing_both: "英美都缺" };

  function covListHtml() {
    if (!covKey) return `<div class="small muted" style="margin-top:10px">点击上方按钮查看对应单词列表；完整清单与 CSV 也保存在 <code>data/reports/audio_coverage.json</code> 与 <code>data/reports/audio_missing_words.csv</code>。</div>`;
    if (covLoading) return `<div class="small muted" style="margin-top:10px"><span class="spinner" style="width:14px;height:14px;display:inline-block;vertical-align:-2px"></span> 正在加载单词列表…</div>`;
    if (!covWords) return "";
    const q = covFilter.trim().toLowerCase();
    const matched = q ? covWords.filter((w) => w.word.toLowerCase().includes(q)) : covWords;
    const shown = matched.slice(0, 300);
    const more = matched.length > shown.length ? `（仅显示前 ${shown.length} 个，可用搜索缩小范围）` : "";
    return `<div class="cov-list-head"><strong>${esc(COV_LABELS[covKey] || covKey)}</strong> · 共 ${covWords.length} 个${q ? ` · 匹配「${esc(q)}」${matched.length} 个` : ""}${more}</div>
      <input id="covSearch" class="input cov-search" type="search" placeholder="搜索单词…" value="${esc(covFilter)}" />
      <div class="cov-words">${shown.length ? shown.map((w) => `<span class="cov-word"><b>${esc(w.word)}</b><i>${esc(w.level_label || "")}</i></span>`).join("") : `<span class="small muted">没有匹配的单词</span>`}</div>`;
  }
  function bindCovBox() {
    const inp = view.querySelector("#covSearch");
    if (!inp) return;
    inp.addEventListener("input", () => {
      covFilter = inp.value;
      const pos = inp.selectionStart;
      const box = view.querySelector("#covListBox");
      if (box) { box.innerHTML = covListHtml(); bindCovBox(); }
      const next = view.querySelector("#covSearch");
      if (next) { next.focus(); try { next.setSelectionRange(pos, pos); } catch (e) { /* noop */ } }
    });
  }
  function refreshCovBox() {
    const box = view.querySelector("#covListBox");
    if (!box) return;
    box.innerHTML = covListHtml();
    bindCovBox();
  }
  async function loadCovList(key) {
    covKey = key; covWords = null; covFilter = ""; covLoading = true; refreshCovBox();
    try {
      const resp = await get(`/audio/coverage?list=${encodeURIComponent(key)}`);
      covWords = resp.words || [];
    } catch (err) {
      covWords = [];
      toast(err.message || "加载单词列表失败", "err");
    }
    covLoading = false;
    refreshCovBox();
  }

  const PRELOAD_LABELS = { idle: "尚未开始", running: "正在预下载", completed: "已完成", stopped: "已停止", failed: "失败" };

  function fmtClock(iso) {
    if (!iso) return "";
    try {
      const d = new Date(iso);
      return `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}:${String(d.getSeconds()).padStart(2, "0")}`;
    } catch (e) { return ""; }
  }
  function preloadKey(st) {
    if (!st) return "none";
    return [st.status || "", st.done_words || 0, st.total_words || 0, st.current_level || "", st.updated_at || ""].join("|");
  }
  function preloadHtml() {
    const st = preload;
    if (!st || !st.status || st.status === "idle" || !st.total_words) {
      return `<div class="preload-box">
        <div class="preload-head"><strong>${icon("volume")} 按等级预下载缺失语音</strong><span class="badge">尚未开始</span></div>
        <p class="small muted">按 初中 → 高中 → 四级 → 六级 → 专四 → 专八 → 进阶 → 未分级 的顺序，逐批下载缺失的美音 + 英音（每个词两个音频，已存在的自动跳过）。任务在后台独立进程运行，可关闭页面；中断后再次点击会从剩余缺失的词继续。</p>
        <button type="button" class="btn sm" id="startPreloadBtn">${icon("download")} 开始按等级预下载</button>
      </div>`;
    }
    const total = st.total_words || 0;
    const pct = total ? Math.round(((st.done_words || 0) / total) * 100) : 0;
    const running = st.status === "running";
    const badgeCls = running ? "status-processing" : st.status === "completed" ? "ok" : "status-failed";
    const levelsHtml = (st.levels || []).map((lv) => {
      const lp = lv.total ? Math.round(((lv.done || 0) / lv.total) * 100) : 0;
      const bad = (lv.partial || 0) + (lv.failed || 0);
      return `<div class="preload-level ${esc(lv.status || "pending")}">
        <span class="pl-name">${esc(lv.label)}</span>
        <span class="pl-bar"><i style="width:${lp}%"></i></span>
        <span class="pl-num">${lv.done || 0}/${lv.total}${bad ? ` · 未补齐 ${bad}` : ""}</span>
      </div>`;
    }).join("");
    const after = st.after ? `<div class="small muted" style="margin-top:6px">完成后扫描：齐全 ${st.after.complete} · 缺英音 ${st.after.missing_uk} · 缺美音 ${st.after.missing_us} · 都缺 ${st.after.missing_both}</div>` : "";
    const bad = (st.partial_words || 0) + (st.failed_words || 0);
    const failedNote = bad ? `<div class="small muted" style="margin-top:4px">未补齐：${st.partial_words || 0} 个只缺一个口音、${st.failed_words || 0} 个两个都缺${st.failed_report ? `；失败清单：<code>${esc(st.failed_report)}</code>` : ""}</div>` : "";
    const meta = [st.started_at ? `开始 ${fmtClock(st.started_at)}` : "", st.elapsed_seconds ? `用时 ${Math.round(st.elapsed_seconds)} 秒` : "", st.updated_at ? `更新 ${fmtClock(st.updated_at)}` : ""].filter(Boolean).join(" · ");
    const btn = running
      ? `<button type="button" class="btn sm" id="startPreloadBtn" disabled><span class="spinner light" style="width:11px;height:11px"></span> 预下载中…</button>`
      : `<button type="button" class="btn sm" id="startPreloadBtn">${icon("download")} ${st.status === "completed" ? "扫描并继续补齐" : "继续预下载"}</button>`;
    return `<div class="preload-box">
      <div class="preload-head"><strong>${icon("volume")} 按等级预下载缺失语音</strong><span class="badge ${badgeCls}">${PRELOAD_LABELS[st.status] || esc(st.status)}</span><span class="small muted">${meta}</span></div>
      <div class="preload-overall">
        <span class="pl-bar big"><i style="width:${pct}%"></i></span>
        <strong>${st.done_words || 0} / ${total}（${pct}%）</strong>
        ${st.current_level_label ? `<span class="small muted">当前：${esc(st.current_level_label)}</span>` : ""}
        <span class="small muted">成功 ${st.ok_words || 0} · 只缺一口音 ${st.partial_words || 0} · 失败 ${st.failed_words || 0}</span>
      </div>
      <div class="preload-levels">${levelsHtml}</div>
      ${after}${failedNote}
      <div class="row wrap" style="margin-top:8px">${btn}<span class="small muted">后台独立进程运行（并发 ${st.workers || 16}），关闭页面不影响进度</span></div>
    </div>`;
  }
  function coverageCardHtml() {
    if (!coverage || !coverage.summary) return "";
    const cov = coverage.summary;
    return `
      <section class="admin-card audio-coverage-card" id="audioCoverageCard">
        <div class="admin-card-head"><div><h2>本地语音覆盖 · 全部 ${cov.total_words} 个单词</h2><p>扫描离线词库的每个单词在本地是否已有美音 / 英音音频（只看本地文件，不联网）。某个口音缺失时，界面上对应喇叭会变灰划掉。</p></div></div>
        <div class="cov-stats">
          <div><strong>${cov.complete}</strong><span>齐全 · 美音 + 英音</span></div>
          <div class="warn"><strong>${cov.missing_uk}</strong><span>缺英音 · 只有美音</span></div>
          <div class="warn"><strong>${cov.missing_us}</strong><span>缺美音 · 只有英音</span></div>
          <div class="bad"><strong>${cov.missing_both}</strong><span>美音英音都缺</span></div>
          <div><strong>${cov.audio_files}</strong><span>本地音频文件总数</span></div>
        </div>
        <div class="cov-levels">${Object.entries(coverage.by_level || {}).map(([tag, it]) => `<span class="cov-level"><b>${esc(it.label)}</b> 共 ${it.total} · 齐 ${it.complete} · 缺英 ${it.missing_uk} · 缺美 ${it.missing_us} · 都缺 ${it.missing_both}</span>`).join("")}</div>
        <div class="row wrap cov-actions">
          <button type="button" class="btn ghost sm" data-cov-list="missing_uk">缺英音 ${cov.missing_uk}</button>
          <button type="button" class="btn ghost sm" data-cov-list="missing_us">缺美音 ${cov.missing_us}</button>
          <button type="button" class="btn ghost sm" data-cov-list="missing_both">都缺 ${cov.missing_both}</button>
          <button type="button" class="btn ghost sm" data-cov-list="complete">齐全 ${cov.complete}</button>
        </div>
        <div id="preloadBox">${preloadHtml()}</div>
        <div id="covListBox">${covListHtml()}</div>
      </section>`;
  }
  function bindPreloadBtn() {
    view.querySelector("#startPreloadBtn")?.addEventListener("click", startPreload);
  }
  function bindCoverageCard() {
    view.querySelectorAll("[data-cov-list]").forEach((btn) => btn.addEventListener("click", () => loadCovList(btn.dataset.covList)));
    bindCovBox();
    bindPreloadBtn();
  }
  function refreshCoverageCard() {
    const el = view.querySelector("#audioCoverageCard");
    if (!el) return;
    const tmp = document.createElement("div");
    tmp.innerHTML = coverageCardHtml();
    const next = tmp.firstElementChild;
    if (next) el.replaceWith(next);
    bindCoverageCard();
    preloadRenderedKey = preloadKey(preload);
  }
  function refreshPreloadBox() {
    const box = view.querySelector("#preloadBox");
    if (box) box.innerHTML = preloadHtml();
    bindPreloadBtn();
    preloadRenderedKey = preloadKey(preload);
  }
  async function startPreload() {
    const btn = view.querySelector("#startPreloadBtn");
    if (btn) { btn.disabled = true; btn.innerHTML = `<span class="spinner light" style="width:11px;height:11px"></span> 启动中…`; }
    try {
      await post("/audio/preload/start", {});
      toast("已开始按等级预下载缺失语音");
      await pollPreload(true);
      ensurePreloadPolling();
    } catch (err) {
      toast(err.message || "启动预下载失败", "err");
      refreshPreloadBox();
    }
  }
  async function pollPreload(force = false) {
    let next = null;
    try { next = await get("/audio/preload/status"); } catch (e) { return; }
    const prev = preload;
    preload = next;
    const key = preloadKey(next);
    const finished = !!(prev && prev.status === "running" && next && next.status !== "running");
    if (finished) {
      try { coverage = await get("/audio/coverage"); } catch (e) { /* noop */ }
      refreshCoverageCard();
      if (next.status === "completed") {
        const bad = (next.partial_words || 0) + (next.failed_words || 0);
        toast(`语音预下载完成：成功 ${next.ok_words || 0} 个${bad ? `，未补齐 ${bad} 个` : ""}`);
      }
    } else if (force || key !== preloadRenderedKey) {
      refreshPreloadBox();
    }
  }
  function ensurePreloadPolling() {
    if (preloadTimer) return;
    if (!preload || preload.status !== "running") return;
    preloadTimer = setInterval(async () => {
      await pollPreload();
      if (!preload || preload.status !== "running") {
        if (preloadTimer) { clearInterval(preloadTimer); preloadTimer = null; }
      }
    }, 2000);
  }

  function currentModel() {
    const input = view.querySelector("#aiModelInput");
    const select = view.querySelector("#aiModelSelect");
    return (input && input.value.trim()) || (select && select.value) || cfg.model || "";
  }

  function applyConfig(nextCfg, nextModels) {
    if (nextCfg) cfg = nextCfg;
    if (nextModels) models = nextModels;
    render();
  }

  function render() {
    const chatModels = models.chat_models || [];
    const current = cfg.model || "";
    const options = [...chatModels];
    if (current && !options.includes(current)) options.unshift(current);
    const optionHtml = options.map((id) => `<option value="${esc(id)}" ${id === current ? "selected" : ""}>${esc(id)}${id === "qwen3.8-flash" ? "（推荐 · 快且稳）" : ""}</option>`).join("");
    const quick = ["qwen3.8-flash", "qwen3.8-max", "qwen3.7-plus", "deepseek-v4.1-flash", ...chatModels.filter((m) => !["qwen3.8-flash", "qwen3.8-max", "qwen3.7-plus", "deepseek-v4.1-flash"].includes(m))].slice(0, 10);
    const covHtml = coverageCardHtml();
    view.innerHTML = `<div class="page-enter admin-page">
      <div class="page-head">
        <div>
          <span class="eyebrow">${icon("sliders")} 管理端 · CONSOLE</span>
          <h1>AI 模型与接口</h1>
          <p>字幕翻译、复述点评、短语用法和单词扩展页共用同一套 OpenAI 兼容接口。在这里切换模型或填写新的 Base URL / Key，保存后立即生效，无需重启服务。</p>
        </div>
        <div class="row wrap">${statusBadge(cfg)}<span class="badge">${icon("zap")} ${esc(cfg.model || "未选择模型")}</span></div>
      </div>

      <div class="admin-grid">
        <section class="admin-card">
          <div class="admin-card-head">
            <div><h2>模型与接口配置</h2><p>支持阿里云 Token Plan（千问 / DeepSeek / GLM）以及任意 OpenAI 兼容服务。</p></div>
          </div>

          <div class="admin-form">
            <label class="admin-switch-row" for="aiEnabled">
              <span><strong>启用 AI 能力</strong><small>关闭后所有 AI 调用暂停，继续走离线兜底；模型与密钥配置会保留。</small></span>
              <span class="switch"><input type="checkbox" id="aiEnabled" ${cfg.enabled ? "checked" : ""} /><i></i></span>
            </label>

            <div class="admin-field">
              <div class="field-label"><span>模型</span><span class="tiny muted" id="modelSource">${esc(maskSource(models.source))}</span></div>
              <div class="admin-model-row">
                <select id="aiModelSelect" class="field">${optionHtml}</select>
                <button class="btn soft sm" type="button" id="refreshModelsBtn">${icon("refresh")} 刷新模型列表</button>
              </div>
              <input id="aiModelInput" class="field" type="text" value="${esc(current)}" placeholder="也可以手动输入模型 ID，例如 qwen3.8-flash" autocomplete="off" spellcheck="false" />
              <div class="admin-model-chips">${quick.map((id) => `<button type="button" class="chip ${id === current ? "active" : ""}" data-pick-model="${esc(id)}">${esc(id)}</button>`).join("")}</div>
            </div>

            <div class="admin-field">
              <label class="field-label" for="aiBaseUrl"><span>Base URL</span><small>OpenAI 兼容地址，通常以 /v1 结尾</small></label>
              <input id="aiBaseUrl" class="field mono" type="text" value="${esc(cfg.base_url || "")}" placeholder="https://token-plan.cn-beijing.maas.aliyuncs.com/compatible-mode/v1" autocomplete="off" spellcheck="false" />
            </div>

            <div class="admin-field">
              <label class="field-label" for="aiApiKey"><span>API Key</span><small>${cfg.api_key_set ? `已保存：${esc(cfg.api_key_masked || "")}` : "尚未配置"}</small></label>
              <div class="admin-key-row">
                <input id="aiApiKey" class="field mono" type="password" value="" placeholder="${cfg.api_key_set ? "留空表示保持现有 Key 不变" : "sk-..."}" autocomplete="new-password" spellcheck="false" />
                <button type="button" class="btn ghost sm" id="toggleKeyBtn" title="显示 / 隐藏">${icon("eye")}</button>
              </div>
              <div class="tiny muted">Key 只保存在本机 <code>data/ai_config.json</code>（权限 600），页面和接口只显示掩码。</div>
            </div>

            <div class="admin-actions">
              <button class="btn" type="button" id="saveAiBtn" ${saving ? "disabled" : ""}>${saving ? "保存中…" : `${icon("check")} 保存并应用`}</button>
              <button class="btn outline" type="button" id="testAiBtn" ${testing ? "disabled" : ""}>${testing ? "测试中…" : `${icon("zap")} 测试连接`}</button>
              <span class="tiny muted" id="aiActionHint"></span>
            </div>

            <div id="aiTestResult" class="admin-test-box ${testResult ? toneClass(testResult.ok) : "hidden"}">
              ${testResult ? `<strong>${testResult.ok ? `${icon("check")} 连接成功` : `${icon("alert")} 连接失败`}</strong>
                <span>${testResult.ok ? `模型 <code>${esc(testResult.model)}</code> · ${testResult.latency_ms} ms · 返回「${esc(testResult.reply || "")}」` : esc(testResult.error || "未知错误")}${!testResult.ok && testResult.latency_ms ? ` · ${testResult.latency_ms} ms` : ""}</span>` : ""}
            </div>
          </div>
        </section>

        <aside class="admin-side">
          <section class="admin-card">
            <div class="admin-card-head"><div><h2>当前状态</h2><p>保存后立即作用于全应用。</p></div></div>
            <dl class="admin-facts">
              <div><dt>状态</dt><dd>${statusBadge(cfg)}</dd></div>
              <div><dt>当前模型</dt><dd><code>${esc(cfg.model || "—")}</code></dd></div>
              <div><dt>Base URL</dt><dd class="mono small">${esc(cfg.base_url || "—")}</dd></div>
              <div><dt>API Key</dt><dd class="small">${cfg.api_key_set ? esc(cfg.api_key_masked || "已保存") : "未配置"}</dd></div>
              <div><dt>配置文件</dt><dd class="mono tiny">${esc(cfg.config_file || "data/ai_config.json")}</dd></div>
            </dl>
          </section>

          <section class="admin-card">
            <div class="admin-card-head"><div><h2>启用 AI 的功能</h2><p>失败时自动回退离线方案，不阻塞使用。</p></div></div>
            <ul class="admin-features">
              ${(cfg.features || []).map((f) => `<li><span class="feat-dot ${f.on ? "on" : ""}"></span><div><strong>${esc(f.name)}</strong><small>${esc(f.desc)}</small></div></li>`).join("")}
            </ul>
          </section>

          <section class="admin-card admin-tip-card">
            <strong>${icon("sparkles")} 小提示</strong>
            <p>推荐 <code>qwen3.8-flash</code>：中文词典内容生成质量好、速度快。生成一条完整的单词扩展页（约 1200 字）通常需要 8–12 秒，结果会缓存在本地，同一词第二次打开是瞬时的。</p>
          </section>
        </aside>
      </div>
      ${covHtml}
      ${videosCardHtml()}
      ${usersCardHtml()}
    </div>`;
    hydrate(view);
    bind();
  }

  function showTest(result) {
    testResult = result;
    const box = view.querySelector("#aiTestResult");
    if (!box) return;
    box.classList.remove("hidden", "ok", "err");
    box.classList.add(toneClass(result.ok));
    box.innerHTML = result.ok
      ? `<strong>${icon("check")} 连接成功</strong><span>模型 <code>${esc(result.model)}</code> · ${result.latency_ms} ms · 返回「${esc(result.reply || "")}」</span>`
      : `<strong>${icon("alert")} 连接失败</strong><span>${esc(result.error || "未知错误")}${result.latency_ms ? ` · ${result.latency_ms} ms` : ""}</span>`;
  }

  async function refreshModels() {
    const btn = view.querySelector("#refreshModelsBtn");
    if (btn) { btn.disabled = true; btn.innerHTML = `${icon("refresh")} 获取中…`; }
    try {
      const fresh = await get("/system/ai/models?refresh=1");
      models = fresh;
      const cur = currentModel();
      const chatModels = fresh.chat_models || [];
      if (cur && !chatModels.includes(cur)) {
        // Preserve custom model input.
      }
      render();
      const input = view.querySelector("#aiModelInput");
      if (input) input.value = cur || input.value;
      const badge = view.querySelector("#modelSource");
      if (badge) badge.textContent = maskSource(fresh.source);
      toast(`已更新模型列表（${(fresh.chat_models || []).length} 个对话模型）`);
    } catch (err) {
      toast(err.message || "刷新模型列表失败", "err");
      if (btn) { btn.disabled = false; btn.innerHTML = `${icon("refresh")} 刷新模型列表`; }
    }
  }

  async function testConnection() {
    testing = true;
    const btn = view.querySelector("#testAiBtn");
    if (btn) { btn.disabled = true; btn.innerHTML = `${icon("zap")} 测试中…`; }
    try {
      const body = {
        base_url: view.querySelector("#aiBaseUrl")?.value.trim() || "",
        model: currentModel(),
      };
      const key = view.querySelector("#aiApiKey")?.value.trim() || "";
      if (key) body.api_key = key;
      const result = await post("/system/ai/test", body, { timeout: 45000 });
      showTest(result);
      toast(result.ok ? `连接成功 · ${result.latency_ms} ms` : "连接失败，请查看错误信息", result.ok ? "ok" : "err");
    } catch (err) {
      showTest({ ok: false, error: err.message || "测试请求失败", latency_ms: 0 });
    } finally {
      testing = false;
      const b = view.querySelector("#testAiBtn");
      if (b) { b.disabled = false; b.innerHTML = `${icon("zap")} 测试连接`; }
    }
  }

  async function saveConfig() {
    saving = true;
    const btn = view.querySelector("#saveAiBtn");
    if (btn) { btn.disabled = true; btn.innerHTML = "保存中…"; }
    try {
      const body = {
        base_url: view.querySelector("#aiBaseUrl")?.value.trim() || "",
        model: currentModel(),
        enabled: !!view.querySelector("#aiEnabled")?.checked,
      };
      const key = view.querySelector("#aiApiKey")?.value.trim() || "";
      if (key) body.api_key = key;
      const resp = await put("/system/ai/config", body);
      cfg = resp.config;
      saving = false;
      render();
      ctx.refreshStats();
      toast(`已保存并应用：${cfg.model || "AI 已关闭"}${cfg.enabled ? "" : "（AI 已暂停）"}`);
    } catch (err) {
      saving = false;
      if (btn) { btn.disabled = false; btn.innerHTML = `${icon("check")} 保存并应用`; }
      toast(err.message || "保存失败", "err");
    }
  }

  function bind() {
    bindCoverageCard();
    const videosCard = view.querySelector("#adminVideosCard");
    if (videosCard) {
      videosCard.addEventListener("click", async (e) => {
        const btn = e.target.closest("[data-video-action]");
        if (!btn || btn.dataset.videoAction !== "toggle-visible") return;
        const visible = btn.dataset.next === "1";
        btn.disabled = true;
        try {
          await patch(`/admin/videos/${btn.dataset.vid}/visibility`, { visible });
          const fresh = await get("/admin/videos?limit=200");
          adminVideos = fresh.items || [];
          toast(visible ? "已设为对所有用户可见" : "已隐藏：仅上传者和管理员可见");
          render();
        } catch (err) { toast(err.message || "操作失败", "err"); btn.disabled = false; }
      });
    }
    const usersCard = view.querySelector("#adminUsersCard");
    if (usersCard) {
      const doSearch = () => loadAdminUsers((view.querySelector("#adminUserSearch")?.value || "").trim());
      view.querySelector("#adminUserSearchBtn")?.addEventListener("click", doSearch);
      view.querySelector("#adminUserSearch")?.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); doSearch(); } });
      usersCard.addEventListener("click", async (e) => {
        const btn = e.target.closest("[data-user-action]");
        if (!btn) return;
        const uid = btn.dataset.uid;
        const action = btn.dataset.userAction;
        try {
          if (action === "toggle-role") {
            await patch(`/admin/users/${uid}`, { role: btn.dataset.role });
            toast("角色已更新");
          } else if (action === "toggle-status") {
            await patch(`/admin/users/${uid}`, { status: btn.dataset.status });
            toast(btn.dataset.status === "active" ? "账号已启用" : "账号已停用");
          } else if (action === "toggle-refuse") {
            const next = btn.dataset.refuse === "1";
            await patch(`/admin/users/${uid}`, { refuse_non_english: next });
            toast(next ? "已开启「拒绝回答」：该用户 AI 只回答英语学习相关的问题" : "已关闭「拒绝回答」");
          } else if (action === "reset-pwd") {
            const pwd = window.prompt("请输入新密码（至少 6 位）", "");
            if (!pwd) return;
            if (pwd.length < 6) { toast("密码至少需要 6 位", "err"); return; }
            await post(`/admin/users/${uid}/reset-password`, { new_password: pwd });
            toast("密码已重置，该用户需重新登录");
          } else if (action === "delete") {
            const ok = await confirmDialog({
              title: "删除用户？",
              message: `将删除「${btn.dataset.name || "#" + uid}」及其单词本、精听记录、上传课程与录音，且不可恢复。`,
              confirmText: "删除用户", danger: true,
            });
            if (!ok) return;
            await del(`/admin/users/${uid}`);
            toast("用户已删除");
          }
          await loadAdminUsers(adminUserQuery);
        } catch (err) { toast(err.message || "操作失败", "err"); }
      });
    }
    preloadRenderedKey = preloadKey(preload);
    ensurePreloadPolling();
    view.querySelector("#refreshModelsBtn")?.addEventListener("click", refreshModels);
    view.querySelector("#testAiBtn")?.addEventListener("click", testConnection);
    view.querySelector("#saveAiBtn")?.addEventListener("click", saveConfig);
    view.querySelector("#toggleKeyBtn")?.addEventListener("click", () => {
      const input = view.querySelector("#aiApiKey");
      if (!input) return;
      input.type = input.type === "password" ? "text" : "password";
    });
    const select = view.querySelector("#aiModelSelect");
    const input = view.querySelector("#aiModelInput");
    select?.addEventListener("change", () => {
      if (input) input.value = select.value;
      view.querySelectorAll("[data-pick-model]").forEach((b) => b.classList.toggle("active", b.dataset.pickModel === select.value));
    });
    input?.addEventListener("input", () => {
      const val = input.value.trim();
      if (select && [...select.options].some((o) => o.value === val)) select.value = val;
      view.querySelectorAll("[data-pick-model]").forEach((b) => b.classList.toggle("active", b.dataset.pickModel === val));
    });
    view.querySelectorAll("[data-pick-model]").forEach((chip) => {
      chip.addEventListener("click", () => {
        const id = chip.dataset.pickModel;
        if (input) input.value = id;
        if (select) {
          if (![...select.options].some((o) => o.value === id)) {
            select.add(new Option(id, id));
          }
          select.value = id;
        }
        view.querySelectorAll("[data-pick-model]").forEach((b) => b.classList.toggle("active", b === chip));
      });
    });
  }

  render();
}
