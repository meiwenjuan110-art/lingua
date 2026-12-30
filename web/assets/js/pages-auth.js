// Login / register / account pages (email & phone + password, WeChat mini-program login entry).
import { get, post, patch, setToken } from "./api.js";
import { icon, esc, toast } from "./ui.js";

function hydrate(root) {
  root.querySelectorAll("[data-ico]").forEach((el) => {
    if (el.dataset.icoDone) return;
    el.innerHTML = icon(el.dataset.ico);
    el.dataset.icoDone = "1";
  });
}

function brandPanelHtml() {
  return `<div class="auth-brand">
    <a class="brand" href="#/home">
      <span class="brand-mark"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 13v-2M8 16V8M12 19V5M16 15V9M20 13v-2"/></svg></span>
      <span><span class="brand-name">LINGUA</span><span class="brand-sub">精听工坊 · LISTEN LAB</span></span>
    </a>
    <div class="auth-brand-copy">
      <span class="eyebrow light">${icon("headphones")} LISTEN · SHADOW · SPEAK</span>
      <h1>把字幕关掉，<br/>让耳朵先醒过来。</h1>
      <p>看视频、练听力、记单词、做复述——登录后你的课程、单词本和精听进度会单独保存，换设备也能继续。</p>
    </div>
    <ul class="auth-points">
      <li>${icon("check")} 邮箱 / 手机号 + 密码登录</li>
      <li>${icon("check")} 微信小程序一键登录</li>
      <li>${icon("check")} 每位用户独立单词本、课程与学习记录</li>
    </ul>
  </div>`;
}

function finishLogin(ctx, resp, redirect) {
  if (resp && resp.token) setToken(resp.token);
  if (ctx.setUser) ctx.setUser(resp.user);
  toast(`欢迎，${resp.user?.nickname || "学习者"}`);
  const target = redirect && redirect.startsWith("#/") ? redirect : "#/home";
  ctx.navigate(target);
}

function wechatLogin(ctx) {
  const wxApi = window.wx;
  if (wxApi && typeof wxApi.login === "function") {
    wxApi.login({
      success: async (res) => {
        if (!res.code) { toast("微信登录未获取到 code", "err"); return; }
        try {
          const resp = await post("/auth/wechat/login", { code: res.code }, { auth: false });
          finishLogin(ctx, resp, "#/home");
        } catch (err) { toast(err.message || "微信登录失败", "err"); }
      },
      fail: () => toast("微信登录失败，请重试", "err"),
    });
    return;
  }
  toast("微信登录请在微信小程序内使用（后端接口已就绪，需配置 WECHAT_APP_ID / WECHAT_APP_SECRET）；当前浏览器可用邮箱或手机号登录", "ok", 4600);
}

export async function renderLogin(view, ctx, query = {}) {
  document.title = "登录 · LINGUA 精听工坊";
  let mode = "email"; // email | phone
  let busy = false;
  let error = "";
  const redirect = query.redirect || "";

  function paint() {
    const isPhone = mode === "phone";
    view.innerHTML = `<div class="auth-page">
      ${brandPanelHtml()}
      <div class="auth-card">
        <div class="auth-card-head">
          <span class="eyebrow">WELCOME BACK</span>
          <h2>登录 LINGUA</h2>
          <p>使用邮箱或手机号登录，继续你的精听课程。</p>
        </div>
        <div class="auth-tabs" role="tablist">
          <button type="button" class="${!isPhone ? "active" : ""}" data-auth-tab="email">${icon("message")} 邮箱登录</button>
          <button type="button" class="${isPhone ? "active" : ""}" data-auth-tab="phone">${icon("headphones")} 手机号登录</button>
        </div>
        ${error ? `<div class="error-box" style="margin-bottom:12px">${icon("alert")}<div>${esc(error)}</div></div>` : ""}
        <form id="loginForm" class="auth-form" autocomplete="on">
          <label class="form-label" for="loginAccount">${isPhone ? "手机号" : "邮箱"}</label>
          <input class="field" id="loginAccount" name="username" type="${isPhone ? "tel" : "email"}" inputmode="${isPhone ? "tel" : "email"}"
            placeholder="${isPhone ? "例如 13800138000" : "name@example.com"}" autocomplete="username" value="${esc(localStorage.getItem("lingua_last_account") || "")}" />
          <label class="form-label" for="loginPassword">密码</label>
          <input class="field" id="loginPassword" name="password" type="password" placeholder="请输入密码" autocomplete="current-password" />
          <button class="btn lg block" type="submit" id="loginSubmit" ${busy ? "disabled" : ""}>${busy ? '<span class="spinner light"></span> 登录中…' : `${icon("arrowRight")} 登录`}</button>
        </form>
        <div class="auth-or"><span>或</span></div>
        <button class="btn wechat block" type="button" id="wechatLoginBtn">${icon("message")} 微信登录</button>
        <div class="auth-foot">
          还没有账号？<a class="link" href="#/register${redirect ? `?redirect=${encodeURIComponent(redirect)}` : ""}">立即注册</a>
        </div>
      </div>
    </div>`;
    hydrate(view);
    view.querySelectorAll("[data-auth-tab]").forEach((btn) => btn.addEventListener("click", () => {
      mode = btn.dataset.authTab === "phone" ? "phone" : "email";
      error = "";
      paint();
    }));
    view.querySelector("#wechatLoginBtn")?.addEventListener("click", () => wechatLogin(ctx));
    view.querySelector("#loginForm")?.addEventListener("submit", async (e) => {
      e.preventDefault();
      if (busy) return;
      const identifier = (view.querySelector("#loginAccount")?.value || "").trim();
      const password = view.querySelector("#loginPassword")?.value || "";
      if (!identifier) { error = mode === "phone" ? "请输入手机号" : "请输入邮箱"; paint(); return; }
      if (!password) { error = "请输入密码"; paint(); return; }
      busy = true; error = ""; paint();
      try {
        const resp = await post("/auth/login", { identifier, password }, { auth: false });
        try { localStorage.setItem("lingua_last_account", identifier); } catch (err2) { /* noop */ }
        busy = false;
        finishLogin(ctx, resp, redirect);
      } catch (err) {
        busy = false; error = err.message || "登录失败"; paint();
      }
    });
  }
  paint();
}

export async function renderRegister(view, ctx, query = {}) {
  document.title = "注册 · LINGUA 精听工坊";
  let mode = "email"; // email | phone
  let busy = false;
  let error = "";
  const redirect = query.redirect || "";

  function paint() {
    const isPhone = mode === "phone";
    view.innerHTML = `<div class="auth-page">
      ${brandPanelHtml()}
      <div class="auth-card">
        <div class="auth-card-head">
          <span class="eyebrow">CREATE ACCOUNT</span>
          <h2>注册新账号</h2>
          <p>注册后自动创建个人空间：上传的课程、单词本和精听进度互相隔离。</p>
        </div>
        <div class="auth-tabs" role="tablist">
          <button type="button" class="${!isPhone ? "active" : ""}" data-auth-tab="email">${icon("message")} 邮箱注册</button>
          <button type="button" class="${isPhone ? "active" : ""}" data-auth-tab="phone">${icon("headphones")} 手机号注册</button>
        </div>
        ${error ? `<div class="error-box" style="margin-bottom:12px">${icon("alert")}<div>${esc(error)}</div></div>` : ""}
        <form id="registerForm" class="auth-form" autocomplete="on">
          <label class="form-label" for="regAccount">${isPhone ? "手机号" : "邮箱"}</label>
          <input class="field" id="regAccount" name="username" type="${isPhone ? "tel" : "email"}" inputmode="${isPhone ? "tel" : "email"}"
            placeholder="${isPhone ? "例如 13800138000" : "name@example.com"}" autocomplete="username" />
          <label class="form-label" for="regNickname">昵称（可选）</label>
          <input class="field" id="regNickname" type="text" maxlength="40" placeholder="展示在个人空间和后台" autocomplete="nickname" />
          <label class="form-label" for="regPassword">密码（至少 6 位）</label>
          <input class="field" id="regPassword" name="new-password" type="password" placeholder="设置登录密码" autocomplete="new-password" />
          <label class="form-label" for="regPassword2">确认密码</label>
          <input class="field" id="regPassword2" type="password" placeholder="再次输入密码" autocomplete="new-password" />
          <button class="btn lg block" type="submit" id="registerSubmit" ${busy ? "disabled" : ""}>${busy ? '<span class="spinner light"></span> 注册中…' : `${icon("sparkles")} 注册并登录`}</button>
        </form>
        <div class="auth-foot">已有账号？<a class="link" href="#/login${redirect ? `?redirect=${encodeURIComponent(redirect)}` : ""}">返回登录</a></div>
      </div>
    </div>`;
    hydrate(view);
    view.querySelectorAll("[data-auth-tab]").forEach((btn) => btn.addEventListener("click", () => {
      mode = btn.dataset.authTab === "phone" ? "phone" : "email";
      error = ""; paint();
    }));
    view.querySelector("#registerForm")?.addEventListener("submit", async (e) => {
      e.preventDefault();
      if (busy) return;
      const account = (view.querySelector("#regAccount")?.value || "").trim();
      const nickname = (view.querySelector("#regNickname")?.value || "").trim();
      const password = view.querySelector("#regPassword")?.value || "";
      const password2 = view.querySelector("#regPassword2")?.value || "";
      if (!account) { error = mode === "phone" ? "请输入手机号" : "请输入邮箱"; paint(); return; }
      if (password.length < 6) { error = "密码至少需要 6 位"; paint(); return; }
      if (password !== password2) { error = "两次输入的密码不一致"; paint(); return; }
      busy = true; error = ""; paint();
      try {
        const body = mode === "phone" ? { phone: account, password, nickname } : { email: account, password, nickname };
        const resp = await post("/auth/register", body, { auth: false });
        busy = false;
        finishLogin(ctx, resp, redirect);
      } catch (err) {
        busy = false; error = err.message || "注册失败"; paint();
      }
    });
  }
  paint();
}

export async function renderAccount(view, ctx) {
  document.title = "账号设置 · LINGUA 精听工坊";
  let user = ctx.getUser ? ctx.getUser() : null;
  let error = "";
  try {
    const resp = await get("/auth/me");
    user = resp.user;
    if (ctx.setUser) ctx.setUser(user);
  } catch (err) {
    view.innerHTML = `<div class="empty" style="margin-top:30px"><strong>账号信息加载失败</strong><p>${esc(err.message || "")}</p></div>`;
    return;
  }
  let savingProfile = false;
  let savingPwd = false;
  function paint() {
    const u = user || {};
    const roleLabel = u.role === "admin" ? "管理员" : "普通用户";
    view.innerHTML = `<div class="page-enter account-page">
      <div class="page-head"><div><span class="eyebrow">${icon("bookOpen")} ACCOUNT</span><h1>账号设置</h1><p>管理个人资料、登录密码与登录状态。</p></div>
        <div class="row"><span class="badge ${u.role === "admin" ? "cet6" : "basic"}">${roleLabel}</span></div></div>
      ${error ? `<div class="error-box" style="margin-bottom:14px">${icon("alert")}<div>${esc(error)}</div></div>` : ""}
      <div class="account-grid">
        <section class="card panel">
          <div class="panel-title"><h3>${icon("edit")} 个人资料</h3></div>
          <label class="form-label">昵称</label>
          <input class="field" id="accNickname" value="${esc(u.nickname || "")}" maxlength="40" placeholder="你的昵称" />
          <div class="form-hint">邮箱：<b>${esc(u.email || "未绑定")}</b> · 手机号：<b>${esc(u.phone || "未绑定")}</b> · 微信：<b>${u.wechat_bound ? "已绑定" : "未绑定"}</b></div>
          <div class="row" style="margin-top:14px"><button class="btn" id="saveProfileBtn" type="button" ${savingProfile ? "disabled" : ""}>${savingProfile ? "保存中…" : `${icon("check")} 保存资料`}</button></div>
        </section>
        <section class="card panel">
          <div class="panel-title"><h3>${icon("lock")} 修改密码</h3></div>
          ${u.has_password ? `<label class="form-label">当前密码</label><input class="field" id="oldPwd" type="password" autocomplete="current-password" placeholder="输入当前密码" />` : `<div class="notice-box">${icon("info")}<div>当前账号通过微信登录，尚未设置密码；设置后可用邮箱/手机号 + 密码登录。</div></div>`}
          <label class="form-label">新密码（至少 6 位）</label>
          <input class="field" id="newPwd" type="password" autocomplete="new-password" placeholder="输入新密码" />
          <label class="form-label">确认新密码</label>
          <input class="field" id="newPwd2" type="password" autocomplete="new-password" placeholder="再次输入新密码" />
          <div class="row" style="margin-top:14px"><button class="btn" id="savePwdBtn" type="button" ${savingPwd ? "disabled" : ""}>${savingPwd ? "保存中…" : `${icon("check")} 修改密码`}</button></div>
        </section>
      </div>
      <div class="row" style="margin-top:18px;gap:10px">
        <button class="btn outline" id="logoutBtn" type="button">${icon("arrowLeft")} 退出登录</button>
      </div>
    </div>`;
    hydrate(view);
    view.querySelector("#saveProfileBtn")?.addEventListener("click", async () => {
      if (savingProfile) return;
      const nickname = view.querySelector("#accNickname")?.value.trim() || "";
      savingProfile = true; error = ""; paint();
      try {
        const resp = await patch("/auth/me", { nickname });
        if (!view.querySelector(".account-page")) return;
        user = resp.user; if (ctx.setUser) ctx.setUser(user);
        savingProfile = false; paint(); toast("资料已保存");
      } catch (err) { savingProfile = false; error = err.message || "保存失败"; paint(); }
    });
    view.querySelector("#savePwdBtn")?.addEventListener("click", async () => {
      if (savingPwd) return;
      const oldPwd = view.querySelector("#oldPwd")?.value || "";
      const newPwd = view.querySelector("#newPwd")?.value || "";
      const newPwd2 = view.querySelector("#newPwd2")?.value || "";
      if (u.has_password && !oldPwd) { error = "请输入当前密码"; paint(); return; }
      if (newPwd.length < 6) { error = "新密码至少需要 6 位"; paint(); return; }
      if (newPwd !== newPwd2) { error = "两次输入的新密码不一致"; paint(); return; }
      savingPwd = true; error = ""; paint();
      try {
        await post("/auth/change-password", { old_password: oldPwd, new_password: newPwd });
        if (!view.querySelector(".account-page")) return;
        savingPwd = false; paint(); toast("密码已修改");
      } catch (err) { savingPwd = false; error = err.message || "修改失败"; paint(); }
    });
    view.querySelector("#logoutBtn")?.addEventListener("click", () => ctx.logout());
  }
  paint();
}
