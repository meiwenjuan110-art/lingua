<template>
  <view class="page detail-page">
    <view v-if="loading" class="empty">
      <view class="spinner"></view>
      <view style="margin-top: 16rpx">正在加载课程…</view>
    </view>

    <view v-else-if="error" class="empty">
      <view class="bold">{{ error }}</view>
      <button class="btn ghost small-btn" @tap="load">重新加载</button>
    </view>

    <template v-else-if="video">
      <!-- 标题信息 -->
      <view class="head">
        <view class="title">{{ video.title }}</view>
        <view class="row wrap meta">
          <text v-if="video.mode_label" class="badge">{{ video.mode_label }}</text>
          <text v-if="video.badges && video.badges.subtitle" class="badge">{{ video.badges.subtitle }}</text>
          <text class="tiny muted">{{ fmtTime(video.duration_ms) }} · {{ sentences.length }} 句 · {{ allWords.length }} 词/短语</text>
        </view>
        <view v-if="video.subtitle_note" class="note small">{{ video.subtitle_note }}</view>
      </view>

      <!-- 精听之旅入口 -->
      <view class="journey-cta row" style="margin-bottom: 20rpx">
        <button v-if="activeSession" class="btn lime grow" @tap="openJourney(activeSession.id)">继续精听 · {{ stageLabel(activeSession.stage) }}</button>
        <button v-if="activeSession" class="btn ghost" style="margin-left: 12rpx" @tap="openStartModal">重新开始</button>
        <button v-else class="btn lime block" @tap="openStartModal">开始精听之旅</button>
      </view>

      <!-- 视频播放器 + 硬字幕遮挡 -->
      <view class="card player-card">
        <view class="video-wrap">
          <video id="mainVideo" class="video" :src="videoSrc" :poster="posterSrc" controls object-fit="contain" show-center-play-btn>
            <!-- #ifdef MP-WEIXIN -->
            <cover-view v-if="hsOn" class="hs-mask-cover" :style="{ height: hsH + '%' }"></cover-view>
            <!-- #endif -->
          </video>
          <!-- #ifndef MP-WEIXIN -->
          <view class="hs-mask" :class="{ show: hsOn }" :style="{ height: hsH + '%' }"></view>
          <!-- #endif -->
        </view>

        <view class="row between hs-row">
          <view class="grow">
            <view class="bold small">硬字幕遮挡条</view>
            <view class="tiny muted">字幕压在画面里时，在底部盖一条模糊蒙版（只听不看）</view>
          </view>
          <switch :checked="hsOn" color="#143b34" style="transform: scale(0.75)" @change="onHsToggle" />
        </view>
        <view v-if="hsOn" class="row hs-slider">
          <text class="tiny muted">高度</text>
          <slider class="grow" :value="hsH" :min="6" :max="40" activeColor="#143b34" backgroundColor="#dfe9e1" block-size="16" @change="onHsHeight" />
          <text class="tiny bold hs-pct">{{ hsH }}%</text>
        </view>
      </view>

      <!-- 工具栏 -->
      <view class="toolbar card">
        <view class="row between">
          <view class="row">
            <text class="bold small">字幕译文</text>
            <switch :checked="showZh" color="#143b34" style="transform: scale(0.7); margin-left: 6rpx" @change="onZhToggle" />
          </view>
          <view class="row">
            <text class="badge">{{ activeTab === 'sentences' ? sentences.length + ' 句' : allWords.length + ' 词' }}</text>
          </view>
        </view>
        <view class="seg" style="margin-top: 16rpx">
          <view class="seg-item" :class="{ active: activeTab === 'sentences' }" @tap="activeTab = 'sentences'">逐句精听</view>
          <view class="seg-item" :class="{ active: activeTab === 'words' }" @tap="activeTab = 'words'">重点词汇</view>
        </view>
      </view>

      <!-- 句子列表 -->
      <view v-if="activeTab === 'sentences'">
        <view v-for="(s, i) in sentences" :key="s.id || i" class="card sent-card" :class="{ playing: playingKey === 'clip-' + i }" @tap="playClip(s, i)">
          <view class="row between">
            <text class="sent-idx">{{ i + 1 }}</text>
            <view class="row">
              <text class="tiny muted">{{ fmtTime(s.start_ms) }} - {{ fmtTime(s.end_ms) }}</text>
              <text class="play-chip">{{ playingKey === 'clip-' + i ? '播放中' : '▶ 播放' }}</text>
            </view>
          </view>
          <view class="sent-en">{{ s.text_en }}</view>
          <view v-if="showZh && s.text_zh" class="sent-zh">{{ s.text_zh }}</view>
          <view v-if="s.terms && s.terms.length" class="row wrap terms">
            <text v-for="t in s.terms.slice(0, 6)" :key="t.id || t.term" class="term-chip" @tap.stop="openWord(t, s)">{{ t.term }}</text>
          </view>
        </view>
      </view>

      <!-- 词汇列表 -->
      <view v-else>
        <view v-if="!allWords.length" class="empty">本课暂无重点词汇</view>
        <view v-for="w in allWords" :key="w.item_type + '-' + w.id" class="card word-row" @tap="openWord(w)">
          <view class="row between">
            <view class="grow">
              <view class="row">
                <text class="word-term">{{ w.term }}</text>
                <text class="badge" :class="{ lime: w.item_type === 'phrase' }" style="margin-left: 10rpx">{{ w.item_type === 'phrase' ? '短语' : '单词' }}</text>
                <text v-if="w.in_wordbook" class="badge lime" style="margin-left: 8rpx">已在单词本</text>
              </view>
              <view v-if="w.ipa" class="tiny muted ipa">{{ w.ipa }}</view>
              <view class="small meaning">{{ w.meaning_zh || '' }}</view>
            </view>
            <view class="play-dot" @tap.stop="playWordAudio(w, 'us')">▶</view>
          </view>
        </view>
      </view>

      <!-- 开始精听：选择等级与每轮词数 -->
      <view v-if="startModal" class="modal-mask" @tap="startModal = false">
        <view class="modal card" @tap.stop>
          <view class="row between">
            <view class="modal-term">开始精听之旅</view>
            <view class="close-btn" @tap="startModal = false">✕</view>
          </view>
          <view class="small muted" style="margin-top: 10rpx">选择要练习的词汇类别（可多选）</view>
          <view class="row wrap" style="margin-top: 14rpx">
            <view
              v-for="lv in levels" :key="lv.id"
              class="choice-chip" :class="{ active: selectedLevels.includes(lv.id) }"
              @tap="toggleLevel(lv.id)"
            >{{ lv.label }}</view>
          </view>
          <view class="small muted" style="margin-top: 20rpx">每轮单词数量</view>
          <view class="row wrap" style="margin-top: 12rpx">
            <view
              v-for="opt in limitOptions" :key="opt"
              class="choice-chip" :class="{ active: roundLimit === opt }"
              @tap="roundLimit = opt"
            >{{ opt === 'all' ? '全部' : opt + ' 个' }}</view>
          </view>
          <button class="btn block add-btn" :disabled="starting" @tap="startJourney(false)">{{ starting ? '正在准备词汇…' : '开始精听' }}</button>
          <view v-if="activeSession" style="margin-top: 16rpx; text-align: center">
            <text class="skip-btn-text" @tap="startJourney(true)">重新开始一节新旅程</text>
          </view>
        </view>
      </view>

      <!-- 查词弹层 -->
      <view v-if="popup.visible" class="modal-mask" @tap="closePopup">
        <view class="modal card" @tap.stop>
          <view class="row between">
            <view class="grow">
              <view class="modal-term">{{ popup.term }}</view>
              <view v-if="popup.data && popup.data.ipa" class="ipa small muted">{{ popup.data.ipa }}</view>
            </view>
            <view class="close-btn" @tap="closePopup">✕</view>
          </view>

          <view v-if="popup.loading" class="modal-box"><view class="spinner"></view> 查询中…</view>
          <view v-else-if="popup.error" class="modal-box muted">{{ popup.error }}</view>
          <template v-else-if="popup.data">
            <view class="row audio-row">
              <button class="btn ghost sm-btn" @tap="playQuickAudio('us')">美音</button>
              <button class="btn ghost sm-btn" @tap="playQuickAudio('uk')">英音</button>
            </view>
            <view class="modal-meaning">{{ popup.data.meaning_zh || '暂无释义' }}</view>
            <view v-if="popup.data.en_def" class="small muted">{{ popup.data.en_def }}</view>
            <view v-if="popup.sentence" class="context small">
              <view class="muted tiny">语境</view>
              <view>{{ popup.sentence.text_en }}</view>
            </view>
            <button
              class="btn block add-btn"
              :class="{ ghost: popup.data.in_wordbook }"
              :disabled="popup.data.in_wordbook || popup.adding"
              @tap="addPopupToWordbook"
            >{{ popup.data.in_wordbook ? '已在单词本' : (popup.adding ? '加入中…' : '加入单词本') }}</button>
          </template>
        </view>
      </view>
    </template>
  </view>
</template>

<script>
import { api } from '../../utils/request.js'
import { mediaUrl, wordAudioUrl } from '../../utils/media.js'

const HS_ON_KEY = 'lingua_hardsub_mask'
const HS_H_KEY = 'lingua_hardsub_h'

export default {
  data() {
    return {
      id: '',
      loading: true,
      error: '',
      video: null,
      sentences: [],
      words: [],
      phrases: [],
      showZh: true,
      activeTab: 'sentences',
      hsOn: false,
      hsH: 10,
      levels: [],
      activeSession: null,
      startModal: false,
      selectedLevels: ['cet6'],
      roundLimit: '12',
      limitOptions: ['12', '24', 'all'],
      starting: false,
      playingKey: '',
      audio: null,
      popup: { visible: false, loading: false, error: '', term: '', type: 'word', data: null, sentence: null, adding: false },
    }
  },
  computed: {
    videoSrc() {
      return this.video ? mediaUrl(this.video.video_url) : ''
    },
    posterSrc() {
      return this.video ? mediaUrl(this.video.thumbnail_url) : ''
    },
    allWords() {
      return [...this.words, ...this.phrases]
    },
  },
  onLoad(query) {
    this.id = decodeURIComponent((query && query.id) || '')
    try {
      this.hsOn = uni.getStorageSync(HS_ON_KEY) === '1' || uni.getStorageSync(HS_ON_KEY) === true
      const h = Number(uni.getStorageSync(HS_H_KEY))
      this.hsH = Number.isFinite(h) && h >= 6 && h <= 40 ? h : 10
    } catch (e) { /* noop */ }
    this.audio = uni.createInnerAudioContext()
    this.audio.onEnded(() => { this.playingKey = '' })
    this.audio.onStop(() => { this.playingKey = '' })
    this.audio.onError(() => {
      this.playingKey = ''
      uni.showToast({ title: '音频播放失败', icon: 'none' })
    })
    this.load()
  },
  onUnload() {
    if (this.audio) { try { this.audio.stop(); this.audio.destroy() } catch (e) { /* noop */ } }
  },
  methods: {
    fmtTime(ms) {
      const total = Math.max(0, Math.round((Number(ms) || 0) / 1000))
      const m = Math.floor(total / 60)
      const s = total % 60
      return `${m}:${String(s).padStart(2, '0')}`
    },
    async load() {
      this.error = ''
      this.loading = true
      try {
        const data = await api.video(this.id)
        this.video = data.video
        this.sentences = data.sentences || []
        this.words = data.words || []
        this.phrases = data.phrases || []
        this.levels = data.levels || []
        this.activeSession = data.active_session || null
        this.activeTab = 'sentences'
        // 恢复上次选择的等级与每轮词数
        try {
          const savedLevels = JSON.parse(uni.getStorageSync('lingua_levels') || '[]')
          const ids = new Set(this.levels.map((l) => l.id))
          const valid = Array.isArray(savedLevels) ? savedLevels.filter((id) => ids.has(id)) : []
          if (valid.length) this.selectedLevels = valid
          const savedLimit = String(uni.getStorageSync('lingua_round_limit') || '12')
          if (['12', '24', 'all'].includes(savedLimit)) this.roundLimit = savedLimit
        } catch (e) { /* noop */ }
        if (this.video) uni.setNavigationBarTitle({ title: this.video.title || '课程详情' })
      } catch (err) {
        this.error = err.message || '课程加载失败'
      } finally {
        this.loading = false
      }
    },
    onZhToggle(e) { this.showZh = !!e.detail.value },
    stageLabel(stage) {
      const m = { listening: '听力考试', recognition: '单词背诵', video: '无字幕精听', summary: '英文复述', done: '已完成' }
      return m[stage] || '继续学习'
    },
    openJourney(sessionId) {
      uni.navigateTo({ url: `/pages/journey/journey?id=${encodeURIComponent(sessionId)}` })
    },
    openStartModal() {
      if (!this.levels.length) this.levels = [
        { id: 'zk', label: '初中' }, { id: 'gk', label: '高中' }, { id: 'cet4', label: '四级' },
        { id: 'cet6', label: '六级' }, { id: 'tem4', label: '专四' }, { id: 'tem8', label: '专八' }, { id: 'advanced', label: '进阶' },
      ]
      if (!this.selectedLevels.length) this.selectedLevels = ['cet6']
      this.startModal = true
    },
    toggleLevel(id) {
      const idx = this.selectedLevels.indexOf(id)
      if (idx >= 0) this.selectedLevels.splice(idx, 1)
      else this.selectedLevels.push(id)
    },
    async startJourney(restart) {
      if (this.starting) return
      if (!this.selectedLevels.length) {
        uni.showToast({ title: '请至少选择一个词汇类别', icon: 'none' })
        return
      }
      this.starting = true
      try {
        const ordered = this.levels.map((l) => l.id).filter((id) => this.selectedLevels.includes(id))
        const session = await api.startJourney(this.id, {
          levels: ordered,
          level: ordered[0],
          segment: null,
          restart: !!restart,
          limit: this.roundLimit === 'all' ? 'all' : Number(this.roundLimit),
        })
        try {
          uni.setStorageSync('lingua_levels', JSON.stringify(ordered))
          uni.setStorageSync('lingua_round_limit', this.roundLimit)
        } catch (e) { /* noop */ }
        this.startModal = false
        this.starting = false
        uni.navigateTo({ url: `/pages/journey/journey?id=${encodeURIComponent(session.session_id)}` })
      } catch (err) {
        this.starting = false
        uni.showToast({ title: err.message || '无法开始精听之旅', icon: 'none', duration: 2600 })
      }
    },
    onHsToggle(e) {
      this.hsOn = !!e.detail.value
      try { uni.setStorageSync(HS_ON_KEY, this.hsOn ? '1' : '0') } catch (err) { /* noop */ }
    },
    onHsHeight(e) {
      this.hsH = Math.max(6, Math.min(40, Number(e.detail.value) || 10))
      try { uni.setStorageSync(HS_H_KEY, this.hsH) } catch (err) { /* noop */ }
    },
    playUrl(url, key) {
      if (!url || !this.audio) return
      this.playingKey = key
      this.audio.stop()
      this.audio.src = url
      this.audio.play()
    },
    playClip(s, i) {
      const url = mediaUrl(s.clip_url)
      if (!url) return
      const key = 'clip-' + i
      if (this.playingKey === key) {
        this.audio.pause()
        this.playingKey = ''
        return
      }
      this.playUrl(url, key)
    },
    playWordAudio(w, accent) {
      const rel = accent === 'uk' ? (w.audio_uk_avail ? w.audio_uk_url : '') : (w.audio_us_avail ? w.audio_us_url : '')
      const url = rel ? mediaUrl(rel) : wordAudioUrl(w.term, accent)
      this.playUrl(url, 'word-' + w.term)
    },
    playQuickAudio(accent) {
      const d = this.popup.data
      if (!d) return
      const rel = accent === 'uk' ? (d.audio_uk_avail ? d.audio_uk_url : '') : (d.audio_us_avail ? d.audio_us_url : '')
      const url = rel ? mediaUrl(rel) : wordAudioUrl(d.term, accent)
      this.playUrl(url, 'quick-' + accent)
    },
    async openWord(item, sentence) {
      const term = (item && item.term) || ''
      if (!term) return
      this.popup = {
        visible: true, loading: true, error: '', term,
        type: (item && item.item_type) || 'word', data: null,
        sentence: sentence || null, adding: false,
      }
      try {
        const data = await api.wordQuick(term, {
          videoId: this.id,
          type: this.popup.type,
          contextEn: sentence ? sentence.text_en : '',
        })
        if (this.popup.term !== term) return
        this.popup.data = data
        if (data.audio_us_url && data.audio_us_avail !== false) this.playUrl(mediaUrl(data.audio_us_url), 'quick-us')
      } catch (err) {
        if (this.popup.term === term) this.popup.error = err.message || '查询失败，请稍后重试'
      } finally {
        if (this.popup.term === term) this.popup.loading = false
      }
    },
    closePopup() {
      if (this.audio) { try { this.audio.stop() } catch (e) { /* noop */ } }
      this.popup.visible = false
      this.playingKey = ''
    },
    async addPopupToWordbook() {
      const d = this.popup.data
      if (!d || d.in_wordbook || this.popup.adding) return
      this.popup.adding = true
      try {
        const payload = {
          term: d.term || d.audio_term || this.popup.term,
          item_type: d.item_type || this.popup.type || 'word',
          ipa: d.ipa || '',
          meaning_zh: d.meaning_zh || '',
          en_def: d.en_def || '',
          usage_pattern: d.usage_pattern || '',
          level: d.level || '',
          cet_tags: Array.isArray(d.cet_tags) ? d.cet_tags : [],
          source_video_id: this.id,
          source_title: this.video ? this.video.title : '',
        }
        const res = await api.addToWordbook(payload)
        d.in_wordbook = true
        const key = String(payload.term || '').toLowerCase()
        for (const w of this.allWords) {
          if (String(w.term || '').toLowerCase() === key) w.in_wordbook = true
        }
        for (const s of this.sentences) {
          for (const t of s.terms || []) {
            if (String(t.term || '').toLowerCase() === key) t.in_wordbook = true
          }
        }
        uni.showToast({ title: res && res.added ? '已加入单词本' : '单词本里已有该词', icon: 'none' })
      } catch (err) {
        uni.showToast({ title: err.message || '加入失败', icon: 'none' })
      } finally {
        this.popup.adding = false
      }
    },
  },
}
</script>

<style scoped>
.detail-page { padding-bottom: 80rpx; }
.small-btn { margin-top: 20rpx; padding: 12rpx 30rpx; font-size: 24rpx; }
.head { margin-bottom: 18rpx; }
.title { font-size: 36rpx; font-weight: 800; line-height: 1.35; }
.meta { margin-top: 10rpx; }
.meta .badge { margin-right: 8rpx; }
.note { margin-top: 14rpx; background: #fff7e8; color: #8a5a22; padding: 16rpx 20rpx; border-radius: 16rpx; line-height: 1.6; }
.player-card { padding: 16rpx; margin-bottom: 20rpx; }
.video-wrap { position: relative; border-radius: 18rpx; overflow: hidden; background: #0d211e; }
.video { width: 100%; height: 400rpx; display: block; background: #0d211e; }
.hs-mask { position: absolute; left: 0; right: 0; bottom: 0; z-index: 2; pointer-events: none; display: none; background: linear-gradient(to top, rgba(8, 20, 18, 0.5) 0%, rgba(8, 20, 18, 0.36) 72%, rgba(8, 20, 18, 0.08) 100%); backdrop-filter: blur(16px) saturate(0.45) brightness(0.82); -webkit-backdrop-filter: blur(16px) saturate(0.45) brightness(0.82); }
.hs-mask.show { display: block; }
.hs-mask-cover { position: absolute; left: 0; right: 0; bottom: 0; background-color: rgba(8, 20, 18, 0.92); }
.hs-row { padding: 18rpx 6rpx 4rpx; }
.hs-slider { padding: 0 6rpx; }
.hs-pct { width: 64rpx; text-align: right; }
.toolbar { padding: 20rpx; margin-bottom: 20rpx; }
.seg { display: flex; background: #f0f5ee; border-radius: 16rpx; padding: 6rpx; }
.seg-item { flex: 1; text-align: center; padding: 14rpx 0; border-radius: 12rpx; font-size: 26rpx; font-weight: 700; color: #6f837d; }
.seg-item.active { background: #ffffff; color: #143b34; box-shadow: 0 4rpx 12rpx rgba(20, 59, 52, 0.08); }
.sent-card { padding: 22rpx; margin-bottom: 16rpx; }
.sent-card.playing { border: 2rpx solid #c9ee6b; background: #fbfff2; }
.sent-idx { width: 44rpx; height: 44rpx; border-radius: 50%; background: #eef4ec; color: #2c5c50; font-size: 22rpx; font-weight: 800; display: inline-flex; align-items: center; justify-content: center; }
.play-chip { margin-left: 14rpx; font-size: 22rpx; font-weight: 700; color: #2c5c50; background: #eef4ec; padding: 4rpx 14rpx; border-radius: 999rpx; }
.sent-en { margin-top: 14rpx; font-size: 30rpx; font-weight: 600; line-height: 1.5; }
.sent-zh { margin-top: 8rpx; font-size: 25rpx; color: #556a63; line-height: 1.55; }
.terms { margin-top: 12rpx; }
.term-chip { font-size: 22rpx; color: #2c5c50; background: #f0f6ee; border-radius: 10rpx; padding: 4rpx 12rpx; margin: 0 8rpx 8rpx 0; }
.word-row { padding: 22rpx; margin-bottom: 16rpx; }
.word-term { font-size: 32rpx; font-weight: 800; }
.ipa { margin-top: 4rpx; }
.meaning { margin-top: 6rpx; color: #40564f; }
.play-dot { width: 68rpx; height: 68rpx; border-radius: 50%; background: #143b34; color: #ffffff; display: flex; align-items: center; justify-content: center; font-size: 24rpx; margin-left: 18rpx; flex: none; }
.modal-mask { position: fixed; left: 0; right: 0; top: 0; bottom: 0; background: rgba(8, 20, 18, 0.55); z-index: 99; display: flex; align-items: flex-end; }
.modal { width: 100%; border-radius: 32rpx 32rpx 0 0; padding: 32rpx 30rpx 48rpx; max-height: 78vh; overflow-y: auto; }
.modal-term { font-size: 42rpx; font-weight: 800; }
.close-btn { width: 56rpx; height: 56rpx; border-radius: 50%; background: #f0f5ee; color: #40564f; display: flex; align-items: center; justify-content: center; font-size: 26rpx; }
.modal-box { padding: 40rpx 0; text-align: center; color: #6f837d; }
.audio-row { margin: 20rpx 0 12rpx; }
.sm-btn { padding: 10rpx 26rpx; font-size: 24rpx; margin-right: 14rpx; }
.modal-meaning { font-size: 30rpx; font-weight: 600; line-height: 1.55; }
.choice-chip { padding: 12rpx 26rpx; border-radius: 999rpx; background: #f4f7f2; border: 2rpx solid #e1e9e3; font-size: 25rpx; font-weight: 700; color: #40564f; margin: 0 12rpx 12rpx 0; }
.choice-chip.active { background: #143b34; color: #ffffff; border-color: #143b34; }
.skip-btn-text { color: #6f837d; font-size: 24rpx; text-decoration: underline; }
.context { margin-top: 18rpx; background: #f4f7f2; border-radius: 14rpx; padding: 16rpx 18rpx; line-height: 1.55; }
.add-btn { margin-top: 28rpx; }
</style>
