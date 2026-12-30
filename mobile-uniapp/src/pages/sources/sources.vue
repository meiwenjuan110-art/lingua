<template>
  <view class="page">
    <view class="card sec">
      <view class="h">LINGUA 精听工坊的数据来源</view>
      <view class="p">一个本地优先的视频英语精听工具：视频 → 双语逐句字幕 → 重点词汇与发音 → 精听训练与单词本。</view>
    </view>
    <view class="card sec">
      <view class="sh">词典与词汇分级</view>
      <view class="p">· ECDICT 离线英汉词典（音标、释义、考试标签、词频）</view>
      <view class="p">· 内置分级词库：初中 / 高中 / 四级 / 六级 / 专四 / 专八 / 进阶（差集分段，互不重叠）</view>
      <view class="p">· 短语搭配与语境由本地规则 + 词典词库生成</view>
    </view>
    <view class="card sec">
      <view class="sh">发音与语音识别</view>
      <view class="p">· 美音 / 英音发音本地缓存（词典音频库），缺失时在线兜底生成</view>
      <view class="p">· 无字幕视频由本地 faster-whisper 模型听写英文，再翻译为中文</view>
      <view class="p">· 易混词（近似音 / 近似形 / 一词多音 / 一词多义）由 CMU 发音词典与 ECDICT 离线计算并持久缓存</view>
    </view>
    <view class="card sec">
      <view class="sh">翻译与 AI 能力</view>
      <view class="p">· 句子翻译：AI 大模型 → MyMemory 机器翻译 → 离线词库兜底</view>
      <view class="p">· 单词扩展、复述点评等由后端配置的 OpenAI 兼容模型提供，结果本地缓存</view>
    </view>
    <view class="card sec">
      <view class="sh">演示课程</view>
      <view class="p">· 内置 3 节 TED 精听节选（约 1.5 分钟/节），仅用于演示学习流程；其它课程由用户上传或导入。</view>
    </view>
  </view>
</template>

<script>
export default {}
</script>

<style scoped>
.sec { margin-bottom: 20rpx; padding: 26rpx; }
.h { font-size: 34rpx; font-weight: 800; margin-bottom: 10rpx; }
.sh { font-size: 29rpx; font-weight: 800; margin-bottom: 10rpx; color: #1f5a4d; }
.p { font-size: 25rpx; color: #40564f; line-height: 1.7; }
</style>
