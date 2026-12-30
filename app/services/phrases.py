"""Curated high-frequency English phrases / collocations + deterministic phrase mining."""
from __future__ import annotations

import re
import re
from collections import defaultdict

from app.services.lexicon import Lexicon
from app.services.textutil import STOPWORDS, tokenize_words

# (display phrase, lemma key, Chinese meaning, primary level)
_RAW_PHRASES: list[tuple[str, str, str, str]] = [
    # --- CET-4 core phrasal verbs & collocations ---
    ("take on", "take on", "承担；呈现；雇用", "cet4"),
    ("take off", "take off", "起飞；脱下；突然成功", "cet4"),
    ("take up", "take up", "开始从事；占据；占用", "cet4"),
    ("take part in", "take part in", "参加；参与", "cet4"),
    ("take care of", "take care of", "照顾；处理", "cet4"),
    ("take place", "take place", "发生；举行", "cet4"),
    ("take advantage of", "take advantage of", "利用；充分利用", "cet4"),
    ("take for granted", "take for granted", "认为……理所当然；想当然", "cet6"),
    ("take into account", "take into account", "考虑到；把……考虑在内", "cet6"),
    ("take into consideration", "take into consideration", "考虑到；顾及", "cet6"),
    ("take shape", "take shape", "成形；形成", "cet6"),
    ("make sense", "make sense", "有意义；讲得通；合理", "cet4"),
    ("make sense of", "make sense of", "理解；弄懂", "cet6"),
    ("make a difference", "make a difference", "产生影响；起作用", "cet4"),
    ("make use of", "make use of", "利用；使用", "cet4"),
    ("make the most of", "make the most of", "充分利用", "cet6"),
    ("make up for", "make up for", "弥补；补偿", "cet4"),
    ("make up", "make up", "组成；编造；弥补；化妆", "cet4"),
    ("make room for", "make room for", "为……腾出空间；给……留余地", "cet6"),
    ("look for", "look for", "寻找；寻求", "cet4"),
    ("look at", "look at", "看；审视；考虑", "cet4"),
    ("look forward to", "look forward to", "期待；盼望", "cet4"),
    ("look up", "look up", "查阅；向上看；好转", "cet4"),
    ("look after", "look after", "照顾；照料", "cet4"),
    ("look into", "look into", "调查；研究", "cet4"),
    ("look out", "look out", "当心；留神", "cet4"),
    ("look up to", "look up to", "尊敬；敬仰", "cet6"),
    ("look down on", "look down on", "轻视；看不起", "cet6"),
    ("give up", "give up", "放弃；戒掉", "cet4"),
    ("give in", "give in", "让步；屈服；上交", "cet4"),
    ("give away", "give away", "赠送；泄露", "cet4"),
    ("give back", "give back", "归还；恢复", "cet4"),
    ("give rise to", "give rise to", "引起；导致；促成", "cet6"),
    ("give way to", "give way to", "让位于；屈服于；被……取代", "cet6"),
    ("give priority to", "give priority to", "优先考虑；给予优先权", "cet6"),
    ("find out", "find out", "查明；发现；弄清", "cet4"),
    ("figure out", "figure out", "弄明白；想出；算出", "cet4"),
    ("carry out", "carry out", "执行；实施；开展", "cet4"),
    ("carry on", "carry on", "继续进行；开展", "cet4"),
    ("bring about", "bring about", "带来；引起；导致", "cet4"),
    ("bring up", "bring up", "抚养；提出；谈及", "cet4"),
    ("come up with", "come up with", "想出；提出", "cet4"),
    ("come true", "come true", "实现；成为现实", "cet4"),
    ("come across", "come across", "偶遇；偶然发现；给人……印象", "cet4"),
    ("come out", "come out", "出版；出现；结果是", "cet4"),
    ("come from", "come from", "来自；源于", "cet4"),
    ("deal with", "deal with", "处理；应对；涉及", "cet4"),
    ("depend on", "depend on", "依靠；取决于", "cet4"),
    ("rely on", "rely on", "依赖；依靠；信赖", "cet4"),
    ("count on", "count on", "指望；依靠", "cet4"),
    ("point out", "point out", "指出；指明", "cet4"),
    ("point to", "point to", "指向；表明；暗示", "cet4"),
    ("put off", "put off", "推迟；拖延", "cet4"),
    ("put up", "put up", "张贴；搭建；忍受", "cet4"),
    ("put up with", "put up with", "忍受；容忍", "cet4"),
    ("put forward", "put forward", "提出；提议", "cet4"),
    ("put into practice", "put into practice", "付诸实践；实施", "cet6"),
    ("set up", "set up", "建立；设立；安排", "cet4"),
    ("set out", "set out", "出发；着手；阐述", "cet4"),
    ("set off", "set off", "出发；引发；引爆", "cet4"),
    ("set aside", "set aside", "留出；搁置；不顾", "cet6"),
    ("set back", "set back", "推迟；使受挫；花费", "cet6"),
    ("turn on", "turn on", "打开；取决于", "cet4"),
    ("turn off", "turn off", "关掉；使厌烦", "cet4"),
    ("turn out", "turn out", "结果是；证明是；出席", "cet4"),
    ("turn into", "turn into", "变成；转变为", "cet4"),
    ("turn to", "turn to", "求助于；转向；翻到", "cet4"),
    ("work out", "work out", "解决；锻炼；结果是", "cet4"),
    ("break down", "break down", "出故障；分解；崩溃", "cet4"),
    ("break out", "break out", "爆发；突然发生", "cet4"),
    ("break through", "break through", "突破；取得进展", "cet4"),
    ("go through", "go through", "经历；仔细检查；通过", "cet4"),
    ("go on", "go on", "继续；发生；进行", "cet4"),
    ("go over", "go over", "复习；检查；越过", "cet4"),
    ("grow up", "grow up", "长大；成长", "cet4"),
    ("wake up", "wake up", "醒来；唤醒；意识到", "cet4"),
    ("stay up", "stay up", "熬夜；不睡", "cet4"),
    ("run out of", "run out of", "用完；耗尽", "cet4"),
    ("run into", "run into", "偶遇；遭遇；撞上", "cet4"),
    ("get rid of", "get rid of", "摆脱；除掉", "cet4"),
    ("get used to", "get use to", "习惯于；适应", "cet4"),
    ("get along with", "get along with", "与……相处；进展", "cet4"),
    ("get in touch with", "get in touch with", "与……取得联系", "cet4"),
    ("catch up with", "catch up with", "赶上；追上", "cet4"),
    ("keep up with", "keep up with", "跟上；与……保持同步", "cet4"),
    ("keep track of", "keep track of", "记录；跟踪；掌握……的动态", "cet6"),
    ("keep pace with", "keep pace with", "跟上……的步伐", "cet6"),
    ("keep in mind", "keep in mind", "记住；牢记", "cet4"),
    ("bear in mind", "bear in mind", "记住；铭记", "cet6"),
    ("focus on", "focus on", "专注于；集中于", "cet4"),
    ("interested in", "interested in", "对……感兴趣", "cet4"),
    ("aware of", "aware of", "意识到；知道", "cet4"),
    ("be aware of", "be aware of", "意识到；察觉到", "cet4"),
    ("afraid of", "afraid of", "害怕；担心", "cet4"),
    ("proud of", "proud of", "为……感到自豪", "cet4"),
    ("full of", "full of", "充满……的", "cet4"),
    ("good at", "good at", "擅长；善于", "cet4"),
    ("based on", "base on", "基于；以……为基础", "cet4"),
    ("related to", "relate to", "与……有关；涉及", "cet4"),
    ("compared with", "compare with", "与……相比", "cet4"),
    ("in order to", "in order to", "为了；以便", "cet4"),
    ("in fact", "in fact", "事实上；实际上", "cet4"),
    ("in addition", "in addition", "此外；另外", "cet4"),
    ("in addition to", "in addition to", "除……之外（还）", "cet4"),
    ("in terms of", "in term of", "就……而言；在……方面", "cet6"),
    ("in charge of", "in charge of", "负责；掌管", "cet4"),
    ("in favor of", "in favor of", "支持；赞成；有利于", "cet6"),
    ("in front of", "in front of", "在……前面", "cet4"),
    ("in spite of", "in spite of", "尽管；不管", "cet4"),
    ("instead of", "instead of", "代替；而不是", "cet4"),
    ("because of", "because of", "因为；由于", "cet4"),
    ("due to", "due to", "由于；归因于", "cet4"),
    ("according to", "accord to", "根据；按照", "cet4"),
    ("thanks to", "thanks to", "多亏；由于", "cet4"),
    ("as a result", "as a result", "结果；因此", "cet4"),
    ("as a result of", "as a result of", "由于；作为……的结果", "cet4"),
    ("as well as", "as well as", "以及；和……一样好", "cet4"),
    ("as long as", "as long as", "只要", "cet4"),
    ("as soon as", "as soon as", "一……就……", "cet4"),
    ("as far as", "as far as", "就……而言；远至", "cet4"),
    ("as usual", "as usual", "像往常一样；照例", "cet4"),
    ("at least", "at least", "至少；起码", "cet4"),
    ("at most", "at most", "至多；不超过", "cet4"),
    ("at first", "at first", "起初；开始时", "cet4"),
    ("at last", "at last", "最后；终于", "cet4"),
    ("at present", "at present", "目前；现在", "cet4"),
    ("at the same time", "at the same time", "同时；与此同时", "cet4"),
    ("at once", "at once", "立刻；同时", "cet4"),
    ("on time", "on time", "准时；按时", "cet4"),
    ("in time", "in time", "及时；迟早", "cet4"),
    ("on purpose", "on purpose", "故意；有意地", "cet4"),
    ("on average", "on average", "平均；通常", "cet4"),
    ("on behalf of", "on behalf of", "代表；为了……的利益", "cet6"),
    ("on the other hand", "on the other hand", "另一方面", "cet4"),
    ("on the contrary", "on the contrary", "相反；恰恰相反", "cet4"),
    ("on the whole", "on the whole", "总的来说；大体上", "cet4"),
    ("by chance", "by chance", "偶然；碰巧", "cet4"),
    ("by means of", "by mean of", "通过；借助", "cet6"),
    ("by no means", "by no mean", "绝不；一点也不", "cet6"),
    ("for example", "for example", "例如；比如", "cet4"),
    ("for instance", "for instance", "例如；比如", "cet4"),
    ("so far", "so far", "到目前为止；迄今为止", "cet4"),
    ("sooner or later", "sooner or later", "迟早；早晚", "cet4"),
    ("more or less", "more or less", "或多或少；大约", "cet4"),
    ("more than", "more than", "超过；不仅仅是", "cet4"),
    ("rather than", "rather than", "而不是；宁愿……也不愿", "cet4"),
    ("other than", "other than", "除了；不同于", "cet4"),
    ("such as", "such as", "例如；诸如", "cet4"),
    ("up to", "up to", "多达；取决于；直到", "cet4"),
    ("far from", "far from", "远非；远离", "cet4"),
    ("along with", "along with", "连同；与……一起", "cet4"),
    ("apart from", "apart from", "除了……之外；远离", "cet6"),
    ("regardless of", "regardless of", "不管；不顾", "cet6"),
    ("in the long run", "in the long run", "从长远来看；终究", "cet6"),
    ("in the short run", "in the short run", "从短期来看", "cet6"),
    ("in the first place", "in the first place", "首先；起初", "cet4"),
    ("in other words", "in other word", "换句话说；也就是说", "cet4"),
    ("in short", "in short", "简言之；总之", "cet4"),
    ("in brief", "in brief", "简言之；简要地说", "cet6"),
    ("in summary", "in summary", "总之；概括地说", "cet6"),
    ("in conclusion", "in conclusion", "总之；最后", "cet4"),
    ("in practice", "in practice", "在实践中；实际上", "cet4"),
    ("in theory", "in theory", "理论上；按理说", "cet4"),
    ("in particular", "in particular", "尤其；特别", "cet4"),
    ("in general", "in general", "总的来说；通常", "cet4"),
    ("in common", "in common", "共同的；共有的", "cet4"),
    ("in turn", "in turn", "依次；反过来；轮流", "cet6"),
    ("in return", "in return", "作为回报；作为交换", "cet4"),
    ("in vain", "in vain", "徒劳；白费力气", "cet6"),
    ("in demand", "in demand", "有需求的；抢手的", "cet6"),
    ("in decline", "in decline", "在衰退中；在下降", "cet6"),
    ("in a sense", "in a sense", "在某种意义上；从某种角度看", "cet6"),
    ("in any case", "in any case", "无论如何；总之", "cet4"),
    ("in the meantime", "in the meantime", "与此同时；在此期间", "cet6"),
    ("in contrast", "in contrast", "相比之下；相反", "cet6"),
    ("in contrast to", "in contrast to", "与……形成对比；与……相反", "cet6"),
    ("in response to", "in response to", "作为对……的回应；响应", "cet6"),
    ("in light of", "in light of", "鉴于；根据", "cet6"),
    ("in line with", "in line with", "与……一致；符合", "cet6"),
    ("in the wake of", "in the wake of", "随着……之后；伴随……而来", "advanced"),
    ("in the face of", "in the face of", "面对；不顾", "cet6"),
    ("in the long term", "in the long term", "从长远来看", "cet6"),
    ("in the short term", "in the short term", "从短期来看", "cet6"),
    ("at the expense of", "at the expense of", "以……为代价", "cet6"),
    ("at the mercy of", "at the mercy of", "任凭……摆布；受……支配", "advanced"),
    ("at the heart of", "at the heart of", "在……的核心；是……的关键", "cet6"),
    ("at the forefront of", "at the forefront of", "处于……的前沿", "advanced"),
    ("at odds with", "at odds with", "与……不一致；与……有矛盾", "advanced"),
    ("at stake", "at stake", "处于危险中；利害攸关", "cet6"),
    ("at all costs", "at all costs", "不惜一切代价", "cet6"),
    ("at a loss", "at a loss", "不知所措；亏本地", "cet6"),
    ("by and large", "by and large", "总的来说；大体上", "cet6"),
    ("by virtue of", "by virtue of", "凭借；由于；依靠", "advanced"),
    ("by contrast", "by contrast", "相比之下；相反", "cet6"),
    ("by definition", "by definition", "按定义；本质上", "cet6"),
    ("for good", "for good", "永久地；一劳永逸地", "cet4"),
    ("for the time being", "for the time being", "暂时；眼下", "cet6"),
    ("on the rise", "on the rise", "在上升；在增长", "cet6"),
    ("on the decline", "on the decline", "在下降；在衰退", "cet6"),
    ("on the verge of", "on the verge of", "濒临；接近于", "advanced"),
    ("on the basis of", "on the basis of", "在……的基础上；根据", "cet4"),
    ("on the grounds of", "on the ground of", "根据；以……为理由", "advanced"),
    ("on top of", "on top of", "在……之上；除……之外", "cet4"),
    ("out of date", "out of date", "过时的；陈旧的", "cet4"),
    ("out of touch", "out of touch", "失去联系；不了解现状", "cet6"),
    ("out of reach", "out of reach", "遥不可及；够不着", "cet4"),
    ("out of control", "out of control", "失控；失去控制", "cet4"),
    ("out of the question", "out of the question", "不可能；谈不上", "cet6"),
    ("to some extent", "to some extent", "在某种程度上", "cet4"),
    ("to a great extent", "to a great extent", "在很大程度上", "cet6"),
    ("with respect to", "with respect to", "关于；至于；就……而言", "cet6"),
    ("with regard to", "with regard to", "关于；至于", "cet6"),
    ("without doubt", "without doubt", "毫无疑问；无疑", "cet4"),
    ("as opposed to", "as oppose to", "与……相反；而不是", "cet6"),
    ("as for", "as for", "至于；关于", "cet4"),
    ("as a whole", "as a whole", "总体上；作为一个整体", "cet4"),
    ("as yet", "as yet", "到目前为止；迄今", "cet6"),
    ("all but", "all but", "几乎；除……外全部", "cet6"),
    ("anything but", "anything but", "根本不；绝不", "cet6"),
    ("nothing but", "nothing but", "只有；只不过", "cet4"),
    ("would rather", "would rather", "宁愿；宁可", "cet4"),
    ("had better", "have better", "最好；应该", "cet4"),
    ("may well", "may well", "很可能；有充分理由", "cet6"),
    ("might as well", "might as well", "不妨；倒不如", "cet6"),
    ("used to", "use to", "过去常常；曾经", "cet4"),
    ("used to", "used to", "过去常常；曾经", "cet4"),
    ("be used to", "be use to", "习惯于；适应", "cet4"),
    ("be used to", "be used to", "习惯于；适应", "cet4"),
    ("get used to", "get used to", "习惯于；适应", "cet4"),
    ("be supposed to", "be suppose to", "应该；理应；被认为", "cet4"),
    ("be supposed to", "be supposed to", "应该；理应；被认为", "cet4"),
    ("based on", "based on", "基于；以……为基础", "cet4"),
    ("compared with", "compared with", "与……相比", "cet4"),
    ("according to", "according to", "根据；按照", "cet4"),
    # --- CET-6 / advanced academic phrases ---
    ("account for", "account for", "解释；说明；占（比例）", "cet6"),
    ("adapt to", "adapt to", "适应；适合", "cet6"),
    ("adhere to", "adhere to", "坚持；遵守；黏附", "advanced"),
    ("be attributed to", "be attribute to", "归因于；被认为是……所为", "cet6"),
    ("stem from", "stem from", "源于；由……造成", "cet6"),
    ("result in", "result in", "导致；造成", "cet4"),
    ("result from", "result from", "由……造成；起因于", "cet4"),
    ("contribute to", "contribute to", "有助于；促成；捐献", "cet4"),
    ("cope with", "cope with", "应对；处理", "cet4"),
    ("consist of", "consist of", "由……组成", "cet4"),
    ("resort to", "resort to", "求助于；诉诸", "cet6"),
    ("subscribe to", "subscribe to", "订阅；赞同；定期捐款", "cet6"),
    ("be subject to", "be subject to", "受……影响；服从；易遭受", "cet6"),
    ("be inclined to", "be incline to", "倾向于；易于", "cet6"),
    ("be prone to", "be prone to", "易于；有……的倾向", "advanced"),
    ("be bound to", "be bound to", "一定会；必然；受约束于", "cet6"),
    ("be entitled to", "be entitle to", "有权享有；有资格", "cet6"),
    ("be exposed to", "be expose to", "暴露于；接触到", "cet6"),
    ("be committed to", "be commit to", "致力于；承诺", "cet6"),
    ("be dedicated to", "be dedicate to", "致力于；献身于", "cet6"),
    ("be capable of", "be capable of", "能够；有能力", "cet4"),
    ("be likely to", "be likely to", "很可能；有希望", "cet4"),
    ("be about to", "be about to", "即将；正要", "cet4"),
    ("be accustomed to", "be accustom to", "习惯于", "cet6"),
    ("be associated with", "be associate with", "与……有关；与……相联系", "cet6"),
    ("be involved in", "be involve in", "参与；涉及；卷入", "cet4"),
    ("be engaged in", "be engage in", "从事；忙于；参与", "cet6"),
    ("be vulnerable to", "be vulnerable to", "易受……伤害；易受……影响", "advanced"),
    ("play a role in", "play a role in", "在……中发挥作用；扮演角色", "cet4"),
    ("play a part in", "play a part in", "在……中起作用；参与", "cet4"),
    ("shed light on", "shed light on", "阐明；使……更清楚", "advanced"),
    ("pave the way for", "pave the way for", "为……铺平道路；为……创造条件", "cet6"),
    ("lose sight of", "lose sight of", "忽视；忘记；看不见", "cet6"),
    ("make up for", "make up for", "弥补；补偿", "cet4"),
    ("live up to", "live up to", "不辜负；符合；达到", "cet6"),
    ("fall back on", "fall back on", "求助于；转而依靠", "advanced"),
    ("fall short of", "fall short of", "未达到；不足；辜负", "cet6"),
    ("catch on", "catch on", "流行；受欢迎；理解", "cet6"),
    ("draw on", "draw on", "利用；依靠；吸收", "cet6"),
    ("draw up", "draw up", "起草；拟定；停住", "cet6"),
    ("drop out", "drop out", "退出；辍学；脱离", "cet6"),
    ("hold back", "hold back", "阻碍；隐瞒；退缩", "cet6"),
    ("lay off", "lay off", "解雇；停止；休息", "cet6"),
    ("pick up", "pick up", "捡起；学会；接人；好转", "cet4"),
    ("reach out to", "reach out to", "联系；向……伸出援手", "cet6"),
    ("sum up", "sum up", "总结；概括", "cet4"),
    ("wipe out", "wipe out", "消灭；彻底摧毁；使疲惫", "cet6"),
    ("weigh up", "weigh up", "权衡；仔细考虑", "advanced"),
    ("come to terms with", "come to term with", "接受；与……妥协；适应", "advanced"),
    ("do away with", "do away with", "废除；去掉；消灭", "advanced"),
    ("call for", "call for", "呼吁；需要；要求", "cet6"),
    ("call off", "call off", "取消；叫走", "cet6"),
    ("call on", "call on", "号召；拜访；呼吁", "cet6"),
    ("allow for", "allow for", "考虑到；为……留出余地", "cet6"),
    ("provide for", "provide for", "供养；为……做准备；规定", "cet6"),
    ("rule out", "rule out", "排除；不予考虑", "cet6"),
    ("phase out", "phase out", "逐步淘汰；逐步停止", "advanced"),
    ("sort out", "sort out", "整理；解决；挑选出", "cet6"),
    ("roll out", "roll out", "推出；铺开；正式发布", "cet6"),
    ("set forth", "set forth", "阐述；阐明；出发", "advanced"),
    ("stand for", "stand for", "代表；象征；主张；容忍", "cet6"),
    ("stand out", "stand out", "脱颖而出；显眼；突出", "cet6"),
    ("stand up for", "stand up for", "支持；维护；为……辩护", "cet6"),
    ("stand up to", "stand up to", "勇敢面对；经得起；抵抗", "cet6"),
    ("stick to", "stick to", "坚持；遵守；忠于", "cet6"),
    ("hinge on", "hinge on", "取决于；依……而定", "advanced"),
    ("boil down to", "boil down to", "归结为；本质上是", "advanced"),
    ("amount to", "amount to", "总计；等同于；相当于", "cet6"),
    ("add up to", "add up to", "总计达；意味着；合起来表明", "cet6"),
    ("come down to", "come down to", "归结为；取决于；实质上是", "cet6"),
    ("brush up on", "brush up on", "温习；复习；提高", "cet6"),
    ("usher in", "usher in", "开创；迎来；引入", "advanced"),
    ("bring to light", "bring to light", "揭露；使公之于众", "advanced"),
    ("bring into play", "bring into play", "使发挥作用；调动", "advanced"),
    ("put emphasis on", "put emphasis on", "强调；重视", "cet6"),
    ("place emphasis on", "place emphasis on", "强调；重视", "cet6"),
    ("exchange for", "exchange for", "交换；以……换取", "cet4"),
]

_RAW_PHRASES += [
    ("take over", "take over", "接管；取代；占据", "cet4"),
    ("lead to", "lead to", "导致；通向；引起", "cet4"),
    ("learn from", "learn from", "从……中学习；向……学习", "cet4"),
    ("learn about", "learn about", "了解；学习关于……", "cet4"),
    ("warn about", "warn about", "警告；提醒注意", "cet4"),
    ("worry about", "worry about", "担心；担忧", "cet4"),
    ("talk about", "talk about", "谈论；谈到", "cet4"),
    ("think about", "think about", "考虑；思考", "cet4"),
    ("care about", "care about", "关心；在乎", "cet4"),
    ("hear about", "hear about", "听说；得知", "cet4"),
    ("know about", "know about", "了解；知道关于……", "cet4"),
    ("listen to", "listen to", "听；听从", "cet4"),
    ("at a time", "at a time", "每次；一次", "cet4"),
    ("one at a time", "one at a time", "一次一个地；逐个地", "cet4"),
    ("millions of", "million of", "数以百万计的；大量的", "cet4"),
    ("thousands of", "thousand of", "成千上万的", "cet4"),
    ("hundreds of", "hundred of", "数百的；许多的", "cet4"),
    ("a sense of", "a sense of", "一种……感；……意识", "cet4"),
    ("in the real world", "in the real world", "在现实世界中；在实际生活中", "cet4"),
    ("side effect", "side effect", "副作用；附带影响", "cet6"),
    ("artificial intelligence", "artificial intelligence", "人工智能", "cet6"),
    ("make progress", "make progress", "取得进展；进步", "cet4"),
    ("so far as", "so far as", "就……而言；据……所知", "cet4"),
    ("make mistakes", "make mistake", "犯错误", "cet4"),
    ("make a mistake", "make a mistake", "犯错误", "cet4"),
    ("a number of", "a number of", "许多；若干", "cet4"),
    ("the number of", "the number of", "……的数量", "cet4"),
    ("a lot of", "a lot of", "许多；大量的", "cet4"),
    ("plenty of", "plenty of", "大量的；充足的", "cet4"),
    ("deal with", "deal with", "处理；应对", "cet4"),
    ("take care", "take care", "当心；保重；照顾", "cet4"),
    ("in case of", "in case of", "万一；如果发生", "cet4"),
    ("in case", "in case", "以防；万一", "cet4"),
    ("as if", "as if", "好像；仿佛", "cet4"),
    ("even if", "even if", "即使；哪怕", "cet4"),
    ("even though", "even though", "尽管；即使", "cet4"),
    ("so that", "so that", "以便；结果是", "cet4"),
    ("now that", "now that", "既然；由于", "cet4"),
    ("as though", "as though", "好像；仿佛", "cet6"),
    ("no matter", "no matter", "无论；不管", "cet4"),
    ("not until", "not until", "直到……才", "cet4"),
    ("not only", "not only", "不仅", "cet4"),
    ("as well", "as well", "也；同样地", "cet4"),
    ("at best", "at best", "充其量；至多", "cet6"),
    ("at worst", "at worst", "在最坏的情况下", "cet6"),
    ("for once", "for once", "就这一次；破例一次", "cet4"),
    ("in detail", "in detail", "详细地", "cet4"),
    ("in total", "in total", "总共；总计", "cet4"),
    ("in public", "in public", "公开地；当众", "cet4"),
    ("in private", "in private", "私下地；秘密地", "cet4"),
    ("on board", "on board", "在船上；在车上；参与的", "cet4"),
    ("on sale", "on sale", "出售；打折促销", "cet4"),
    ("on foot", "on foot", "步行", "cet4"),
    ("on duty", "on duty", "值班；值勤", "cet4"),
    ("out of work", "out of work", "失业；没有工作", "cet4"),
    ("out of order", "out of order", "出故障；次序颠倒", "cet6"),
    ("out of place", "out of place", "不合适；不在适当位置", "cet6"),
    ("out of sight", "out of sight", "看不见；在视野之外", "cet4"),
    ("up and down", "up and down", "上上下下；起伏；来来回回", "cet4"),
    ("more and more", "more and more", "越来越多", "cet4"),
    ("less and less", "less and less", "越来越少", "cet4"),
    ("again and again", "again and again", "一次又一次；反复地", "cet4"),
    ("time and again", "time and again", "屡次；一次又一次", "cet6"),
    ("step by step", "step by step", "逐步地；一步一步地", "cet4"),
    ("little by little", "little by little", "逐渐地；一点一点地", "cet4"),
    ("word by word", "word by word", "逐字地", "cet4"),
    ("face to face", "face to face", "面对面地", "cet4"),
    ("hand in hand", "hand in hand", "手拉手；密切关联", "cet4"),
    ("side by side", "side by side", "并肩地；并排地", "cet4"),
    ("all in all", "all in all", "总的来说；总而言之", "cet4"),
    ("first of all", "first of all", "首先；第一", "cet4"),
    ("above all", "above all", "最重要的是；首先", "cet4"),
    ("after all", "after all", "毕竟；终究", "cet4"),
    ("in all", "in all", "总共；合计", "cet4"),
    ("at all", "at all", "根本；完全；究竟", "cet4"),
    ("once again", "once again", "再一次；又一次", "cet4"),
    ("once upon a time", "once upon a time", "从前；很久以前", "cet4"),
    ("ever since", "ever since", "自从……以来", "cet4"),
    ("long before", "long before", "早在……之前", "cet4"),
    ("before long", "before long", "不久以后", "cet4"),
    ("as far as", "as far as", "就……而言；远至", "cet4"),
    ("by far", "by far", "到目前为止；显然；……得多", "cet6"),
    ("so far as", "so far as", "就……而言；据……所知", "cet4"),
    ("far away", "far away", "遥远的；远离", "cet4"),
    ("right away", "right away", "立刻；马上", "cet4"),
    ("right now", "right now", "现在；此刻", "cet4"),
    ("for now", "for now", "目前；暂时", "cet4"),
    ("by now", "by now", "到目前为止；至今", "cet4"),
    ("from now on", "from now on", "从现在起；今后", "cet4"),
    ("from then on", "from then on", "从那时起", "cet4"),
    ("from time to time", "from time to time", "不时；偶尔", "cet4"),
    ("at times", "at times", "有时；间或", "cet4"),
    ("in time", "in time", "及时；迟早", "cet4"),
    ("ahead of time", "ahead of time", "提前；提早", "cet4"),
    ("behind time", "behind time", "迟到；误点", "cet4"),
    ("in no time", "in no time", "立刻；马上", "cet6"),
    ("take time", "take time", "花费时间；慢慢来", "cet4"),
    ("spend time", "spend time", "花时间", "cet4"),
    ("waste time", "waste time", "浪费时间", "cet4"),
    ("save time", "save time", "节省时间", "cet4"),
    ("on the way", "on the way", "在路上；在途中；即将到来", "cet4"),
    ("in the way", "in the way", "挡路；妨碍", "cet4"),
    ("by the way", "by the way", "顺便说一下；顺便问一下", "cet4"),
    ("all the way", "all the way", "一路上；一直；完全", "cet4"),
    ("no way", "no way", "不可能；没门", "cet4"),
    ("either way", "either way", "不管怎样；无论哪种方式", "cet4"),
    ("in a way", "in a way", "在某种程度上；从某种意义上说", "cet4"),
    ("under way", "under way", "在进行中；已开始", "cet6"),
    ("out of the way", "out of the way", "不挡道；偏僻的；解决", "cet6"),
    ("lead a life", "lead a life", "过着……的生活", "cet4"),
    ("come to life", "come to life", "活跃起来；变得生动", "cet6"),
    ("bring to life", "bring to life", "使生动；使苏醒", "cet6"),
    ("make a living", "make a living", "谋生；维持生计", "cet4"),
    ("make a decision", "make a decision", "做决定", "cet4"),
    ("make a choice", "make a choice", "做出选择", "cet4"),
    ("make an effort", "make an effort", "努力；作出努力", "cet4"),
    ("make friends", "make friend", "交朋友", "cet4"),
    ("make fun of", "make fun of", "取笑；嘲弄", "cet4"),
    ("make sure", "make sure", "确保；查明；弄清楚", "cet4"),
    ("take action", "take action", "采取行动", "cet4"),
    ("take measures", "take measure", "采取措施", "cet4"),
    ("take steps", "take step", "采取措施；采取步骤", "cet4"),
    ("take part", "take part", "参加；参与", "cet4"),
    ("take notes", "take note", "做笔记", "cet4"),
    ("take a look", "take a look", "看一看", "cet4"),
    ("take a rest", "take a rest", "休息一下", "cet4"),
    ("take a break", "take a break", "休息一下；喘口气", "cet4"),
    ("take charge of", "take charge of", "负责；掌管", "cet6"),
    ("take control of", "take control of", "控制；掌管", "cet4"),
    ("take the place of", "take the place of", "代替；取代", "cet4"),
    ("in place of", "in place of", "代替", "cet4"),
    ("in search of", "in search of", "寻找；寻求", "cet4"),
    ("in need of", "in need of", "需要", "cet4"),
    ("in honor of", "in honor of", "为向……表示敬意；为纪念", "cet6"),
    ("in memory of", "in memory of", "为纪念", "cet4"),
    ("in praise of", "in praise of", "称赞；歌颂", "cet6"),
    ("in favor", "in favor", "赞成；支持；得宠", "cet6"),
    ("in trouble", "in trouble", "处于困境；有麻烦", "cet4"),
    ("in danger", "in danger", "处于危险中", "cet4"),
    ("in peace", "in peace", "平静地；安宁地", "cet4"),
    ("in silence", "in silence", "沉默地；安静地", "cet4"),
    ("in surprise", "in surprise", "惊讶地", "cet4"),
    ("in anger", "in anger", "愤怒地", "cet4"),
    ("in excitement", "in excitement", "兴奋地", "cet4"),
    ("in tears", "in tears", "流着泪；哭泣", "cet4"),
    ("in pain", "in pain", "疼痛；痛苦中", "cet4"),
    ("in love", "in love", "相爱；恋爱中", "cet4"),
    ("in doubt", "in doubt", "怀疑；拿不准", "cet6"),
    ("in brief", "in brief", "简言之", "cet6"),
    ("in depth", "in depth", "深入地；全面地", "cet6"),
    ("in effect", "in effect", "实际上；生效", "cet6"),
    ("in force", "in force", "生效；有效", "cet6"),
    ("in full", "in full", "全部地；全额地", "cet4"),
    ("in hand", "in hand", "在手头；在进行中", "cet6"),
    ("in mind", "in mind", "在心上；记着", "cet4"),
    ("in order", "in order", "整齐；井然有序；合适", "cet4"),
    ("in person", "in person", "亲自；本人", "cet4"),
    ("in print", "in print", "已出版；仍可买到", "cet6"),
    ("in progress", "in progress", "正在进行中", "cet6"),
    ("in question", "in question", "讨论中的；有疑问的", "cet6"),
    ("in reality", "in reality", "实际上；事实上", "cet4"),
    ("in secret", "in secret", "秘密地；暗中", "cet4"),
    ("in stock", "in stock", "有现货；有库存", "cet6"),
    ("in store", "in store", "即将发生；贮藏着", "cet6"),
    ("in touch", "in touch", "保持联系；有接触", "cet4"),
    ("in use", "in use", "正在使用中", "cet4"),
    ("in view", "in view", "在视野中；考虑到", "cet6"),
    ("in view of", "in view of", "鉴于；考虑到", "cet6"),
    ("on board", "on board", "在船上；在车上；参与", "cet4"),
    ("on business", "on business", "因公出差", "cet4"),
    ("on call", "on call", "随叫随到；待命", "cet6"),
    ("on end", "on end", "连续地；竖立着", "cet6"),
    ("on hand", "on hand", "在手边；在场；即将发生", "cet6"),
    ("on holiday", "on holiday", "在度假", "cet4"),
    ("on leave", "on leave", "休假；请假", "cet4"),
    ("on loan", "on loan", "借用；出借", "cet6"),
    ("on offer", "on offer", "出售中；提供的", "cet6"),
    ("on order", "on order", "已订购；在订购中", "cet6"),
    ("on paper", "on paper", "在纸上；理论上；书面上", "cet4"),
    ("on parade", "on parade", "游行；检阅", "cet6"),
    ("on purpose", "on purpose", "故意地", "cet4"),
    ("on record", "on record", "记录在案；公开宣布的", "cet6"),
    ("on show", "on show", "展出；公开展出", "cet4"),
    ("on strike", "on strike", "罢工", "cet6"),
    ("on the air", "on the air", "正在广播；在播送", "cet6"),
    ("on the alert", "on the alert", "警惕；戒备", "cet6"),
    ("on the go", "on the go", "忙碌；四处奔走", "cet6"),
    ("on the move", "on the move", "在行进中；在迁移；活跃", "cet6"),
    ("on the spot", "on the spot", "当场；立即；在现场", "cet6"),
    ("on the way", "on the way", "在途中；即将到来", "cet4"),
    ("on the whole", "on the whole", "总的来说", "cet4"),
]

PHRASE_MAP: dict[str, tuple[str, str, str]] = {}
for _display, _key, _meaning, _level in _RAW_PHRASES:
    PHRASE_MAP[_key] = (_display, _meaning, _level)

_LEVEL_WEIGHT = {"cet4": 4.0, "cet6": 7.0, "advanced": 9.0}


def match_phrases_in_tokens(
    lemma_tokens: list[str], surface_tokens: list[str] | None = None, max_n: int = 5
) -> list[tuple[int, int, str, str, str, str]]:
    """Return (start, end, canonical_key, display, meaning, level) matches.

    Both lemmatized spans ("took on" -> "take on") and normalized surface spans
    ("according to", "based on") are checked so participle/adverb forms still match.
    """
    surface = surface_tokens if surface_tokens is not None else lemma_tokens
    matches: list[tuple[int, int, str, str, str, str]] = []
    n_tokens = len(lemma_tokens)
    i = 0
    while i < n_tokens:
        found = None
        for n in range(min(max_n, n_tokens - i), 1, -1):
            candidates = [" ".join(lemma_tokens[i : i + n])]
            if surface[i : i + n] != lemma_tokens[i : i + n]:
                candidates.append(" ".join(surface[i : i + n]))
            for key in candidates:
                if key in PHRASE_MAP:
                    display, meaning, level = PHRASE_MAP[key]
                    found = (i, i + n, display.lower(), display, meaning, level)
                    break
            if found:
                break
        if found:
            matches.append(found)
            i = found[0] + 1  # allow overlapping phrases that share a word
        else:
            i += 1
    return matches


def extract_phrases(sentences: list[dict], lexicon: Lexicon, limit: int = 12) -> list[dict]:
    """Mine curated phrases first, then supplement with dictionary-attested collocations from the text."""
    curated: dict[str, dict] = {}
    mined: dict[str, dict] = {}
    for sent in sentences:
        tokens = tokenize_words(sent["text_en"])
        lemmas = [lexicon.lemmatize(t) for t in tokens]
        for _start, _end, key, display, meaning, level in match_phrases_in_tokens(lemmas, tokens):
            item = curated.setdefault(
                key,
                {
                    "term": display,
                    "term_key": key,
                    "item_type": "phrase",
                    "ipa": None,
                    "meaning_zh": meaning,
                    "pos": None,
                    "level": level,
                    "cet_tags": [level] if level in {"cet4", "cet6"} else [],
                    "frequency": 0,
                    "contexts": [],
                    "_level": level,
                    "_words": len(display.split()),
                },
            )
            item["frequency"] += 1
            if len(item["contexts"]) < 3:
                item["contexts"].append(
                    {
                        "sentence_idx": sent["idx"],
                        "start_ms": sent["start_ms"],
                        "end_ms": sent["end_ms"],
                        "text_en": sent["text_en"],
                    }
                )

        # Dictionary-attested collocations (2-4 tokens), e.g. "side effect", "artificial intelligence".
        n_tokens = len(tokens)
        for n in (2, 3, 4):
            for i in range(0, max(0, n_tokens - n + 1)):
                surface_span = tokens[i : i + n]
                lemma_span = lemmas[i : i + n]
                if surface_span[0] in STOPWORDS or surface_span[-1] in STOPWORDS:
                    continue
                if all(t in STOPWORDS for t in lemma_span):
                    continue
                s_key = " ".join(surface_span)
                l_key = " ".join(lemma_span)
                if s_key in PHRASE_MAP or l_key in PHRASE_MAP:
                    continue
                meaning = lexicon.lookup_phrase(s_key) or lexicon.lookup_phrase(l_key)
                if not meaning:
                    continue
                display = l_key if lexicon.lookup_phrase(l_key) else s_key
                if display in curated or display in {v["term"] for v in mined.values()}:
                    canonical = display
                    item = next(v for v in mined.values() if v["term"] == canonical)
                else:
                    clean_meaning = re.split(r"[；;，,]", meaning)[0].strip()[:30] or meaning[:30]
                    first_entry = lexicon.lookup(lemma_span[0])
                    tags = [t for t in lexicon.exam_tags(first_entry) if t in {"cet4", "cet6"}]
                    level = "cet6" if "cet6" in tags else ("cet4" if "cet4" in tags else (lexicon.level_of(first_entry) if first_entry else "cet6"))
                    if level in {"basic", "extended"}:
                        level = "cet6"
                    item = {
                        "term": display,
                        "term_key": display,
                        "item_type": "phrase",
                        "ipa": None,
                        "meaning_zh": clean_meaning,
                        "pos": None,
                        "level": level,
                        "cet_tags": tags,
                        "frequency": 0,
                        "contexts": [],
                        "_level": level,
                        "_words": n,
                        "_mined": True,
                    }
                    mined[display] = item
                item["frequency"] += 1
                if len(item["contexts"]) < 3:
                    item["contexts"].append(
                        {
                            "sentence_idx": sent["idx"],
                            "start_ms": sent["start_ms"],
                            "end_ms": sent["end_ms"],
                            "text_en": sent["text_en"],
                        }
                    )

    def finalize(item: dict, *, is_mined: bool) -> dict:
        word_count = item.pop("_words")
        level = item.pop("_level")
        item.pop("_mined", None)
        score = item["frequency"] * 9.0 + word_count * 3.0 + _LEVEL_WEIGHT.get(level, 5.0)
        if is_mined:
            score -= 2.5  # curated phrases are preferred on ties
        elif item["frequency"] < 2 and word_count < 3 and level == "cet4":
            score -= 2.0
        item["score"] = round(score, 2)
        item["reason"] = f"高频短语 · 出现 {item['frequency']} 次" if item["frequency"] > 1 else "重点短语 · 语境搭配"
        return item

    curated_list = [finalize(dict(v), is_mined=False) for v in curated.values()]
    curated_list.sort(key=lambda x: (-x["score"], -(x["frequency"] >= 2), x["term_key"]))
    results = curated_list[:limit]
    if len(results) < limit:
        used = {r["term_key"] for r in results}
        mined_list = [finalize(dict(v), is_mined=True) for v in mined.values() if v["term_key"] not in used]
        mined_list.sort(key=lambda x: (-x["score"], -(x["frequency"] >= 2), x["term_key"]))
        results.extend(mined_list[: limit - len(results)])
    return results
