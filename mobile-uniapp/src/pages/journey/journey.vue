<template>
  <view class="page journey-page">
    <!-- 加载 / 错误 -->
    <view v-if="mode === 'loading'" class="empty">
      <view class="spinner"></view>
      <view style="margin-top: 16rpx">正在进入精听之旅…</view>
    </view>
    <view v-else-if="error" class="empty">
      <view class="bold">{{ error }}</view>
      <button class="btn ghost small-btn" @tap="loadState">重新加载</button>
    </view>

    <template v-else-if="state">
      <!-- 顶部进度 -->
      <view class="top card">
        <view class="row between">
          <view class="grow">
            <view class="tiny muted">英语精听之旅 · {{ state.video && state.video.title }}</view>
            <view class="stage-name">{{ stageLabel }}</view>
          </view>
          <button class="exit-btn" @tap="leave">退出</button>
        </view>
        <view class="steps">
          <view v-for="(st, i) in stageSteps" :key="st.key" class="step">
            <view class="step-dot" :class="{ done: i < stageIndex, active: i === stageIndex }">{{ i < stageIndex ? '✓' : i + 1 }}</view>
            <text class="step-label" :class="{ active: i === stageIndex }">{{ st.label }}</text>
          </view>
        </view>
      </view>

      <!-- ============ 听力考试 ============ -->
      <template v-if="mode === 'listening'">
        <view class="card quiz">
          <view class="row between">
            <view>
              <text class="badge">第 {{ listeningStats.passed + listeningStats.failed + 1 }} / {{ state.total_words }} 词</text>
              <text class="tiny muted" style="margin-left: 12rpx">听出来了 {{ listeningStats.passed }} · 没听对 {{ listeningStats.failed }}</text>
            </view>
            <text class="skip-link" @tap="skipCurrentStage">跳过听力</text>
          </view>
          <view class="quiz-hint small muted">只听发音，判断刚才听出来了吗？先点「查看答案」核对，再选择。</view>

          <view class="audio-orb" @tap="playCurrentWordAudio">
            <view class="orb-icon">▶</view>
            <text class="orb-tip">{{ audioTip }}</text>
          </view>

          <view v-if="!listenRevealed" class="reveal-wrap">
            <button class="btn ghost block" @tap="revealListening">查看答案</button>
          </view>
          <view v-else class="answer-box">
            <view class="term-big">{{ currentWord && currentWord.term }}</view>
            <view v-if="currentWord && currentWord.ipa" class="ipa muted">{{ currentWord.ipa }}</view>
            <view class="meaning">{{ (currentWord && currentWord.meaning_zh) || '' }}</view>
            <view class="row choice-row">
              <button class="btn yes grow" :disabled="busy" @tap="answerListening(true)">✓ 听出来了</button>
              <button class="btn no grow" :disabled="busy" @tap="answerListening(false)">✕ 没听对</button>
            </view>
          </view>
        </view>
      </template>

      <!-- ============ 单词背诵 ============ -->
      <template v-else-if="mode === 'recognition' || mode === 'recognition-reveal'">
        <view v-if="mode === 'recognition'" class="card quiz">
          <view class="row between">
            <view>
              <text class="badge">第 {{ recognitionStats.passed + recognitionStats.failed + 1 }} / {{ state.total_words }} 词</text>
              <text class="tiny muted" style="margin-left: 12rpx">认识 {{ recognitionStats.passed }} · 不认识 {{ recognitionStats.failed }}</text>
            </view>
            <text class="skip-link" @tap="skipCurrentStage">跳过单词</text>
          </view>
          <view class="quiz-hint small muted">看到单词拼写，判断你是否认识它（不播放发音）。</view>
          <view class="term-huge">{{ currentWord && currentWord.term }}</view>
          <view class="row choice-row">
            <button class="btn yes grow" :disabled="busy" @tap="answerRecognition(true)">✓ 认识</button>
            <button class="btn no grow" :disabled="busy" @tap="answerRecognition(false)">✕ 不认识</button>
          </view>
        </view>

        <view v-else class="card quiz">
          <text class="badge warn">不认识 · 看看答案</text>
          <view class="term-big" style="margin-top: 18rpx">{{ revealWord && revealWord.term }}</view>
          <view v-if="revealWord && revealWord.ipa" class="ipa muted">{{ revealWord.ipa }}</view>
          <view class="meaning">{{ (revealWord && revealWord.meaning_zh) || '' }}</view>
          <view v-if="revealWord && revealWord.en_def" class="small muted" style="margin-top: 12rpx">{{ revealWord.en_def }}</view>
          <view class="row" style="margin-top: 18rpx">
            <button class="btn ghost sm-btn" @tap="playRevealAudio('us')">美音</button>
            <button class="btn ghost sm-btn" style="margin-left: 12rpx" @tap="playRevealAudio('uk')">英音</button>
          </view>
          <view class="tiny muted" style="margin-top: 16rpx">已自动加入单词本，本轮末尾会再出现一次，直到记住为止。</view>
          <button class="btn block" style="margin-top: 22rpx" @tap="backToRecognition">知道了，继续</button>
        </view>
      </template>

      <!-- ============ 无字幕精听 ============ -->
      <template v-else-if="mode === 'video'">
        <view class="card video-card">
          <view class="row between">
            <view class="grow">
              <view class="video-title">{{ videoStepTitle }}</view>
              <view class="tiny muted">{{ videoStepDesc }}</view>
            </view>
            <text class="skip-link" @tap="skipVideoStep">跳过本步</text>
          </view>

          <view class="video-wrap">
            <video id="jVideo" class="video" :src="videoSrc" :poster="videoPoster" :playback-rate="videoRate" controls object-fit="contain">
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
              <view class="tiny muted">字幕压在画面里时，底部盖一条模糊蒙版（只听不看）</view>
            </view>
            <switch :checked="hsOn" color="#143b34" style="transform: scale(0.72)" @change="onHsToggle" />
          </view>
          <view v-if="hsOn" class="row hs-slider">
            <slider class="grow" :value="hsH" :min="6" :max="40" activeColor="#143b34" backgroundColor="#dfe9e1" block-size="14" @change="onHsHeight" />
            <text class="tiny bold" style="width: 56rpx; text-align: right">{{ hsH }}%</text>
          </view>

          <view class="row" style="margin-top: 18rpx">
            <button class="btn grow" :disabled="busy" @tap="completeVideoStep(false)">听完了，继续</button>
            <button class="btn ghost" style="margin-left: 14rpx" :disabled="busy" @tap="completeVideoStep(true)">跳过</button>
          </view>
        </view>
      </template>

      <!-- ============ 逐句精听 ============ -->
      <template v-else-if="mode === 'video-sentence'">
        <view class="card quiz">
          <view class="row between">
            <text class="badge">逐句精听 · 第 {{ clipIdx + 1 }} / {{ sentenceTotal }} 句</text>
            <text class="skip-link" @tap="skipRemainingSentences">跳过剩余逐句</text>
          </view>
          <view class="progress-line"><view class="progress-inner" :style="{ width: sentencePct + '%' }"></view></view>

          <view class="sentence-quiz-box">
            <view v-if="!sentenceRevealed" class="sentence-masked">
              <view class="mask-icon">🎧</view>
              <view class="bold">先专心听本句，再点「显示原文与翻译」核对</view>
              <view class="tiny muted">听不清可以按 0.75× / 1.0× 反复重播</view>
            </view>
            <view v-else>
              <view class="sent-en">{{ currentSentence && currentSentence.text_en }}</view>
              <view v-if="currentSentence && currentSentence.text_zh" class="sent-zh">{{ currentSentence.text_zh }}</view>
            </view>
          </view>

          <view class="row center-row">
            <button class="btn ghost sm-btn" @tap="playClipAtRate(1)">▶ 1.0× 播放</button>
            <button class="btn ghost sm-btn" style="margin-left: 12rpx" @tap="playClipAtRate(0.75)">0.75× 慢速</button>
          </view>
          <view class="row" style="margin-top: 20rpx">
            <button class="btn ghost grow" @tap="toggleSentenceReveal">{{ sentenceRevealed ? '隐藏原文' : '显示原文与翻译' }}</button>
            <button class="btn grow" style="margin-left: 14rpx" :disabled="busy" @tap="nextSentence">
              {{ clipIdx + 1 >= sentenceTotal ? '完成逐句' : '下一句' }}
            </button>
          </view>
          <view class="tiny muted" style="margin-top: 16rpx">你已经听懂了吗？点「下一句」继续；也可以随时「显示原文与翻译」核对。</view>
        </view>
      </template>

      <!-- ============ 英文复述 ============ -->
      <template v-else-if="mode === 'summary'">
        <view class="card">
          <view class="video-title">最后一步：用英文复述你听到的内容</view>
          <view class="small muted" style="margin-top: 8rpx">试着用 3~5 句英文概括这节视频讲了什么，提交后会给出关键点反馈。</view>
          <textarea class="summary-input" v-model="summaryText" placeholder="This talk is mainly about…" maxlength="4000" auto-height />
          <view class="tiny muted" style="margin-top: 6rpx">{{ summaryWordCount }} words</view>
          <view v-if="summaryError" class="error-text">{{ summaryError }}</view>
          <button class="btn block" style="margin-top: 22rpx" :disabled="summarySubmitting" @tap="submitSummary">
            {{ summarySubmitting ? '正在评分…' : '提交复述' }}
          </button>
          <view class="row" style="margin-top: 14rpx; justify-content: center">
            <text class="skip-link" @tap="skipCurrentStage">跳过复述，直接完成</text>
          </view>
        </view>
      </template>

      <!-- ============ 完成 ============ -->
      <template v-else-if="mode === 'done'">
        <view class="card done-card">
          <view class="medal">🏅</view>
          <view class="done-title">本节精听完成！</view>
          <view class="small muted" style="margin-top: 8rpx">{{ doneSummary }}</view>
          <view class="done-stats">
            <view class="dstat"><text class="dnum">{{ doneStats.listening_passed ?? '—' }}</text><text class="dlbl">听出</text></view>
            <view class="dstat"><text class="dnum">{{ doneStats.recognition_passed ?? '—' }}</text><text class="dlbl">记住</text></view>
            <view class="dstat"><text class="dnum">{{ doneStats.sentences_total ?? sentenceTotal }}</text><text class="dlbl">句子</text></view>
          </view>
        </view>

        <view v-if="missingWords.length" class="card next-card">
          <view class="row between">
            <view class="grow">
              <view class="bold">还有 {{ missingWords.length }} 个词没进单词本</view>
              <view class="tiny muted">一键把本课重点词加入单词本，之后在单词本里复习。</view>
            </view>
            <button class="btn ghost sm-btn" :disabled="addingMissing" @tap="addMissingWords">{{ addingMissing ? '加入中…' : '全部加入' }}</button>
          </view>
        </view>

        <view class="row" style="margin-top: 22rpx">
          <button class="btn ghost grow" @tap="goCourse">返回课程</button>
          <button class="btn grow" style="margin-left: 14rpx" :disabled="busy" @tap="restartJourney">再练一遍</button>
        </view>
      </template>
    </template>

    <!-- 过渡提示 -->
    <view v-if="flashText" class="flash-mask">
      <view class="flash-box">
        <view class="flash-title">{{ flashText }}</view>
        <view class="flash-sub">{{ flashSub }}</view>
      </view>
    </view>
  </view>
</template>

<script>
import { api } from '../../utils/request.js'
import { mediaUrl, wordAudioUrl } from '../../utils/media.js'

const HS_ON_KEY = 'lingua_hardsub_mask'
const HS_H_KEY = 'lingua_hardsub_h'
const STAGE_STEPS = [
  { key: 'listening', label: '听力考试' },
  { key: 'recognition', label: '单词背诵' },
  { key: 'video', label: '无字幕精听' },
  { key: 'summary', label: '英文复述' },
  { key: 'done', label: '完成' },
]

export default {
  data() {
    return {
      sessionId: '',
      loading: true,
      error: '',
      state: null,
      mode: 'loading',
      busy: false,
      audio: null,
      audioTip: '点击播放发音',
      listenRevealed: false,
      revealWord: null,
      videoRate: 1,
      videoStep: 'blind_1x',
      clipIdx: 0,
      sentenceRevealed: false,
      summaryText: '',
      summarySubmitting: false,
      summaryError: '',
      flashText: '',
      flashSub: '',
      flashTimer: null,
      hsOn: false,
      hsH: 10,
      addingMissing: false,
    }
  },
  computed: {
    stageSteps() { return STAGE_STEPS },
    stageIndex() {
      const s = this.state
      if (!s) return 0
      if (s.status === 'completed' || s.stage === 'done') return 4
      return Math.max(0, STAGE_STEPS.findIndex((x) => x.key === s.stage))
    },
    stageLabel() {
      const s = this.state
      if (!s) return ''
      if (s.status === 'completed' || s.stage === 'done') return '已完成'
      const m = { listening: '① 听力考试', recognition: '② 单词背诵', video: '③ 无字幕精听', summary: '④ 英文复述' }
      return m[s.stage] || s.stage_label || ''
    },
    listeningStats() {
      const l = (this.state && this.state.listening) || {}
      return { passed: l.passed || 0, failed: l.failed || 0 }
    },
    recognitionStats() {
      const r = (this.state && this.state.recognition) || {}
      return { passed: r.passed || 0, failed: r.failed || 0 }
    },
    currentWord() {
      const s = this.state
      if (!s) return null
      if (this.mode === 'listening') return (s.listening && s.listening.current) || null
      if (this.mode === 'recognition') return (s.recognition && s.recognition.current) || null
      return null
    },
    videoStepTitle() {
      const m = { blind_1x: '① 盲听 · 1.0×', blind_075x: '② 慢听 · 0.75×', full_1x: '④ 全片回顾 · 1.0×' }
      return m[this.videoStep] || '无字幕精听'
    },
    videoStepDesc() {
      const m = {
        blind_1x: '完整听一遍原速视频。听不清的地方先放过，不要暂停。字幕已关闭，硬字幕可开启遮挡条。',
        blind_075x: '0.75× 慢速再听一遍，抓住关键词和连读；觉得适应了可直接跳过。',
        full_1x: '最后一遍完整回顾，感受自己比第一遍多听懂了多少。听完后进入英文复述。',
      }
      return m[this.videoStep] || ''
    },
    videoSrc() {
      const s = this.state
      if (!s) return ''
      const pb = s.playback || {}
      return mediaUrl(pb.video_url || (s.video && s.video.video_url) || '')
    },
    videoPoster() {
      return this.state && this.state.video ? mediaUrl(this.state.video.thumbnail_url) : ''
    },
    sentences() {
      return (this.state && this.state.sentences) || []
    },
    sentenceTotal() {
      if (!this.state) return 0
      const sp = (this.state.video_progress && this.state.video_progress.sentence) || {}
      return Math.max(this.sentences.length, Number(sp.total) || 0)
    },
    currentSentence() {
      return this.sentences[this.clipIdx] || null
    },
    sentencePct() {
      const sp = (this.state && this.state.video_progress && this.state.video_progress.sentence) || {}
      const done = (sp.completed || []).length
      return Math.min(100, Math.round((done / Math.max(1, this.sentenceTotal)) * 100))
    },
    summaryWordCount() {
      const text = String(this.summaryText || '').trim()
      return text ? text.split(/\s+/).length : 0
    },
    doneStats() {
      return (this.state && this.state.stats) || {}
    },
    doneSummary() {
      const st = this.doneStats
      const medal = this.state && this.state.medal
      if (medal && medal.title) return `${medal.title} · ${medal.desc || ''}`
      return `听力听出 ${st.listening_passed ?? 0} 词 · 背诵通过 ${st.recognition_passed ?? 0} 词`
    },
    missingWords() {
      if (!this.state || !this.state.words) return []
      return this.state.words.filter((w) => !w.in_wordbook)
    },
  },
  onLoad(query) {
    this.sessionId = decodeURIComponent((query && query.id) || '')
    try {
      this.hsOn = uni.getStorageSync(HS_ON_KEY) === '1'
      const h = Number(uni.getStorageSync(HS_H_KEY))
      this.hsH = Number.isFinite(h) && h >= 6 && h <= 40 ? h : 10
    } catch (e) { /* noop */ }
    this.audio = uni.createInnerAudioContext()
    this.audio.onPlay(() => { this.audioTip = '正在播放…' })
    this.audio.onEnded(() => { this.audioTip = '点击再听一遍' })
    this.audio.onStop(() => { this.audioTip = '点击播放发音' })
    this.audio.onError(() => {
      this.audioTip = '播放失败，点此重试'
    })
    this.loadState()
  },
  onUnload() {
    if (this.flashTimer) clearTimeout(this.flashTimer)
    if (this.audio) { try { this.audio.stop(); this.audio.destroy() } catch (e) { /* noop */ } }
  },
  methods: {
    // ---------------- 基础：状态加载与同步 ----------------
    async loadState(silent) {
      if (!silent) { this.mode = 'loading'; this.error = '' }
      try {
        const state = await api.journey(this.sessionId)
        this.applyState(state)
      } catch (err) {
        if (silent) return
        this.error = err.message || '学习记录加载失败'
        this.mode = 'error'
      }
    },
    async syncAfterConflict() {
      try {
        const state = await api.journey(this.sessionId)
        this.busy = false
        this.applyState(state)
        uni.showToast({ title: '检测到另一台设备已更新进度，已同步到最新阶段', icon: 'none', duration: 2600 })
      } catch (e) {
        this.busy = false
      }
    },
    async handleError(err) {
      this.busy = false
      if (err && (err.status === 409 || err.status === 410)) {
        await this.syncAfterConflict()
        return
      }
      uni.showToast({ title: (err && err.message) || '操作失败，请重试', icon: 'none', duration: 2600 })
    },
    applyState(state) {
      if (!state) return
      const prevStage = this.state && this.state.stage
      const prevSub = this.state && this.state.video_substep
      this.state = state
      if (state.video) uni.setNavigationBarTitle({ title: `${state.video.title || '精听'} · 精听之旅` })
      if (state.status === 'completed' || state.stage === 'done') {
        this.mode = 'done'
        return
      }
      if (state.stage === 'listening') {
        const cur = state.listening && state.listening.current
        if (cur && (!this.currentWord || this.currentWord.id !== cur.id || this.mode !== 'listening')) {
          this.listenRevealed = false
          this.audioTip = '点击播放发音'
        }
        this.mode = 'listening'
        if (cur && this.mode === 'listening') setTimeout(() => this.playCurrentWordAudio(), 350)
        return
      }
      if (state.stage === 'recognition') {
        if (!state.recognition || !state.recognition.current) {
          // 理论上不会出现；重新拉一次状态
          this.loadState(true)
          return
        }
        this.mode = 'recognition'
        return
      }
      if (state.stage === 'video') {
        const sub = state.video_substep || 'blind_1x'
        this.videoStep = sub
        this.videoRate = sub === 'blind_075x' ? 0.75 : 1
        if (sub === 'sentence') {
          this.clipIdx = this.firstIncompleteSentence()
          this.sentenceRevealed = false
          this.mode = 'video-sentence'
        } else {
          this.mode = 'video'
        }
        return
      }
      if (state.stage === 'summary') {
        this.mode = 'summary'
        this.summaryError = ''
      }
    },
    firstIncompleteSentence() {
      const sp = (this.state && this.state.video_progress && this.state.video_progress.sentence) || {}
      const done = new Set(sp.completed || [])
      for (let i = 0; i < this.sentences.length; i++) {
        if (!done.has(i)) return i
      }
      return 0
    },
    showFlash(text, sub, ms = 1100) {
      this.flashText = text
      this.flashSub = sub || ''
      if (this.flashTimer) clearTimeout(this.flashTimer)
      this.flashTimer = setTimeout(() => { this.flashText = ''; this.flashSub = '' }, ms)
    },
    // ---------------- 音频 ----------------
    playAudio(url, tip) {
      if (!url || !this.audio) return
      this.audioTip = tip || '正在播放…'
      try {
        this.audio.stop()
      } catch (e) { /* noop */ }
      this.audio.src = url
      this.audio.play()
    },
    wordAudioSrc(w) {
      const rel = (w.audio_us_avail ? w.audio_us_url : '') || (w.audio_uk_avail ? w.audio_uk_url : '')
      return rel ? mediaUrl(rel) : wordAudioUrl(w.term, 'us')
    },
    playCurrentWordAudio() {
      const w = this.currentWord
      if (!w) return
      this.playAudio(this.wordAudioSrc(w), '正在播放…')
    },
    playRevealAudio(accent) {
      const w = this.revealWord
      if (!w) return
      const rel = accent === 'uk' ? (w.audio_uk_avail ? w.audio_uk_url : '') : (w.audio_us_avail ? w.audio_us_url : '')
      const url = rel ? mediaUrl(rel) : wordAudioUrl(w.term, accent)
      this.playAudio(url)
    },
    playClipAtRate(rate) {
      const s = this.currentSentence
      if (!s) return
      const url = mediaUrl(s.clip_url)
      if (!url || !this.audio) return
      try { this.audio.stop() } catch (e) { /* noop */ }
      try { this.audio.playbackRate = rate } catch (e) { /* noop */ }
      this.audio.src = url
      this.audio.play()
    },
    // ---------------- 听力考试 ----------------
    revealListening() {
      this.listenRevealed = true
    },
    async answerListening(passed) {
      const w = this.currentWord
      if (!w || this.busy) return
      this.busy = true
      if (this.audio) { try { this.audio.stop() } catch (e) { /* noop */ } }
      try {
        const resp = await api.answerJourney(this.sessionId, 'listening', w.id, passed)
        this.busy = false
        const st = resp.state
        if (resp.stage_changed) {
          this.showFlash('听力考试完成', '接下来进入单词背诵', 900)
          this.applyState(st)
          return
        }
        let msg = '听出来了！'
        let sub = '这个词本轮不再出现'
        if (resp.passed && resp.correct && (resp.repeat_remaining || 0) > 0) {
          msg = '听出来了，再巩固一次'
          sub = `还要再听对 ${resp.repeat_remaining} 次才算通过`
        } else if (!resp.correct) {
          msg = '没听对'
          sub = `${resp.auto_added_to_wordbook ? '已默认加入单词本' : '已在单词本中'} · 本轮会再出现`
        }
        this.listenRevealed = false
        this.applyState(st)
        this.showFlash(msg, sub, 900)
      } catch (err) {
        await this.handleError(err)
      }
    },
    // ---------------- 单词背诵 ----------------
    async answerRecognition(passed) {
      const w = this.currentWord
      if (!w || this.busy) return
      this.busy = true
      try {
        const resp = await api.answerJourney(this.sessionId, 'recognition', w.id, passed)
        this.busy = false
        if (!resp.passed) {
          this.revealWord = resp.revealed_word || w
          this.state = resp.state
          this.mode = 'recognition-reveal'
          setTimeout(() => this.playRevealAudio('us'), 250)
          return
        }
        if (resp.stage_changed) {
          this.showFlash('单词背诵完成', '接下来进入无字幕精听', 900)
          this.applyState(resp.state)
          return
        }
        this.applyState(resp.state)
        this.showFlash('认识！', '这个词本轮不再出现', 650)
      } catch (err) {
        await this.handleError(err)
      }
    },
    backToRecognition() {
      if (this.audio) { try { this.audio.stop() } catch (e) { /* noop */ } }
      this.revealWord = null
      this.applyState(this.state)
    },
    // ---------------- 无字幕精听 ----------------
    async completeVideoStep(skipped) {
      if (this.busy) return
      this.busy = true
      try {
        const state = await api.videoStep(this.sessionId, { step: this.videoStep, skipped: !!skipped })
        this.busy = false
        const prev = this.videoStep
        this.applyState(state)
        if (state.stage === 'summary') {
          this.showFlash('无字幕精听完成', '最后用英文复述一遍吧', 900)
        } else if (prev === 'blind_1x') {
          this.showFlash('盲听完成', '进入 0.75× 慢听', 800)
        } else if (prev === 'blind_075x') {
          this.showFlash('慢听完成', '进入逐句精听', 800)
        } else if (prev === 'sentence') {
          this.showFlash('逐句精听完成', '进入全片回顾', 800)
        }
      } catch (err) {
        await this.handleError(err)
      }
    },
    skipVideoStep() {
      uni.showModal({
        title: '跳过这一步？',
        content: '跳过不会影响后面的学习环节，之后也可以在课程页重新开始再练一遍。',
        confirmText: '跳过',
        success: (res) => { if (res.confirm) this.completeVideoStep(true) },
      })
    },
    toggleSentenceReveal() { this.sentenceRevealed = !this.sentenceRevealed },
    async nextSentence() {
      if (this.busy) return
      const idx = this.clipIdx
      this.busy = true
      if (this.audio) { try { this.audio.stop() } catch (e) { /* noop */ } }
      try {
        const state = await api.videoStep(this.sessionId, { step: 'sentence', sentence_index: idx, skipped: false })
        this.busy = false
        this.applyState(state)
      } catch (err) {
        await this.handleError(err)
      }
    },
    skipRemainingSentences() {
      uni.showModal({
        title: '跳过剩余逐句？',
        content: '剩下的句子会标记为已完成，直接进入全片回顾。',
        confirmText: '跳过',
        success: async (res) => {
          if (!res.confirm || this.busy) return
          this.busy = true
          try {
            const state = await api.videoStep(this.sessionId, { step: 'sentence', skipped: true, skip_remaining: true })
            this.busy = false
            this.applyState(state)
          } catch (err) { await this.handleError(err) }
        },
      })
    },
    // ---------------- 复述与完成 ----------------
    async submitSummary() {
      if (this.summarySubmitting) return
      const text = String(this.summaryText || '').trim()
      const words = text ? text.split(/\s+/).filter(Boolean) : []
      if (words.length < 5) {
        this.summaryError = '请用英文至少输入 5 个单词的复述内容（例如：This talk is mainly about…）。'
        return
      }
      this.summarySubmitting = true
      this.summaryError = ''
      try {
        const state = await api.submitSummary(this.sessionId, { text, used_voice: false, transcript: null })
        this.summarySubmitting = false
        this.applyState(state)
        uni.showToast({ title: '精听完成，奖章已点亮！', icon: 'success' })
      } catch (err) {
        this.summarySubmitting = false
        if (err && (err.status === 409 || err.status === 410)) { await this.syncAfterConflict(); return }
        this.summaryError = err.message || '提交失败，请稍后重试'
      }
    },
    async addMissingWords() {
      if (this.addingMissing || !this.state) return
      const ids = this.missingWords.map((w) => w.id)
      if (!ids.length) return
      this.addingMissing = true
      try {
        const resp = await api.addVideoWords(this.state.video_id, ids)
        for (const w of this.state.words) w.in_wordbook = true
        uni.showToast({ title: `已加入单词本：新增 ${resp.added} 个`, icon: 'none' })
      } catch (err) {
        uni.showToast({ title: err.message || '加入失败', icon: 'none' })
      } finally {
        this.addingMissing = false
      }
    },
    async restartJourney() {
      if (this.busy || !this.state) return
      this.busy = true
      try {
        const s = this.state
        const session = await api.startJourney(s.video_id, {
          levels: s.levels && s.levels.length ? s.levels : [s.level],
          level: s.level,
          segment: s.segment ? s.segment.index : null,
          restart: true,
          limit: s.round_limit === 'all' ? 'all' : (Number(s.round_limit) || 12),
        })
        this.busy = false
        uni.redirectTo({ url: `/pages/journey/journey?id=${encodeURIComponent(session.session_id)}` })
      } catch (err) {
        await this.handleError(err)
      }
    },
    // ---------------- 跳过阶段 / 退出 / 硬字幕 ----------------
    skipCurrentStage() {
      const stage = this.state && this.state.stage
      if (!stage || !['listening', 'recognition', 'video', 'summary'].includes(stage)) return
      const names = { listening: '听力考试', recognition: '单词背诵', video: '无字幕精听', summary: '英文复述' }
      uni.showModal({
        title: `跳过${names[stage]}？`,
        content: '跳过后不会影响后面的学习环节；之后也可以在课程页重新开始再练一遍。',
        confirmText: '跳过',
        success: async (res) => {
          if (!res.confirm || this.busy) return
          this.busy = true
          if (this.audio) { try { this.audio.stop() } catch (e) { /* noop */ } }
          try {
            const state = await api.skipStage(this.sessionId, stage)
            this.busy = false
            this.applyState(state)
          } catch (err) { await this.handleError(err) }
        },
      })
    },
    leave() {
      if (this.state && this.state.video_id) {
        uni.redirectTo({ url: `/pages/video/detail?id=${encodeURIComponent(this.state.video_id)}` })
      } else {
        uni.navigateBack()
      }
    },
    goCourse() {
      const id = this.state && this.state.video_id
      if (id) uni.redirectTo({ url: `/pages/video/detail?id=${encodeURIComponent(id)}` })
      else uni.switchTab({ url: '/pages/index/index' })
    },
    onHsToggle(e) {
      this.hsOn = !!e.detail.value
      try { uni.setStorageSync(HS_ON_KEY, this.hsOn ? '1' : '0') } catch (err) { /* noop */ }
    },
    onHsHeight(e) {
      this.hsH = Math.max(6, Math.min(40, Number(e.detail.value) || 10))
      try { uni.setStorageSync(HS_H_KEY, this.hsH) } catch (err) { /* noop */ }
    },
  },
}
</script>

<style scoped>
.journey-page { padding-bottom: 80rpx; }
.small-btn { margin-top: 20rpx; padding: 12rpx 30rpx; font-size: 24rpx; }
.top { padding: 24rpx; margin-bottom: 20rpx; }
.stage-name { font-size: 34rpx; font-weight: 800; margin-top: 4rpx; }
.exit-btn { font-size: 24rpx; color: #6f837d; padding: 8rpx 16rpx; background: #f0f5ee; border-radius: 999rpx; }
.steps { display: flex; justify-content: space-between; margin-top: 22rpx; }
.step { display: flex; flex-direction: column; align-items: center; flex: 1; }
.step-dot { width: 44rpx; height: 44rpx; border-radius: 50%; background: #eef4ec; color: #6f837d; font-size: 22rpx; font-weight: 800; display: flex; align-items: center; justify-content: center; }
.step-dot.done { background: #143b34; color: #ffffff; }
.step-dot.active { background: #c9ee6b; color: #143b34; }
.step-label { font-size: 20rpx; color: #8a9a94; margin-top: 6rpx; }
.step-label.active { color: #143b34; font-weight: 700; }
.quiz { padding: 28rpx; margin-bottom: 20rpx; }
.quiz-hint { margin: 14rpx 0 8rpx; line-height: 1.55; }
.skip-link { color: #8a9a94; font-size: 24rpx; text-decoration: underline; padding: 6rpx 0; }
.audio-orb { margin: 28rpx auto 22rpx; width: 190rpx; height: 190rpx; border-radius: 50%; background: linear-gradient(140deg, #143b34, #235f52); color: #ffffff; display: flex; flex-direction: column; align-items: center; justify-content: center; box-shadow: 0 12rpx 30rpx rgba(20, 59, 52, 0.25); }
.audio-orb:active { opacity: 0.85; }
.orb-icon { font-size: 54rpx; line-height: 1; margin-bottom: 8rpx; }
.orb-tip { font-size: 21rpx; color: #c9ee6b; }
.reveal-wrap { margin-top: 12rpx; }
.answer-box { margin-top: 8rpx; text-align: center; }
.term-big { font-size: 48rpx; font-weight: 800; letter-spacing: 1rpx; margin-top: 16rpx; }
.term-huge { font-size: 76rpx; font-weight: 800; text-align: center; margin: 50rpx 0 56rpx; letter-spacing: 2rpx; }
.ipa { margin-top: 6rpx; font-size: 26rpx; }
.meaning { margin-top: 14rpx; font-size: 29rpx; font-weight: 600; line-height: 1.55; text-align: left; }
.choice-row { margin-top: 30rpx; }
.choice-row .btn { padding: 22rpx 0; font-size: 30rpx; }
.btn.yes { background: #1f7a5a; color: #ffffff; }
.btn.no { background: #fff1e8; color: #b2523c; margin-left: 16rpx; }
.video-card { padding: 18rpx; margin-bottom: 20rpx; }
.video-title { font-size: 30rpx; font-weight: 800; }
.video-wrap { position: relative; border-radius: 18rpx; overflow: hidden; background: #0d211e; margin-top: 16rpx; }
.video { width: 100%; height: 400rpx; display: block; background: #0d211e; }
.hs-mask { position: absolute; left: 0; right: 0; bottom: 0; z-index: 2; pointer-events: none; display: none; background: linear-gradient(to top, rgba(8, 20, 18, 0.5) 0%, rgba(8, 20, 18, 0.36) 72%, rgba(8, 20, 18, 0.08) 100%); backdrop-filter: blur(16px) saturate(0.45) brightness(0.82); -webkit-backdrop-filter: blur(16px) saturate(0.45) brightness(0.82); }
.hs-mask.show { display: block; }
.hs-mask-cover { position: absolute; left: 0; right: 0; bottom: 0; background-color: rgba(8, 20, 18, 0.92); }
.hs-row { padding: 18rpx 4rpx 4rpx; }
.hs-slider { padding: 0 4rpx; }
.progress-line { height: 10rpx; border-radius: 999rpx; background: #eef4ec; margin: 16rpx 0 20rpx; overflow: hidden; }
.progress-inner { height: 100%; background: #143b34; border-radius: 999rpx; }
.sentence-quiz-box { background: #f4f7f2; border-radius: 20rpx; padding: 30rpx 24rpx; min-height: 240rpx; display: flex; flex-direction: column; justify-content: center; }
.sentence-masked { text-align: center; display: flex; flex-direction: column; align-items: center; gap: 12rpx; }
.mask-icon { font-size: 56rpx; }
.sent-en { font-size: 32rpx; font-weight: 700; line-height: 1.55; }
.sent-zh { margin-top: 12rpx; font-size: 26rpx; color: #556a63; line-height: 1.55; }
.center-row { justify-content: center; margin-top: 22rpx; }
.sm-btn { padding: 12rpx 28rpx; font-size: 25rpx; }
.summary-input { width: 100%; min-height: 260rpx; margin-top: 18rpx; background: #f4f7f2; border: 2rpx solid #e1e9e3; border-radius: 18rpx; padding: 20rpx; font-size: 28rpx; line-height: 1.6; }
.error-text { color: #b2523c; font-size: 24rpx; margin-top: 10rpx; }
.done-card { text-align: center; padding: 46rpx 28rpx; }
.medal { font-size: 110rpx; }
.done-title { font-size: 40rpx; font-weight: 800; margin-top: 16rpx; }
.done-stats { display: flex; margin-top: 28rpx; background: #f4f7f2; border-radius: 18rpx; padding: 18rpx 0; }
.dstat { flex: 1; display: flex; flex-direction: column; align-items: center; }
.dnum { font-size: 34rpx; font-weight: 800; }
.dlbl { font-size: 21rpx; color: #6f837d; margin-top: 2rpx; }
.next-card { margin-top: 20rpx; padding: 24rpx; }
.flash-mask { position: fixed; left: 0; right: 0; top: 0; bottom: 0; z-index: 200; background: rgba(8, 20, 18, 0.55); display: flex; align-items: center; justify-content: center; pointer-events: none; }
.flash-box { background: #ffffff; border-radius: 28rpx; padding: 36rpx 44rpx; text-align: center; max-width: 80%; }
.flash-title { font-size: 38rpx; font-weight: 800; color: #143b34; }
.flash-sub { font-size: 24rpx; color: #556a63; margin-top: 8rpx; line-height: 1.5; }
</style>
