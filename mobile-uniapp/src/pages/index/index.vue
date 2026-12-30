<template>
  <view class="page">
    <!-- 顶部问候与统计 -->
    <view class="hero">
      <view class="row between">
        <view>
          <text class="eyebrow">LISTEN · SHADOW · SPEAK</text>
          <view class="hello">你好，{{ nickname || '学习者' }}</view>
        </view>
        <view class="avatar">{{ avatarChar }}</view>
      </view>
      <view class="stat-row">
        <view class="stat"><text class="num">{{ stats.videos ?? '—' }}</text><text class="lbl">精听课程</text></view>
        <view class="stat"><text class="num">{{ stats.sentences ?? '—' }}</text><text class="lbl">逐句切片</text></view>
        <view class="stat"><text class="num">{{ stats.words ?? '—' }}</text><text class="lbl">重点词汇</text></view>
        <view class="stat"><text class="num">{{ wordbookTotal }}</text><text class="lbl">单词本</text></view>
      </view>
    </view>

    <!-- 继续学习 -->
    <view v-if="continueVideo" class="card continue" @tap="openVideo(continueVideo.id)">
      <view class="row between">
        <view class="grow">
          <text class="badge lime">继续学习</text>
          <view class="continue-title">{{ continueVideo.title }}</view>
          <view class="small muted">{{ continueSub }}</view>
        </view>
        <view class="play-dot">▶</view>
      </view>
    </view>

    <!-- 搜索 -->
    <view class="search-row">
      <input class="input grow" v-model="keyword" placeholder="搜索课程标题 / 来源" confirm-type="search" />
    </view>

    <view class="row between section-head">
      <view class="section-title">精听课程库</view>
      <text class="small muted">{{ filtered.length }} 节</text>
    </view>

    <view v-if="loading" class="empty">
      <view class="spinner"></view>
      <view style="margin-top: 16rpx">正在加载课程…</view>
    </view>
    <view v-else-if="error" class="empty">
      <view class="bold">{{ error }}</view>
      <button class="btn ghost small-btn" @tap="loadData">重新加载</button>
    </view>
    <view v-else-if="!filtered.length" class="empty">没有找到相关课程</view>

    <view v-else>
      <view v-for="v in filtered" :key="v.id" class="card course" @tap="openVideo(v.id)">
        <view class="cover-wrap">
          <image v-if="v.thumbnail_url" class="cover" :src="mediaUrl(v.thumbnail_url)" mode="aspectFill" lazy-load />
          <view v-else class="cover cover-empty"><text>{{ (v.title || 'L').slice(0, 1) }}</text></view>
          <view class="cover-badge">{{ formatDuration(v.duration_ms) }}</view>
        </view>
        <view class="course-body">
          <view class="course-title">{{ v.title }}</view>
          <view class="tiny muted ellipsis">{{ v.subtitle || v.source_name || v.mode_label || '精听课程' }}</view>
          <view class="row wrap chips">
            <text class="badge">{{ v.sentences_count || 0 }} 句</text>
            <text class="badge lime">{{ (v.words_count || 0) + (v.phrases_count || 0) }} 词/短语</text>
            <text v-if="v.is_demo" class="badge">演示课</text>
            <text v-else-if="v.shared_approved && v.is_shared" class="badge lime">已共享</text>
          </view>
        </view>
      </view>
    </view>
  </view>
</template>

<script>
import { api, getToken, getCachedUser } from '../../utils/request.js'
import { mediaUrl } from '../../utils/media.js'

export default {
  data() {
    return {
      loading: true,
      error: '',
      stats: {},
      videos: [],
      keyword: '',
      user: null,
    }
  },
  computed: {
    nickname() {
      return (this.user && (this.user.nickname || this.user.email || this.user.phone)) || ''
    },
    avatarChar() {
      const name = this.nickname || 'L'
      return name.trim().charAt(0).toUpperCase()
    },
    wordbookTotal() {
      return (this.stats.wordbook && this.stats.wordbook.total) ?? '—'
    },
    continueVideo() {
      const cs = this.stats.continue_session
      if (!cs) return null
      return this.stats.continue_video || this.videos.find((v) => v.id === cs.video_id) || null
    },
    continueSub() {
      const cs = this.stats.continue_session
      if (!cs) return ''
      const map = { listening: '听力考试', recognition: '单词背诵', video: '无字幕精听', summary: '英文复述', done: '已完成' }
      return `${map[cs.stage] || '进行中'} · 点击回到课程`
    },
    filtered() {
      const q = this.keyword.trim().toLowerCase()
      if (!q) return this.videos
      return this.videos.filter((v) => `${v.title || ''} ${v.subtitle || ''} ${v.source_name || ''}`.toLowerCase().includes(q))
    },
  },
  onShow() {
    if (!getToken()) {
      uni.reLaunch({ url: '/pages/login/login' })
      return
    }
    this.user = getCachedUser()
    this.loadData()
  },
  onPullDownRefresh() {
    this.loadData().finally(() => uni.stopPullDownRefresh())
  },
  methods: {
    mediaUrl,
    formatDuration(ms) {
      const total = Math.max(0, Math.round((Number(ms) || 0) / 1000))
      const m = Math.floor(total / 60)
      const s = total % 60
      return `${m}:${String(s).padStart(2, '0')}`
    },
    async loadData() {
      this.error = ''
      if (!this.videos.length) this.loading = true
      try {
        const [stats, videos] = await Promise.all([api.stats(), api.videos()])
        this.stats = stats || {}
        this.videos = (videos && videos.items) || []
        try { const me = await api.me(); this.user = me.user || this.user; if (me.user) uni.setStorageSync('lingua_user', me.user) } catch (e) { /* noop */ }
      } catch (err) {
        this.error = err.message || '加载失败，请稍后重试'
      } finally {
        this.loading = false
      }
    },
    openVideo(id) {
      uni.navigateTo({ url: `/pages/video/detail?id=${encodeURIComponent(id)}` })
    },
  },
}
</script>

<style scoped>
.hero { background: linear-gradient(140deg, #143b34, #1f5a4d); color: #ffffff; border-radius: 28rpx; padding: 30rpx; margin-bottom: 22rpx; }
.eyebrow { font-size: 20rpx; letter-spacing: 2rpx; color: #c9ee6b; font-weight: 700; }
.hello { font-size: 40rpx; font-weight: 800; margin-top: 6rpx; }
.avatar { width: 76rpx; height: 76rpx; border-radius: 50%; background: #c9ee6b; color: #143b34; font-weight: 800; font-size: 32rpx; display: flex; align-items: center; justify-content: center; }
.stat-row { display: flex; justify-content: space-between; margin-top: 26rpx; background: rgba(255, 255, 255, 0.08); border-radius: 20rpx; padding: 18rpx 8rpx; }
.stat { flex: 1; display: flex; flex-direction: column; align-items: center; }
.num { font-size: 34rpx; font-weight: 800; color: #ffffff; }
.lbl { font-size: 20rpx; color: rgba(255, 255, 255, 0.72); margin-top: 4rpx; }
.continue { margin-bottom: 22rpx; border: 2rpx solid #dcefd0; }
.continue-title { font-size: 30rpx; font-weight: 700; margin: 10rpx 0 4rpx; }
.play-dot { width: 72rpx; height: 72rpx; border-radius: 50%; background: #c9ee6b; color: #143b34; display: flex; align-items: center; justify-content: center; font-size: 26rpx; margin-left: 16rpx; flex: none; }
.search-row { margin-bottom: 16rpx; }
.section-head { margin: 10rpx 4rpx 16rpx; }
.section-title { font-size: 32rpx; font-weight: 800; }
.small-btn { margin-top: 20rpx; padding: 12rpx 30rpx; font-size: 24rpx; }
.course { display: flex; padding: 18rpx; margin-bottom: 20rpx; }
.cover-wrap { width: 220rpx; height: 140rpx; border-radius: 18rpx; overflow: hidden; position: relative; flex: none; background: #dfe9e1; }
.cover { width: 100%; height: 100%; display: block; }
.cover-empty { display: flex; align-items: center; justify-content: center; font-size: 52rpx; font-weight: 800; color: #9cb3a9; background: linear-gradient(135deg, #e7f0e5, #d6e6da); }
.cover-badge { position: absolute; right: 8rpx; bottom: 8rpx; background: rgba(10, 24, 21, 0.72); color: #ffffff; font-size: 20rpx; padding: 2rpx 10rpx; border-radius: 8rpx; }
.course-body { margin-left: 20rpx; flex: 1; min-width: 0; display: flex; flex-direction: column; justify-content: space-between; }
.course-title { font-size: 29rpx; font-weight: 700; line-height: 1.35; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
.ellipsis { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.chips { margin-top: 10rpx; }
.chips .badge { margin-right: 8rpx; }
</style>
