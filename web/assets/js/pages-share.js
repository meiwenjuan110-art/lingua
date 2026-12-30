// H5 分享落地页：/s/{videoId}。未登录也能看到课程介绍，登录后直接开始精听。
import { get, post, getToken, withMediaToken } from "./api.js";
import { icon, esc, fmtDuration } from "./ui.js";

export async function renderShare(view) {
  const path = location.pathname || "";
  const m = path.match(/^\/s\/([^/?#]+)/);
  const videoId = m ? decodeURIComponent(m[1]) : "";
  document.title = "LINGUA 精听工坊 · 分享课程";
  if (!videoId) {
    view.innerHTML = `<div class="empty"><strong>分享链接无效</strong></div>`;
    return;
  }
  let data;
  try {
    data = await get(`/share/lesson/${videoId}`, { auth: false });
  } catch (err) {
    view.innerHTML = `<div class="empty"><strong>这门课暂时无法查看</strong><p>${esc(err.message || "可能已下架或属于他人的私有课程")}</p><a class="btn" href="/">去 LINGUA</a></div>`;
    return;
  }
  const v = data.video || {};
  const loggedIn = !!getToken();
  // best-effort share-open analytics (no auth required)
  post("/share/track", { channel: "link", target: videoId, referrer: document.referrer || "" }, { auth: false }).catch(() => {});
  const loginHref = `/#/login?redirect=${encodeURIComponent(`#/video/${videoId}`)}`;
  view.innerHTML = `
    <div class="share-landing">
      <div class="share-cover">${v.thumbnail_url ? `<img src="${esc(withMediaToken(v.thumbnail_url))}" alt="${esc(v.title)}" />` : ""}</div>
      <div class="share-body">
        <span class="eyebrow">${icon("sparkles")} LINGUA 分享课程</span>
        <h1>${esc(v.title || "精听课程")}</h1>
        <p>${esc(v.description || v.subtitle || "看视频，练听力。先听懂，再记牢，最后用英文讲出来。")}</p>
        <div class="share-meta">
          <span class="badge">${icon("clock")} ${fmtDuration(v.duration_ms)}</span>
          <span class="badge">${v.sentences_count || 0} 句</span>
          <span class="badge">${(v.words_count || 0) + (v.phrases_count || 0)} 个重点词/短语</span>
          ${v.series_title ? `<span class="badge">${esc(v.series_title)}</span>` : ""}
        </div>
        <div class="share-actions">
          ${loggedIn
            ? `<a class="btn lg" href="/#/video/${esc(videoId)}">${icon("play")} 开始精听</a>`
            : `<a class="btn lg" href="${loginHref}">${icon("play")} 登录后免费学</a><a class="btn outline lg" href="/#/register?redirect=${encodeURIComponent(`#/video/${videoId}`)}">注册账号</a>`}
        </div>
        <div class="share-footer small muted">LINGUA 精听工坊 · 上传视频自动生成双语逐句切片、重点词汇与发音，并用间隔复习（SRS）帮你记住。</div>
      </div>
    </div>`;
  view.querySelectorAll("[data-ico]").forEach((el) => { if (!el.dataset.icoDone) { el.innerHTML = icon(el.dataset.ico); el.dataset.icoDone = "1"; } });
}
