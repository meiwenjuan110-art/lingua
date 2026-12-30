<script>
export default {
  onLaunch() {
    // 页面 onShow 会自行校验登录态（token 存在本地存储）
  },
}
</script>

<style>
/* 全局基础样式（uni-app 中 page 相当于 body） */
page {
  background: #f4f7f2;
  color: #143b34;
  font-family: -apple-system, BlinkMacSystemFont, 'PingFang SC', 'Helvetica Neue', 'Noto Sans SC', sans-serif;
  font-size: 28rpx;
  line-height: 1.55;
}
view, text, input, button, scroll-view {
  box-sizing: border-box;
}
.page { padding: 24rpx 28rpx 60rpx; }
.card {
  background: #ffffff;
  border-radius: 24rpx;
  padding: 26rpx;
  box-shadow: 0 6rpx 24rpx rgba(20, 59, 52, 0.06);
}
.row { display: flex; align-items: center; }
.between { justify-content: space-between; }
.wrap { flex-wrap: wrap; }
.grow { flex: 1; min-width: 0; }
.muted { color: #6f837d; }
.small { font-size: 24rpx; }
.tiny { font-size: 21rpx; }
.bold { font-weight: 700; }
.badge {
  display: inline-flex; align-items: center; padding: 4rpx 14rpx; border-radius: 999rpx;
  font-size: 21rpx; font-weight: 700; background: #eef4ec; color: #2c5c50;
}
.badge.lime { background: #e8f7c8; color: #2f5a12; }
.badge.warn { background: #fff1e8; color: #a5522e; }
.btn {
  display: inline-flex; align-items: center; justify-content: center;
  padding: 18rpx 34rpx; border-radius: 999rpx; font-size: 28rpx; font-weight: 700;
  background: #143b34; color: #ffffff; border: none; line-height: 1.2;
}
.btn::after { border: none; }
.btn:active { opacity: 0.85; }
.btn.ghost { background: #eef4ec; color: #143b34; }
.btn.outline { background: transparent; color: #143b34; border: 2rpx solid #d5e0da; }
.btn.lime { background: #c9ee6b; color: #143b34; }
.btn.block { width: 100%; }
.btn.disabled { opacity: 0.5; }
.input {
  height: 84rpx; padding: 0 24rpx; border-radius: 18rpx; background: #f4f7f2;
  border: 2rpx solid #e1e9e3; font-size: 28rpx; color: #143b34; width: 100%;
}
.empty { padding: 80rpx 20rpx; text-align: center; color: #6f837d; }
.spinner {
  width: 36rpx; height: 36rpx; border-radius: 50%; border: 4rpx solid #d5e0da;
  border-top-color: #143b34; animation: spin 0.8s linear infinite; display: inline-block;
}
@keyframes spin { to { transform: rotate(360deg); } }
</style>
