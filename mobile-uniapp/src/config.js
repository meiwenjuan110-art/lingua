// 后端地址：默认走线上域名；本地调试可在 .env.local 里设置 VITE_API_ORIGIN=http://192.168.5.15:8010
const ENV_ORIGIN = (import.meta.env && import.meta.env.VITE_API_ORIGIN) || 'https://lingua.meiwenjuan.cn'

export const DEFAULT_API_ORIGIN = String(ENV_ORIGIN).replace(/\/+$/, '')

const ORIGIN_KEY = 'lingua_api_origin'

/** 可在「我的」页临时修改服务器地址（存本地），未设置时用默认线上地址。 */
export function getApiOrigin() {
  try {
    const saved = uni.getStorageSync(ORIGIN_KEY)
    if (saved && /^https?:\/\//.test(saved)) return String(saved).replace(/\/+$/, '')
  } catch (e) { /* noop */ }
  return DEFAULT_API_ORIGIN
}

export function setApiOrigin(origin) {
  const value = String(origin || '').trim().replace(/\/+$/, '')
  try {
    if (value) uni.setStorageSync(ORIGIN_KEY, value)
    else uni.removeStorageSync(ORIGIN_KEY)
  } catch (e) { /* noop */ }
}
