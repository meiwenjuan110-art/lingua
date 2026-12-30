<template>
  <view class="page">
    <view class="summary card">
      <view class="row between">
        <view>
          <view class="head-title">我的单词本</view>
          <view class="small muted">共 {{ counts.total ?? items.length }} 条 · 新词 {{ counts.new ?? 0 }} · 学习中 {{ counts.learning ?? 0 }} · 已掌握 {{ counts.mastered ?? 0 }}</view>
        </view>
        <view class="ring"><text class="ring-num">{{ counts.total ?? 0 }}</text></view>
      </view>
    </view>

    <view class="search-row">
      <input class="input" v-model="keyword" placeholder="搜索单词 / 释义" confirm-type="search" />
    </view>

    <view v-if="loading && !items.length" class="empty">
      <view class="spinner"></view>
      <view style="margin-top: 16rpx">正在加载单词本…</view>
    </view>
    <view v-else-if="error" class="empty">
      <view class="bold">{{ error }}</view>
      <button class="btn ghost small-btn" @tap="load">重新加载</button>
    </view>
    <view v-else-if="!filtered.length" class="empty">
      <view class="bold">{{ items.length ? '没有找到匹配的单词' : '单词本还是空的' }}</view>
      <view class="small" style="margin-top: 10rpx">在课程里点开任意单词，就可以把它加入单词本</view>
      <button class="btn ghost small-btn" @tap="goHome">去视频库</button>
    </view>

    <view v-else>
      <view v-for="w in filtered" :key="w.id" class="card entry">
        <view class="row between">
          <view class="grow">
            <view class="row wrap">
              <text class="term">{{ w.term }}</text>
              <text class="badge" :class="{ lime: w.item_type === 'phrase' }" style="margin-left: 10rpx">{{ w.item_type === 'phrase' ? '短语' : '单词' }}</text>
              <text class="badge" style="margin-left: 8rpx">{{ statusLabel(w.status) }}</text>
            </view>
            <view v-if="w.ipa" class="ipa tiny muted">{{ w.ipa }}</view>
            <view class="meaning">{{ w.meaning_zh || '' }}</view>
            <view v-if="w.source_title" class="tiny muted" style="margin-top: 6rpx">来自：{{ w.source_title }}</view>
          </view>
        </view>
        <view class="row between actions">
          <view class="row">
            <button class="btn ghost mini-btn" @tap="playWord(w, 'us')">美音</button>
            <button class="btn ghost mini-btn" style="margin-left: 12rpx" @tap="playWord(w, 'uk')">英音</button>
          </view>
          <text class="del tiny" @tap="removeEntry(w)">移出单词本</text>
        </view>
      </view>
    </view>
  </view>
</template>

<script>
import { api, getToken } from '../../utils/request.js'
import { mediaUrl, wordAudioUrl } from '../../utils/media.js'

export default {
  data() {
    return {
      loading: true,
      error: '',
      items: [],
      counts: {},
      keyword: '',
      playingKey: '',
      audio: null,
    }
  },
  computed: {
    filtered() {
      const q = this.keyword.trim().toLowerCase()
      if (!q) return this.items
      return this.items.filter((w) => `${w.term || ''} ${w.meaning_zh || ''} ${w.lemma || ''}`.toLowerCase().includes(q))
    },
  },
  onLoad() {
    this.audio = uni.createInnerAudioContext()
    this.audio.onEnded(() => { this.playingKey = '' })
    this.audio.onStop(() => { this.playingKey = '' })
    this.audio.onError(() => {
      this.playingKey = ''
      uni.showToast({ title: '音频播放失败', icon: 'none' })
    })
  },
  onUnload() {
    if (this.audio) { try { this.audio.stop(); this.audio.destroy() } catch (e) { /* noop */ } }
  },
  onShow() {
    if (!getToken()) { uni.reLaunch({ url: '/pages/login/login' }); return }
    this.load()
  },
  onPullDownRefresh() {
    this.load().finally(() => uni.stopPullDownRefresh())
  },
  methods: {
    statusLabel(status) {
      const map = { new: '新词', learning: '学习中', mastered: '已掌握' }
      return map[status] || '待学习'
    },
    async load() {
      this.error = ''
      if (!this.items.length) this.loading = true
      try {
        const data = await api.wordbook()
        this.items = (data && data.items) || []
        this.counts = (data && data.counts) || {}
      } catch (err) {
        this.error = err.message || '加载失败'
      } finally {
        this.loading = false
      }
    },
    playWord(w, accent) {
      if (!this.audio) return
      const rel = accent === 'uk' ? (w.audio_uk_avail ? w.audio_uk_url : '') : (w.audio_us_avail ? w.audio_us_url : '')
      const url = rel ? mediaUrl(rel) : wordAudioUrl(w.term, accent)
      const key = `word-${w.id}-${accent}`
      if (this.playingKey === key) { this.audio.pause(); this.playingKey = ''; return }
      this.playingKey = key
      this.audio.stop()
      this.audio.src = url
      this.audio.play()
    },
    removeEntry(w) {
      uni.showModal({
        title: '移出单词本？',
        content: `将「${w.term}」从单词本移除，学习记录（录音等）也会一并删除。`,
        confirmText: '移出',
        confirmColor: '#b2523c',
        success: async (res) => {
          if (!res.confirm) return
          try {
            await api.removeFromWordbook(w.id)
            this.items = this.items.filter((x) => x.id !== w.id)
            if (this.counts && typeof this.counts.total === 'number') this.counts.total = Math.max(0, this.counts.total - 1)
            uni.showToast({ title: '已移出', icon: 'none' })
          } catch (err) {
            uni.showToast({ title: err.message || '删除失败', icon: 'none' })
          }
        },
      })
    },
    goHome() { uni.switchTab({ url: '/pages/index/index' }) },
  },
}
</script>

<style scoped>
.summary { margin-bottom: 20rpx; }
.head-title { font-size: 36rpx; font-weight: 800; margin-bottom: 6rpx; }
.ring { width: 92rpx; height: 92rpx; border-radius: 50%; border: 8rpx solid #c9ee6b; display: flex; align-items: center; justify-content: center; margin-left: 16rpx; flex: none; }
.ring-num { font-size: 32rpx; font-weight: 800; }
.search-row { margin-bottom: 18rpx; }
.small-btn { margin-top: 20rpx; padding: 12rpx 30rpx; font-size: 24rpx; }
.entry { padding: 24rpx; margin-bottom: 18rpx; }
.term { font-size: 34rpx; font-weight: 800; }
.ipa { margin-top: 4rpx; }
.meaning { margin-top: 8rpx; font-size: 27rpx; color: #40564f; line-height: 1.5; }
.actions { margin-top: 18rpx; padding-top: 16rpx; border-top: 1px solid #eef2ec; }
.mini-btn { padding: 8rpx 24rpx; font-size: 23rpx; }
.del { color: #b2523c; padding: 8rpx 4rpx; }
</style>
