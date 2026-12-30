<template>
  <view class="page upload-page">
    <view class="card tabs-card">
      <view class="seg">
        <view class="seg-item" :class="{ active: tab === 'url' }" @tap="switchTab('url')">链接导入</view>
        <view class="seg-item" :class="{ active: tab === 'local' }" @tap="switchTab('local')">本地视频</view>
        <view class="seg-item" :class="{ active: tab === 'batch' }" @tap="switchTab('batch')">批量导入</view>
      </view>
    </view>

    <!-- ============ 链接导入 ============ -->
    <view v-if="tab === 'url' && !process" class="card form-card">
      <view class="form-label">视频链接</view>
      <input class="input" v-model="link.url" placeholder="https://www.bilibili.com/video/BV… 或 YouTube 链接" />
      <view class="tiny muted hint">支持 B 站（bilibili.com / b23.tv）与 YouTube 单个视频链接。</view>
      <view class="form-label">课程标题（可选）</view>
      <input class="input" v-model="link.title" placeholder="默认使用视频原标题" maxlength="120" />

      <view class="switch-row row between">
        <view class="grow">
          <view class="bold small">共享给其他用户（可选）</view>
          <view class="tiny muted">提交给管理员审核，通过后会出现在所有用户的视频库中；不勾选只有自己可见。</view>
        </view>
        <switch :checked="shared" color="#143b34" style="transform: scale(0.75)" @change="onSharedToggle" />
      </view>

      <view class="notice">
        系统会自动下载视频与可用字幕：有双语字幕直接对齐；只有英文字幕自动翻译；没有独立字幕轨（B 站只有弹幕，或中英字幕压进画面成为硬字幕）时调用本地 Whisper 听写英文（10 分钟视频约需几分钟）。如能找到 srt/vtt 字幕文件，建议用电脑网页版「视频 + 中英字幕」上传。
      </view>
      <button class="btn block" :disabled="submitting" @tap="submitUrl">{{ submitting ? '正在创建…' : '抓取并生成精听课' }}</button>
    </view>

    <!-- ============ 本地上传 ============ -->
    <view v-if="tab === 'local' && !process" class="card form-card">
      <view class="form-label">选择视频文件</view>
      <view class="picker-box" @tap="chooseLocalVideo">
        <view v-if="local.filePath" class="picked">
          <view class="bold">{{ local.name }}</view>
          <view class="tiny muted">{{ local.sizeText }} · 点击可重新选择</view>
        </view>
        <view v-else class="pick-empty">
          <view class="pick-plus">＋</view>
          <view class="bold">从相册 / 文件选择视频</view>
          <view class="tiny muted">支持 MP4 / MOV / MKV / WebM 等，建议 10 分钟以内</view>
        </view>
      </view>
      <view class="form-label">课程标题（可选）</view>
      <input class="input" v-model="local.title" placeholder="默认使用文件名" maxlength="120" />

      <view class="switch-row row between">
        <view class="grow">
          <view class="bold small">共享给其他用户（可选）</view>
          <view class="tiny muted">管理员审核通过后所有用户可见；不勾选只有自己可见。</view>
        </view>
        <switch :checked="shared" color="#143b34" style="transform: scale(0.75)" @change="onSharedToggle" />
      </view>

      <view class="notice">
        手机端本地上传目前固定为「视频无字幕」模式：上传后由本地 Whisper 自动听写英文并翻译（10 分钟视频约需几分钟，期间可退出页面，处理完成后课程会出现在视频库）。需要上传已有字幕文件请使用电脑网页版。
      </view>
      <button class="btn block" :disabled="submitting || !local.filePath" @tap="submitLocal">{{ submitting ? '正在上传…' : '上传并生成精听课' }}</button>
    </view>

    <!-- ============ 批量导入 ============ -->
    <view v-if="tab === 'batch' && !process" class="card form-card">
      <view class="form-label">视频链接（每行一个，最多 10 个）</view>
      <textarea class="input batch-input" v-model="batch.text" placeholder="https://www.bilibili.com/video/BV…&#10;https://www.bilibili.com/video/BV…" maxlength="5000" auto-height />
      <view class="form-label">默认词汇等级</view>
      <view class="row wrap">
        <view v-for="lv in levelOptions" :key="lv.id" class="choice-chip" :class="{ active: batch.level === lv.id }" @tap="batch.level = lv.id">{{ lv.label }}</view>
      </view>
      <view class="notice">系统会逐个下载并生成精听课，进度在下方实时显示；可以退出页面，任务会在后台继续。如有字幕文件，建议用电脑网页版上传以免 Whisper 听写等待。</view>
      <button class="btn block" :disabled="submitting" @tap="submitBatch">{{ submitting ? '正在创建批量任务…' : '开始批量生成' }}</button>

      <view v-if="recentJobs.length" class="recent">
        <view class="bold small" style="margin-bottom: 10rpx">最近的批量任务</view>
        <view v-for="j in recentJobs" :key="j.id" class="job-row row between">
          <view class="grow">
            <view class="small">共 {{ j.total }} 个 · 完成 {{ j.completed }} · 失败 {{ j.failed }}</view>
            <view class="tiny muted">{{ j.id }} · {{ j.status }}</view>
          </view>
          <text class="job-link" @tap="watchJob(j.id)">{{ j.completed + j.failed >= j.total ? '查看' : '查看进度' }}</text>
        </view>
      </view>
    </view>

    <!-- ============ 处理进度 ============ -->
    <view v-if="process" class="card process-card">
      <view class="row between">
        <view class="grow">
          <view class="badge" :class="process.status === 'failed' ? 'warn' : process.status === 'ready' ? 'lime' : ''">{{ processTitle }}</view>
          <view class="process-name">{{ process.title || '新精听课' }}</view>
          <view class="tiny muted">{{ process.stage || '' }}</view>
        </view>
        <text class="tiny muted">{{ process.progress || 0 }}%</text>
      </view>
      <view class="progress-line"><view class="progress-inner" :style="{ width: Math.max(3, process.progress || 0) + '%' }"></view></view>
      <view v-if="process.error" class="error-box">{{ process.error }}</view>
      <view class="row" style="margin-top: 22rpx">
        <button v-if="process.videoId" class="btn grow" :disabled="process.status !== 'ready'" @tap="openProcessVideo">查看课程</button>
        <button class="btn ghost" :class="{ grow: !process.videoId }" style="margin-left: 14rpx" @tap="resetProcess">再导一个</button>
      </view>
      <view class="tiny muted" style="margin-top: 14rpx">{{ process.status === 'ready' ? '处理完成，可随时查看课程。' : '处理在后台进行，可以返回视频库等待完成。' }}</view>
    </view>

    <!-- ============ 批量进度 ============ -->
    <view v-if="tab === 'batch' && job" class="card process-card">
      <view class="row between">
        <view class="bold">批量任务进度</view>
        <text class="tiny muted">{{ job.completed + job.failed }} / {{ job.total }}</text>
      </view>
      <view class="progress-line"><view class="progress-inner" :style="{ width: Math.round(((job.completed + job.failed) / Math.max(1, job.total)) * 100) + '%' }"></view></view>
      <view v-for="(it, i) in job.items" :key="i" class="job-item">
        <view class="row between">
          <text class="small grow ellipsis">{{ it.title || it.url }}</text>
          <text class="badge" :class="itemBadgeClass(it.status)">{{ itemStatusLabel(it.status) }}</text>
        </view>
        <view v-if="it.error" class="tiny error-box" style="margin-top: 6rpx">{{ it.error }}</view>
        <view v-if="it.status === 'ready' && it.video_id" class="tiny" style="margin-top: 6rpx">
          <text class="job-link" @tap="openVideo(it.video_id)">查看课程 →</text>
        </view>
      </view>
      <button class="btn ghost block" style="margin-top: 18rpx" @tap="job = null">关闭</button>
    </view>
  </view>
</template>

<script>
import { api, getToken } from '../../utils/request.js'
import { getApiOrigin } from '../../config.js'

export default {
  data() {
    return {
      tab: 'url',
      shared: false,
      submitting: false,
      link: { url: '', title: '' },
      local: { filePath: '', name: '', sizeText: '', title: '' },
      batch: { text: '', level: 'cet6' },
      levelOptions: [
        { id: 'zk', label: '初中' }, { id: 'gk', label: '高中' }, { id: 'cet4', label: '四级' },
        { id: 'cet6', label: '六级' }, { id: 'tem4', label: '专四' }, { id: 'tem8', label: '专八' }, { id: 'advanced', label: '进阶' },
      ],
      process: null,
      timer: null,
      job: null,
      jobTimer: null,
      recentJobs: [],
    }
  },
  computed: {
    processTitle() {
      const p = this.process
      if (!p) return ''
      if (p.status === 'failed') return '生成失败'
      if (p.status === 'ready') return '精听课程已生成'
      return '正在生成精听课…'
    },
  },
  onShow() {
    if (!getToken()) { uni.reLaunch({ url: '/pages/login/login' }); return }
    this.loadRecent()
  },
  onUnload() { this.stopPoll(); this.stopJobPoll() },
  onHide() { /* 后台继续处理，轮询可在返回时由视频库查看 */ },
  onPullDownRefresh() { this.loadRecent().finally(() => uni.stopPullDownRefresh()) },
  methods: {
    switchTab(t) { this.tab = t; if (t !== 'batch') { this.job = null; this.stopJobPoll() } },
    onSharedToggle(e) { this.shared = !!e.detail.value },
    formatSize(bytes) {
      const n = Number(bytes) || 0
      if (n >= 1048576) return `${(n / 1048576).toFixed(1)} MB`
      return `${Math.max(1, Math.round(n / 1024))} KB`
    },
    // ---------------- 链接导入 ----------------
    async submitUrl() {
      const url = String(this.link.url || '').trim()
      if (!/^https?:\/\//i.test(url)) {
        uni.showToast({ title: '请输入完整的 B 站或 YouTube 链接', icon: 'none' })
        return
      }
      this.submitting = true
      try {
        const resp = await api.fromUrl({ url, title: this.link.title || null, shared: this.shared })
        this.submitting = false
        this.startProcess(resp.video_id, { title: this.link.title || resp.video?.title || '链接导入', status: resp.status || 'queued', progress: 0, stage: '排队中' })
      } catch (err) {
        this.submitting = false
        uni.showToast({ title: err.message || '创建失败', icon: 'none', duration: 2600 })
      }
    },
    // ---------------- 本地视频 ----------------
    chooseLocalVideo() {
      uni.chooseVideo({
        sourceType: ['album', 'camera'],
        compressed: false,
        success: (res) => {
          this.local.filePath = res.tempFilePath
          const rawName = res.name || decodeURIComponent(String(res.tempFilePath || '').split('/').pop() || '视频')
          this.local.name = rawName
          this.local.sizeText = this.formatSize(res.size)
          if (!this.local.title) this.local.title = rawName.replace(/\.[^.]+$/, '')
        },
        fail: (err) => {
          if (err && /cancel/i.test(err.errMsg || '')) return
          uni.showToast({ title: '选择视频失败', icon: 'none' })
        },
      })
    },
    submitLocal() {
      if (!this.local.filePath || this.submitting) return
      this.submitting = true
      const token = getToken()
      uni.uploadFile({
        url: `${getApiOrigin()}/api/v1/videos/upload`,
        filePath: this.local.filePath,
        name: 'file',
        header: token ? { Authorization: `Bearer ${token}` } : {},
        formData: {
          subtitle_mode: 'none',
          title: this.local.title || '',
          shared: this.shared ? '1' : '0',
        },
        success: (res) => {
          this.submitting = false
          let body = res.data
          try { body = typeof body === 'string' ? JSON.parse(body) : body } catch (e) { /* noop */ }
          if (res.statusCode >= 200 && res.statusCode < 300 && body && body.video_id) {
            this.startProcess(body.video_id, { title: this.local.title || body.video?.title || '新精听课', status: body.status || 'queued', progress: 0, stage: '排队中' })
          } else {
            const msg = (body && (body.detail || body.message)) || `上传失败（${res.statusCode}）`
            uni.showToast({ title: String(msg).slice(0, 40), icon: 'none', duration: 2600 })
          }
        },
        fail: () => {
          this.submitting = false
          uni.showToast({ title: '上传失败，请检查网络后重试', icon: 'none' })
        },
      })
    },
    // ---------------- 批量导入 ----------------
    async loadRecent() {
      try {
        const res = await api.batchJobs()
        this.recentJobs = (res && res.items) || []
      } catch (e) { /* noop */ }
    },
    async submitBatch() {
      const urls = String(this.batch.text || '').split(/\r?\n/).map((x) => x.trim()).filter(Boolean)
      if (!urls.length) return uni.showToast({ title: '请至少输入一个视频链接', icon: 'none' })
      if (urls.length > 10) return uni.showToast({ title: '一次最多导入 10 个链接', icon: 'none' })
      this.submitting = true
      try {
        const job = await api.createBatch({ items: urls.map((url) => ({ url })), level: this.batch.level })
        this.submitting = false
        this.batch.text = ''
        this.job = job
        this.scheduleJobPoll()
        this.loadRecent()
      } catch (err) {
        this.submitting = false
        uni.showToast({ title: err.message || '创建批量任务失败', icon: 'none', duration: 2600 })
      }
    },
    watchJob(jobId) {
      this.tab = 'batch'
      this.job = { id: jobId, items: [], total: 0, completed: 0, failed: 0 }
      this.pollJobOnce()
      this.scheduleJobPoll()
    },
    scheduleJobPoll() {
      this.stopJobPoll()
      this.jobTimer = setTimeout(async () => {
        if (!this.job) return
        const done = await this.pollJobOnce()
        if (this.job && !done) this.scheduleJobPoll()
      }, 2500)
    },
    stopJobPoll() { if (this.jobTimer) { clearTimeout(this.jobTimer); this.jobTimer = null } },
    async pollJobOnce() {
      if (!this.job) return true
      try {
        const job = await api.batchJob(this.job.id)
        this.job = job
        if (job.completed + job.failed >= job.total && job.status !== 'processing' && job.status !== 'queued') {
          this.loadRecent()
          return true
        }
      } catch (e) { /* 继续轮询 */ }
      return false
    },
    itemStatusLabel(status) {
      const m = { queued: '排队中', processing: '处理中', ready: '已完成', failed: '失败' }
      return m[status] || status || '排队中'
    },
    itemBadgeClass(status) {
      if (status === 'ready') return 'lime'
      if (status === 'failed') return 'warn'
      return ''
    },
    // ---------------- 单视频进度轮询 ----------------
    startProcess(videoId, initial) {
      this.stopPoll()
      this.process = { videoId, title: initial.title, status: initial.status || 'queued', progress: initial.progress || 0, stage: initial.stage || '排队中', error: '' }
      this.pollOnce(videoId)
      this.schedulePoll(videoId)
    },
    schedulePoll(videoId) {
      this.stopPoll()
      this.timer = setTimeout(async () => {
        if (!this.process || this.process.videoId !== videoId) return
        const finished = await this.pollOnce(videoId)
        if (this.process && !finished) this.schedulePoll(videoId)
      }, 2500)
    },
    stopPoll() { if (this.timer) { clearTimeout(this.timer); this.timer = null } },
    async pollOnce(videoId) {
      try {
        const data = await api.video(videoId)
        const v = data.video || {}
        if (!this.process || this.process.videoId !== videoId) return true
        this.process = { ...this.process, title: v.title || this.process.title, status: v.status || this.process.status, progress: v.progress || 0, stage: v.stage || '', error: v.error || '' }
        if (v.status === 'ready') {
          uni.showToast({ title: '精听课程已生成！', icon: 'success' })
          return true
        }
        if (v.status === 'failed') return true
      } catch (e) { /* 继续轮询 */ }
      return false
    },
    resetProcess() {
      this.stopPoll()
      this.process = null
      this.local = { filePath: '', name: '', sizeText: '', title: '' }
      this.link = { url: '', title: '' }
    },
    openProcessVideo() {
      if (this.process && this.process.videoId && this.process.status === 'ready') this.openVideo(this.process.videoId)
    },
    openVideo(id) {
      uni.navigateTo({ url: `/pages/video/detail?id=${encodeURIComponent(id)}` })
    },
  },
}
</script>

<style scoped>
.upload-page { padding-bottom: 80rpx; }
.tabs-card { padding: 12rpx; margin-bottom: 20rpx; }
.seg { display: flex; background: #f0f5ee; border-radius: 16rpx; padding: 6rpx; }
.seg-item { flex: 1; text-align: center; padding: 14rpx 0; border-radius: 12rpx; font-size: 26rpx; font-weight: 700; color: #6f837d; }
.seg-item.active { background: #ffffff; color: #143b34; box-shadow: 0 4rpx 12rpx rgba(20, 59, 52, 0.08); }
.form-card { padding: 26rpx; }
.form-label { font-size: 25rpx; font-weight: 700; color: #40564f; margin: 20rpx 0 10rpx; }
.form-label:first-child { margin-top: 0; }
.hint { margin-top: 8rpx; line-height: 1.5; }
.switch-row { margin-top: 24rpx; padding: 18rpx 20rpx; background: #f4f7f2; border-radius: 18rpx; }
.notice { margin-top: 22rpx; padding: 18rpx 20rpx; background: #f0f6ee; border-radius: 16rpx; font-size: 23rpx; color: #40564f; line-height: 1.65; }
.form-card .btn { margin-top: 24rpx; }
.picker-box { border: 2rpx dashed #c9d8cf; border-radius: 20rpx; padding: 34rpx 20rpx; background: #f8fbf7; text-align: center; }
.pick-empty { display: flex; flex-direction: column; align-items: center; gap: 8rpx; }
.pick-plus { width: 76rpx; height: 76rpx; border-radius: 50%; background: #e7f0e5; color: #143b34; font-size: 44rpx; display: flex; align-items: center; justify-content: center; margin-bottom: 6rpx; }
.picked { text-align: left; }
.batch-input { min-height: 220rpx; padding: 18rpx 20rpx; line-height: 1.6; height: auto; }
.choice-chip { padding: 10rpx 22rpx; border-radius: 999rpx; background: #f4f7f2; border: 2rpx solid #e1e9e3; font-size: 24rpx; font-weight: 700; color: #40564f; margin: 0 12rpx 12rpx 0; }
.choice-chip.active { background: #143b34; color: #ffffff; border-color: #143b34; }
.recent { margin-top: 30rpx; border-top: 1px solid #eef2ec; padding-top: 22rpx; }
.job-row { padding: 12rpx 0; border-bottom: 1px solid #f1f5ef; }
.job-link { color: #1f7a5a; font-weight: 700; font-size: 24rpx; }
.process-card { padding: 26rpx; margin-bottom: 20rpx; }
.process-name { font-size: 30rpx; font-weight: 800; margin-top: 12rpx; line-height: 1.4; }
.progress-line { height: 12rpx; border-radius: 999rpx; background: #eef4ec; margin-top: 18rpx; overflow: hidden; }
.progress-inner { height: 100%; background: #143b34; border-radius: 999rpx; }
.error-box { margin-top: 14rpx; padding: 14rpx 18rpx; background: #fff1e8; color: #b2523c; border-radius: 14rpx; font-size: 24rpx; line-height: 1.5; }
.job-item { margin-top: 18rpx; padding-top: 16rpx; border-top: 1px solid #f1f5ef; }
.ellipsis { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; margin-right: 12rpx; }
</style>
