// Tiny request wrapper around the LINGUA REST API (Bearer token stored in local storage).
import { getApiOrigin } from '../config'

const TOKEN_KEY = 'lingua_token'
const USER_KEY = 'lingua_user'

export function getToken() {
  try { return uni.getStorageSync(TOKEN_KEY) || '' } catch (e) { return '' }
}

export function setToken(token) {
  try {
    if (token) uni.setStorageSync(TOKEN_KEY, token)
    else uni.removeStorageSync(TOKEN_KEY)
  } catch (e) { /* noop */ }
}

export function getCachedUser() {
  try { return uni.getStorageSync(USER_KEY) || null } catch (e) { return null }
}

export function setCachedUser(user) {
  try {
    if (user) uni.setStorageSync(USER_KEY, user)
    else uni.removeStorageSync(USER_KEY)
  } catch (e) { /* noop */ }
}

function errorMessage(body, status) {
  if (!body) return `请求失败（${status}）`
  if (typeof body === 'string') {
    try { body = JSON.parse(body) } catch (e) { return body.slice(0, 120) || `请求失败（${status}）` }
  }
  if (typeof body.detail === 'string') return body.detail
  if (Array.isArray(body.detail) && body.detail.length) {
    const first = body.detail[0]
    return first.msg ? `${(first.loc || []).slice(-1)[0] || ''} ${first.msg}`.trim() : '请求参数不正确'
  }
  if (body.error && typeof body.error.message === 'string') return body.error.message
  if (typeof body.message === 'string') return body.message
  return `请求失败（${status}）`
}

let redirectingLogin = false

function toLogin() {
  if (redirectingLogin) return
  redirectingLogin = true
  setTimeout(() => { redirectingLogin = false }, 1500)
  // 登录页不是 tabBar 页面，用 reLaunch 清掉未授权页面的栈
  uni.reLaunch({ url: '/pages/login/login' })
}

/**
 * @param {string} path 以 / 开头的 API 路径（不含 /api/v1 前缀）
 * @param {{method?: string, data?: any, auth?: boolean, timeout?: number}} options
 */
export function request(path, { method = 'GET', data, auth = true, timeout = 30000 } = {}) {
  const header = { 'Content-Type': 'application/json' }
  const token = getToken()
  if (auth && token) header.Authorization = `Bearer ${token}`
  return new Promise((resolve, reject) => {
    uni.request({
      url: `${getApiOrigin()}/api/v1${path}`,
      method,
      data,
      header,
      timeout,
      success(res) {
        const status = res.statusCode || 0
        const body = res.data
        if (status >= 200 && status < 300) { resolve(body); return }
        if (status === 401 && auth && !path.startsWith('/auth/login') && !path.startsWith('/auth/register')) {
          setToken('')
          setCachedUser(null)
          toLogin()
        }
        reject(Object.assign(new Error(errorMessage(body, status)), { status, body }))
      },
      fail(err) {
        reject(new Error(err && err.errMsg && /timeout/i.test(err.errMsg) ? '请求超时，请检查网络后重试' : '无法连接服务器，请检查网络或服务器地址'))
      },
    })
  })
}

export const get = (path, opts) => request(path, { ...opts, method: 'GET' })
export const post = (path, data, opts) => request(path, { ...opts, method: 'POST', data })
export const patch = (path, data, opts) => request(path, { ...opts, method: 'PATCH', data })
export const del = (path, opts) => request(path, { ...opts, method: 'DELETE' })

export const api = {
  // auth
  login: (identifier, password) => post('/auth/login', { identifier, password }, { auth: false }),
  register: (payload) => post('/auth/register', payload, { auth: false }),
  wechatLogin: (payload) => post('/auth/wechat/login', payload, { auth: false }),
  me: () => get('/auth/me'),
  logout: () => post('/auth/logout', {}).catch(() => ({ ok: true })),
  // content
  stats: () => get('/stats'),
  videos: () => get('/videos'),
  video: (id) => get(`/videos/${id}`),
  // words
  wordQuick: (term, { videoId = '', contextEn = '', type = 'word' } = {}) => {
    const q = [`term=${encodeURIComponent(term)}`, `type=${encodeURIComponent(type)}`]
    if (videoId) q.push(`video_id=${encodeURIComponent(videoId)}`)
    if (contextEn) q.push(`context_en=${encodeURIComponent(contextEn)}`)
    return get(`/words/quick?${q.join('&')}`)
  },
  // wordbook
  wordbook: () => get('/wordbook'),
  addToWordbook: (payload) => post('/wordbook', payload),
  removeFromWordbook: (entryId) => del(`/wordbook/${entryId}`),
  // journey
  journey: (sessionId) => get(`/journey/${sessionId}`),
  startJourney: (videoId, payload) => post(`/videos/${videoId}/journey`, payload),
  answerJourney: (sessionId, stage, wordId, passed) => post(`/journey/${sessionId}/${stage}/answer`, { word_id: wordId, passed }),
  videoStep: (sessionId, payload) => post(`/journey/${sessionId}/video/step`, payload),
  submitSummary: (sessionId, payload) => post(`/journey/${sessionId}/summary`, payload),
  skipStage: (sessionId, stage) => post(`/journey/${sessionId}/skip`, { stage }),
  addVideoWords: (videoId, wordIds) => post(`/videos/${videoId}/wordbook`, { word_ids: wordIds }),
  // upload / batch
  fromUrl: (payload) => post('/videos/from-url', payload),
  batchJobs: () => get('/batch/jobs'),
  batchJob: (jobId) => get(`/batch/jobs/${jobId}`),
  createBatch: (payload) => post('/batch/jobs', payload),
  meta: () => get('/meta'),
}
