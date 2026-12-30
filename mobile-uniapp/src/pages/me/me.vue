<template>
  <view class="page">
    <view class="card profile">
      <view class="row">
        <view class="avatar">{{ avatarChar }}</view>
        <view class="grow" style="margin-left: 20rpx">
          <view class="name">{{ displayName }}</view>
          <view class="small muted">{{ roleText }}</view>
        </view>
      </view>
      <view class="stat-row">
        <view class="stat"><text class="num">{{ stats.videos ?? '—' }}</text><text class="lbl">课程</text></view>
        <view class="stat"><text class="num">{{ (stats.wordbook && stats.wordbook.total) ?? '—' }}</text><text class="lbl">单词本</text></view>
        <view class="stat"><text class="num">{{ stats.journeys ?? '—' }}</text><text class="lbl">精听记录</text></view>
      </view>
    </view>

    <view class="card section">
      <view class="section-title">服务器地址</view>
      <view class="tiny muted" style="margin-bottom: 12rpx">默认使用线上地址；局域网调试可改成 http://192.168.5.15:8010</view>
      <input class="input" v-model="origin" placeholder="https://lingua.meiwenjuan.cn" />
      <view class="row" style="margin-top: 16rpx">
        <button class="btn ghost small-btn" @tap="saveOrigin">保存地址</button>
        <button class="btn outline small-btn" style="margin-left: 14rpx" @tap="resetOrigin">恢复默认</button>
      </view>
      <view class="tiny muted" style="margin-top: 12rpx">当前生效：{{ currentOrigin }}</view>
    </view>

    <view class="card section">
      <view class="row between" @tap="goSources">
        <view>
          <view class="section-title" style="margin-bottom: 4rpx">词库与来源</view>
          <view class="tiny muted">词典 / 发音 / 语音识别 / 翻译来源说明</view>
        </view>
        <text class="small muted">查看 ›</text>
      </view>
    </view>

    <view class="card section">
      <view class="section-title">功能说明</view>
      <view class="line small">· 视频库：浏览演示课与共享课程，支持搜索</view>
      <view class="line small">· 课程详情：视频播放、硬字幕遮挡、逐句音频、点词查义与发音、加入单词本</view>
      <view class="line small">· 精听之旅：听力考试 → 单词背诵 → 无字幕精听（盲听/慢听/逐句/全片）→ 英文复述 → 奖章</view>
      <view class="line small">· 上传：链接导入 / 本地视频 / 批量导入（支持共享给其他用户，管理员审核）</view>
      <view class="line small">· 单词本：美音 / 英音发音，移出单词本</view>
      <view class="line small muted">· 管理端请使用电脑网页版</view>
    </view>

    <button class="btn outline block logout" @tap="logout">退出登录</button>
    <view class="tiny muted version">LINGUA 精听工坊 · 移动端 v1.0.0</view>
  </view>
</template>

<script>
import { api, getToken, getCachedUser, setToken, setCachedUser } from '../../utils/request.js'
import { getApiOrigin, setApiOrigin, DEFAULT_API_ORIGIN } from '../../config.js'

export default {
  data() {
    return {
      user: null,
      stats: {},
      origin: getApiOrigin(),
      currentOrigin: getApiOrigin(),
    }
  },
  computed: {
    displayName() {
      const u = this.user || {}
      return u.nickname || u.email || u.phone || '未登录'
    },
    avatarChar() {
      return String(this.displayName || 'L').trim().charAt(0).toUpperCase()
    },
    roleText() {
      const u = this.user
      if (!u) return ''
      return u.role === 'admin' ? '管理员 · 全站管理权限' : '个人学习空间'
    },
  },
  onShow() {
    if (!getToken()) { uni.reLaunch({ url: '/pages/login/login' }); return }
    this.origin = getApiOrigin()
    this.currentOrigin = getApiOrigin()
    this.user = getCachedUser()
    this.load()
  },
  methods: {
    async load() {
      try {
        const [me, stats] = await Promise.all([api.me(), api.stats()])
        if (me && me.user) { this.user = me.user; setCachedUser(me.user) }
        this.stats = stats || {}
      } catch (e) { /* 401 已由 request 统一跳登录 */ }
    },
    goSources() { uni.navigateTo({ url: '/pages/sources/sources' }) },
    saveOrigin() {
      const value = String(this.origin || '').trim()
      if (value && !/^https?:\/\//i.test(value)) {
        uni.showToast({ title: '地址需以 http:// 或 https:// 开头', icon: 'none' })
        return
      }
      setApiOrigin(value)
      this.currentOrigin = getApiOrigin()
      uni.showToast({ title: '已保存，正在重新加载', icon: 'none' })
      setTimeout(() => uni.reLaunch({ url: '/pages/index/index' }), 500)
    },
    resetOrigin() {
      setApiOrigin('')
      this.origin = DEFAULT_API_ORIGIN
      this.currentOrigin = getApiOrigin()
      uni.showToast({ title: '已恢复默认地址', icon: 'none' })
    },
    logout() {
      uni.showModal({
        title: '退出登录？',
        content: '退出后需要重新登录才能同步单词本和精听进度。',
        confirmText: '退出',
        success: async (res) => {
          if (!res.confirm) return
          try { await api.logout() } catch (e) { /* noop */ }
          setToken('')
          setCachedUser(null)
          uni.reLaunch({ url: '/pages/login/login' })
        },
      })
    },
  },
}
</script>

<style scoped>
.profile { margin-bottom: 22rpx; }
.avatar { width: 100rpx; height: 100rpx; border-radius: 50%; background: #143b34; color: #c9ee6b; font-size: 42rpx; font-weight: 800; display: flex; align-items: center; justify-content: center; flex: none; }
.name { font-size: 36rpx; font-weight: 800; }
.stat-row { display: flex; margin-top: 26rpx; background: #f4f7f2; border-radius: 18rpx; padding: 18rpx 0; }
.stat { flex: 1; display: flex; flex-direction: column; align-items: center; }
.num { font-size: 34rpx; font-weight: 800; }
.lbl { font-size: 21rpx; color: #6f837d; margin-top: 2rpx; }
.section { margin-bottom: 22rpx; padding: 24rpx; }
.section-title { font-size: 30rpx; font-weight: 800; margin-bottom: 12rpx; }
.line { margin-top: 8rpx; color: #40564f; line-height: 1.6; }
.small-btn { padding: 12rpx 28rpx; font-size: 24rpx; }
.logout { margin-top: 10rpx; }
.version { text-align: center; margin-top: 26rpx; }
</style>
