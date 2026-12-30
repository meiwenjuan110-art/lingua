<template>
  <view class="page login-page">
    <view class="brand">
      <view class="brand-dot"></view>
      <text class="brand-name">LINGUA</text>
      <text class="brand-sub">精听工坊 · LISTEN LAB</text>
    </view>

    <view class="card login-card">
      <view class="tabs">
        <view class="tab" :class="{ active: mode === 'login' }" @tap="switchMode('login')">登录</view>
        <view class="tab" :class="{ active: mode === 'register' }" @tap="switchMode('register')">注册</view>
      </view>

      <template v-if="mode === 'login'">
        <text class="label">邮箱 / 手机号</text>
        <input class="input" v-model="account" placeholder="admin@lingua.local" confirm-type="next" />
        <text class="label">密码</text>
        <input class="input" v-model="password" password placeholder="请输入密码" confirm-type="done" @confirm="submit" />
        <button class="btn block submit" :class="{ disabled: loading }" :disabled="loading" @tap="submit">
          {{ loading ? '登录中…' : '登录' }}
        </button>
      </template>

      <template v-else>
        <text class="label">邮箱</text>
        <input class="input" v-model="email" placeholder="name@example.com" />
        <text class="label">昵称（可选）</text>
        <input class="input" v-model="nickname" placeholder="怎么称呼你" />
        <text class="label">密码</text>
        <input class="input" v-model="password" password placeholder="至少 6 位密码" />
        <button class="btn block submit" :class="{ disabled: loading }" :disabled="loading" @tap="submit">
          {{ loading ? '提交中…' : '注册并登录' }}
        </button>
      </template>

      <!-- #ifdef MP-WEIXIN -->
      <view class="divider"><text>或</text></view>
      <button class="btn ghost block" :disabled="loading" @tap="wechatLogin">微信一键登录</button>
      <!-- #endif -->

      <view class="tip small muted">登录即表示同意将学习记录（单词本、精听进度）保存在你的账号下。</view>
    </view>
  </view>
</template>

<script>
import { api, setToken, setCachedUser, getToken } from '../../utils/request.js'

export default {
  data() {
    return {
      mode: 'login',
      account: '',
      email: '',
      nickname: '',
      password: '',
      loading: false,
    }
  },
  onLoad() {
    if (getToken()) {
      uni.switchTab({ url: '/pages/index/index' })
    }
  },
  methods: {
    switchMode(mode) {
      this.mode = mode
      this.password = ''
    },
    async submit() {
      if (this.loading) return
      const password = String(this.password || '').trim()
      if (!password) return uni.showToast({ title: '请输入密码', icon: 'none' })
      this.loading = true
      try {
        if (this.mode === 'login') {
          const account = String(this.account || '').trim()
          if (!account) throw new Error('请输入邮箱或手机号')
          const res = await api.login(account, password)
          this.finishLogin(res)
        } else {
          const email = String(this.email || '').trim()
          if (!email) throw new Error('请输入邮箱')
          if (password.length < 6) throw new Error('密码至少 6 位')
          const res = await api.register({ email, password, nickname: String(this.nickname || '').trim() || undefined })
          if (res && res.token) {
            this.finishLogin(res)
          } else {
            const loginRes = await api.login(email, password)
            this.finishLogin(loginRes)
          }
        }
      } catch (err) {
        uni.showToast({ title: err.message || '操作失败，请重试', icon: 'none', duration: 2600 })
      } finally {
        this.loading = false
      }
    },
    async wechatLogin() {
      if (this.loading) return
      this.loading = true
      try {
        const code = await new Promise((resolve, reject) => {
          uni.login({
            provider: 'weixin',
            success: (r) => resolve(r.code),
            fail: () => reject(new Error('微信登录失败，请重试或使用邮箱登录')),
          })
        })
        const res = await api.wechatLogin({ code })
        this.finishLogin(res)
      } catch (err) {
        uni.showToast({ title: err.message || '微信登录失败', icon: 'none', duration: 2600 })
      } finally {
        this.loading = false
      }
    },
    finishLogin(res) {
      if (!res || !res.token) throw new Error('登录返回异常')
      setToken(res.token)
      setCachedUser(res.user || null)
      uni.showToast({ title: '登录成功', icon: 'success' })
      setTimeout(() => uni.switchTab({ url: '/pages/index/index' }), 250)
    },
  },
}
</script>

<style scoped>
.login-page { padding-top: 80rpx; }
.brand { display: flex; flex-direction: column; align-items: center; margin-bottom: 48rpx; }
.brand-dot { width: 96rpx; height: 96rpx; border-radius: 28rpx; background: #143b34; margin-bottom: 18rpx; position: relative; }
.brand-dot::after { content: ''; position: absolute; left: 22rpx; right: 22rpx; top: 42rpx; height: 12rpx; border-radius: 6rpx; background: #c9ee6b; }
.brand-name { font-size: 48rpx; font-weight: 800; letter-spacing: 4rpx; }
.brand-sub { font-size: 22rpx; color: #6f837d; letter-spacing: 2rpx; margin-top: 4rpx; }
.login-card { padding: 34rpx 30rpx; }
.tabs { display: flex; background: #f0f5ee; border-radius: 18rpx; padding: 6rpx; margin-bottom: 26rpx; }
.tab { flex: 1; text-align: center; padding: 14rpx 0; border-radius: 14rpx; font-weight: 700; color: #6f837d; }
.tab.active { background: #ffffff; color: #143b34; box-shadow: 0 4rpx 12rpx rgba(20, 59, 52, 0.08); }
.label { display: block; font-size: 24rpx; font-weight: 700; color: #40564f; margin: 18rpx 0 10rpx; }
.submit { margin-top: 32rpx; }
.divider { display: flex; align-items: center; color: #9db0aa; font-size: 22rpx; margin: 28rpx 0 18rpx; }
.divider::before, .divider::after { content: ''; flex: 1; height: 1px; background: #e3ebe5; }
.divider text { padding: 0 16rpx; }
.tip { margin-top: 22rpx; text-align: center; }
</style>
