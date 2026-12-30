// Media URL helper: prefixes the API origin and appends ?access_token= for private media
// (mini-program / app video & audio components cannot send an Authorization header).
import { getApiOrigin } from '../config'
import { getToken } from './request'

export function isPublicMedia(url) {
  const clean = String(url || '')
  return clean.startsWith('/media/seed/') || clean.startsWith('/media/audio/')
}

export function mediaUrl(url) {
  const raw = String(url || '').trim()
  if (!raw) return ''
  if (/^https?:\/\//i.test(raw)) return raw
  const origin = getApiOrigin()
  const full = raw.startsWith('/') ? origin + raw : `${origin}/${raw}`
  if (isPublicMedia(raw)) return full
  const token = getToken()
  if (!token) return full
  return full + (full.includes('?') ? '&' : '?') + `access_token=${encodeURIComponent(token)}`
}

/** Authenticated audio endpoint fallback for a word pronunciation when no cached URL is available. */
export function wordAudioUrl(text, accent = 'us') {
  const token = getToken()
  return `${getApiOrigin()}/api/v1/audio/word?text=${encodeURIComponent(text)}&accent=${accent}` +
    (token ? `&access_token=${encodeURIComponent(token)}` : '')
}
