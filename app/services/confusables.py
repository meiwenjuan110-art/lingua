"""Sound-alike (近似音) and look-alike (近似形) notes for vocabulary cards.

Four groups are computed offline and cached per word:
  * 近似音 (sounds): words that sound the same (whole / hole, site / sight / cite) or differ by a
    single phoneme (want / won't, quiet / quite, ship / sheep, went / want). Phonemes come from the
    CMU Pronouncing Dictionary (resources/cmudict.dict, BSD-style license).
  * 近似形 (forms): words with near-identical spelling (deliberate / delicate, diary / dairy,
    desert / dessert, quiet / quite ...), measured with a Damerau-Levenshtein distance over the
    built-in ECDICT word list.
  * 一词多音 (heteronyms): one spelling with different pronunciations / meanings (present, record,
    lead, read ...): a curated table plus automatic stress-shift detection from CMUdict.
  * 一词多义 (senses): multiple POS/meanings from the ECDICT translations.
  * Common words get a ``common`` flag (relative frequency / exam-tag estimate) so learners can see
    which of the confusable pair is more common.

All sources are offline and reproducible. Results are cached per word in memory (LRU) and
persisted in the ``confusable_cache`` table, so each word is computed only once across restarts.
"""
from __future__ import annotations

import re
import sqlite3
import threading
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

from app.services.lexicon import Lexicon, get_lexicon

ROOT = Path(__file__).resolve().parents[2]
CMUDICT_PATH = ROOT / "resources" / "cmudict.dict"
_SQLITE_PATH = Path(__file__).resolve().parents[2] / "data" / "dict" / "ecdict.sqlite"

_ARPA_TO_IPA = {
    "AA": "ɑ", "AE": "æ", "AH": "ʌ", "AO": "ɔ", "AW": "aʊ", "AY": "aɪ", "B": "b", "CH": "tʃ",
    "D": "d", "DH": "ð", "EH": "e", "ER": "ər", "EY": "eɪ", "F": "f", "G": "ɡ", "HH": "h",
    "IH": "ɪ", "IY": "iː", "JH": "dʒ", "K": "k", "L": "l", "M": "m", "N": "n", "NG": "ŋ",
    "OW": "oʊ", "OY": "ɔɪ", "P": "p", "R": "r", "S": "s", "SH": "ʃ", "T": "t", "TH": "θ",
    "UH": "ʊ", "UW": "uː", "V": "v", "W": "w", "Y": "j", "Z": "z", "ZH": "ʒ",
}

# Spelling variants between British and American English are not homophones worth comparing.
_VARIANT_FROM = [
    ("isations", "izations"), ("isation", "ization"), ("isations", "izations"), ("ising", "izing"),
    ("ised", "ized"), ("ises", "izes"), ("ise", "ize"), ("yse", "yze"), ("ysed", "yzed"), ("yses", "yzes"),
    ("our", "or"), ("ours", "ors"), ("oured", "ored"), ("ouring", "oring"), ("ourful", "orful"),
    ("tre", "ter"), ("tres", "ters"), ("bre", "ber"), ("gre", "ger"), ("logue", "log"), ("ogue", "og"),
    ("ence", "ense"), ("ences", "enses"), ("ck", "que"), ("que", "ck"), ("ae", "e"), ("oe", "e"),
    ("mme", "m"), ("programme", "program"), ("grey", "gray"), ("tyre", "tire"), ("kerb", "curb"),
    ("gaol", "jail"), ("mould", "mold"), ("plough", "plow"),
]


def _variant_key(word: str) -> str:
    w = word.lower()
    for a, b in _VARIANT_FROM:
        if b in w:
            w = w.replace(b, a)
    if w.endswith("ll"):
        w = w[:-1]
    return w


HOMOPHONE_TIPS: dict[tuple[str, ...], str] = {
    ("whole", "hole"): "whole 是“整个的、全部的”（形容词/名词）；hole 是“洞、孔”。",
    ("weak", "week"): "weak 是“虚弱的、薄弱的”；week 是“星期、周”。",
    ("wait", "weight"): "wait 是“等待”；weight 是“重量、体重”。",
    ("peace", "piece"): "peace 是“和平、平静”；piece 是“一块、一片”。",
    ("weather", "whether"): "weather 是“天气”；whether 是连词“是否”（whether … or …）。",
    ("flower", "flour"): "flower 是“花”；flour 是“面粉”。",
    ("break", "brake"): "break 是“打破、休息”；brake 是“刹车”。",
    ("mail", "male"): "mail 是“邮件、邮寄”；male 是“男性的、雄性”。",
    ("site", "sight", "cite"): "site 是“地点、网站”；sight 是“视力、景象”；cite 是动词“引用、举例”。",
    ("sight", "site", "cite"): "sight 是“视力、景象”；site 是“地点、网站”；cite 是动词“引用”。",
    ("cite", "site", "sight"): "cite 是动词“引用、举例”；site 是“地点、网站”；sight 是“视力、景象”。",
    ("right", "write", "rite"): "right 是“正确的、右边、权利”；write 是动词“写”；rite 是“仪式”。",
    ("write", "right"): "write 是动词“写”；right 是“正确的、右边、权利”。",
    ("hear", "here"): "hear 是动词“听见”；here 是“这里”（副词）。",
    ("here", "hear"): "here 是“这里”；hear 是动词“听见”。",
    ("meet", "meat"): "meet 是“遇见、会面”；meat 是不可数名词“肉”。",
    ("see", "sea"): "see 是动词“看见、明白”；sea 是名词“海”。",
    ("buy", "by", "bye"): "buy 是动词“买”；by 是介词“通过、在……旁边”；bye 是“再见”。",
    ("pair", "pear", "pare"): "pair 是“一双、一对”；pear 是“梨”；pare 是动词“削皮、削减”。",
    ("tail", "tale"): "tail 是“尾巴”；tale 是“故事、传说”。",
    ("vary", "very"): "vary 是动词“变化、不同”；very 是副词“非常”。",
    ("very", "vary"): "very 是副词“非常”；vary 是动词“变化、不同”。",
    ("accept", "except"): "accept 是“接受”；except 是介词“除……之外”。",
    ("affect", "effect"): "affect 通常是动词“影响”；effect 通常是名词“影响、效果”（have an effect on）。",
    ("principal", "principle"): "principal 是“校长、主要的”；principle 是“原则、原理”。",
    ("stationary", "stationery"): "stationary 是“静止的、不动的”；stationery 是“文具”。",
    ("compliment", "complement"): "compliment 是“称赞”；complement 是“补充物、补足”。",
    ("adapt", "adopt"): "adapt 是“适应、改编”；adopt 是“采纳、收养”。",
    ("lose", "loose"): "lose 是动词“失去、输掉”；loose 是形容词“松的”。",
    ("quiet", "quite"): "quiet 是“安静的”；quite 是副词“相当、非常”。",
    ("then", "than"): "then 是“然后、那时”；than 是比较级里的“比”。",
    ("advice", "advise"): "advice 是不可数名词“建议”；advise 是动词“建议”。",
    ("practice", "practise"): "practice 是名词“练习、实践”；practise 是英式动词“练习”。",
    ("its", "it's"): "its 是物主代词“它的”；it's = it is / it has。",
    ("their", "there", "they're"): "their 是“他们的”；there 是“那里”；they're = they are。",
    ("dessert", "desert"): "dessert 是“甜点”（两个 s）；desert 是“沙漠”或动词“抛弃”。",
    ("air", "heir"): "air 是“空气”；heir 是“继承人”。",
    ("pole", "poll"): "pole 是“杆、极（北极/南极）”；poll 是“民意调查、投票”。",
    ("sun", "son"): "sun 是“太阳”；son 是“儿子”。",
    ("course", "coarse"): "course 是“课程、过程、路线”；coarse 是“粗糙的、粗俗的”。",
    ("board", "bored"): "board 是“木板、董事会、登机/上船”；bored 是形容词“感到无聊的”。",
    ("die", "dye"): "die 是动词“死亡”；dye 是“染料、染色”。",
    ("flee", "flea"): "flee 是动词“逃走”；flea 是“跳蚤”。",
    ("grate", "great"): "grate 是“磨碎、发出刺耳声”；great 是“伟大的、极好的”。",
    ("plain", "plane"): "plain 是“平原、朴素的、清楚的”；plane 是“飞机、平面”。",
    ("pray", "prey"): "pray 是“祈祷”；prey 是“猎物”。",
    ("rain", "reign", "rein"): "rain 是“雨”；reign 是“统治”；rein 是“缰绳”。",
    ("role", "roll"): "role 是“角色、作用”；roll 是“卷、滚动、名单”。",
    ("steal", "steel"): "steal 是动词“偷”；steel 是名词“钢”。",
    ("threw", "through"): "threw 是 throw 的过去式“扔”；through 是介词“穿过、通过”。",
    ("which", "witch"): "which 是疑问词/关系代词“哪一个”；witch 是“女巫”。",
    ("wood", "would"): "wood 是“木头、树林”；would 是 will 的过去式/情态动词。",
}

# Curated heteronyms: same spelling, different pronunciation and meaning.
HOMOGRAPH_NOTES: dict[str, dict] = {
    "lead": {"variants": [
        {"ipa": "/liːd/", "pos": "v./n.", "meaning_zh": "领导；带领；领先；主角", "example": "She will lead the team."},
        {"ipa": "/led/", "pos": "n.", "meaning_zh": "铅；铅笔芯", "example": "The pipe is made of lead."},
    ], "tip": "动词“领导”读 /liːd/（过去式 led 读 /led/）；名词“铅”也读 /led/。"},
    "read": {"variants": [
        {"ipa": "/riːd/", "pos": "v.", "meaning_zh": "读；阅读（原形 / 现在时）", "example": "I read the news every morning."},
        {"ipa": "/red/", "pos": "v.", "meaning_zh": "读（过去式 / 过去分词）", "example": "I read the news yesterday."},
    ], "tip": "拼写相同，时态不同读音不同：原形读 /riːd/，过去式/过去分词读 /red/。"},
    "live": {"variants": [
        {"ipa": "/lɪv/", "pos": "v.", "meaning_zh": "居住；生活；活着", "example": "They live in Beijing."},
        {"ipa": "/laɪv/", "pos": "adj./adv.", "meaning_zh": "现场直播的；活生生的", "example": "a live concert"},
    ], "tip": "动词“居住/生活”读 /lɪv/；形容词“现场直播的/活的”读 /laɪv/。"},
    "wind": {"variants": [
        {"ipa": "/wɪnd/", "pos": "n.", "meaning_zh": "风", "example": "The wind is strong today."},
        {"ipa": "/waɪnd/", "pos": "v.", "meaning_zh": "蜿蜒；缠绕；上发条", "example": "The road winds up the hill."},
    ], "tip": "名词“风”读 /wɪnd/；动词“蜿蜒、缠绕、上发条”读 /waɪnd/。"},
    "tear": {"variants": [
        {"ipa": "/tɪr/", "pos": "n.", "meaning_zh": "眼泪；泪滴", "example": "Tears ran down her face."},
        {"ipa": "/ter/", "pos": "v./n.", "meaning_zh": "撕碎；撕裂；破洞", "example": "He tore the letter in half."},
    ], "tip": "“眼泪”读 /tɪr/；“撕碎”读 /ter/（过去式 tore）。"},
    "close": {"variants": [
        {"ipa": "/kloʊz/", "pos": "v.", "meaning_zh": "关闭；结束", "example": "Please close the door."},
        {"ipa": "/kloʊs/", "pos": "adj./adv.", "meaning_zh": "近的；亲密的；接近地", "example": "They are close friends."},
    ], "tip": "动词“关闭”读 /kloʊz/；形容词“近的、亲密的”读 /kloʊs/。"},
    "use": {"variants": [
        {"ipa": "/juːz/", "pos": "v.", "meaning_zh": "使用；利用", "example": "We use data to make maps."},
        {"ipa": "/juːs/", "pos": "n.", "meaning_zh": "使用；用途", "example": "The machine is out of use."},
    ], "tip": "动词读 /juːz/（use a tool）；名词读 /juːs/（the use of tools）。"},
    "present": {"variants": [
        {"ipa": "/ˈpreznt/", "pos": "n./adj.", "meaning_zh": "礼物；现在；出席的；当前的", "example": "Everyone was present at the meeting."},
        {"ipa": "/prɪˈzent/", "pos": "v.", "meaning_zh": "呈现；赠送；介绍", "example": "She presented the results."},
    ], "tip": "名词/形容词重音在前 /ˈpreznt/；动词重音在后 /prɪˈzent/。"},
    "record": {"variants": [
        {"ipa": "/ˈrekərd/", "pos": "n.", "meaning_zh": "记录；唱片；纪录", "example": "Keep a record of your progress."},
        {"ipa": "/rɪˈkɔːrd/", "pos": "v.", "meaning_zh": "记录；录制", "example": "Record your voice."},
    ], "tip": "名词重音在前 /ˈrekərd/；动词重音在后 /rɪˈkɔːrd/。"},
    "object": {"variants": [
        {"ipa": "/ˈɑːbdʒekt/", "pos": "n.", "meaning_zh": "物体；目标；宾语", "example": "a strange object in the sky"},
        {"ipa": "/əbˈdʒekt/", "pos": "v.", "meaning_zh": "反对；抗议", "example": "They objected to the plan."},
    ], "tip": "名词“物体/目标”重音在前；动词“反对”重音在后。"},
    "project": {"variants": [
        {"ipa": "/ˈprɑːdʒekt/", "pos": "n.", "meaning_zh": "项目；工程；课题", "example": "a research project"},
        {"ipa": "/prəˈdʒekt/", "pos": "v.", "meaning_zh": "投射；预计；展现", "example": "The map projects the earth onto a flat surface."},
    ], "tip": "名词重音在前 /ˈprɑːdʒekt/；动词重音在后 /prəˈdʒekt/。"},
    "produce": {"variants": [
        {"ipa": "/prəˈduːs/", "pos": "v.", "meaning_zh": "生产；产生；制作", "example": "Plants produce oxygen."},
        {"ipa": "/ˈproʊduːs/", "pos": "n.", "meaning_zh": "农产品（不可数）", "example": "fresh local produce"},
    ], "tip": "动词“生产”读 /prəˈduːs/；名词“农产品”读 /ˈproʊduːs/。"},
    "contract": {"variants": [
        {"ipa": "/ˈkɑːntrækt/", "pos": "n.", "meaning_zh": "合同；契约", "example": "sign a contract"},
        {"ipa": "/kənˈtrækt/", "pos": "v.", "meaning_zh": "收缩；感染（疾病）；订约", "example": "Metal contracts when it cools."},
    ], "tip": "名词重音在前；动词重音在后。"},
    "desert": {"variants": [
        {"ipa": "/ˈdezərt/", "pos": "n.", "meaning_zh": "沙漠", "example": "the Sahara Desert"},
        {"ipa": "/dɪˈzɜːrt/", "pos": "v.", "meaning_zh": "抛弃；遗弃；擅离", "example": "He deserted his family."},
    ], "tip": "名词“沙漠”重音在前 /ˈdezərt/；动词“抛弃”重音在后 /dɪˈzɜːrt/（注意与 dessert 甜点区分）。"},
    "refuse": {"variants": [
        {"ipa": "/rɪˈfjuːz/", "pos": "v.", "meaning_zh": "拒绝；不肯", "example": "She refused to answer."},
        {"ipa": "/ˈrefjuːs/", "pos": "n.", "meaning_zh": "垃圾；废弃物", "example": "household refuse"},
    ], "tip": "动词“拒绝”读 /rɪˈfjuːz/；名词“垃圾”读 /ˈrefjuːs/。"},
    "content": {"variants": [
        {"ipa": "/ˈkɑːntent/", "pos": "n./adj.", "meaning_zh": "内容；含量；满意的", "example": "the content of the course"},
        {"ipa": "/kənˈtent/", "pos": "adj./v.", "meaning_zh": "满足的；使满足", "example": "He was content with the result."},
    ], "tip": "“内容/满意的”读 /ˈkɑːntent/；动词“使满足”读 /kənˈtent/。"},
    "minute": {"variants": [
        {"ipa": "/ˈmɪnɪt/", "pos": "n.", "meaning_zh": "分钟；片刻", "example": "Wait a minute."},
        {"ipa": "/maɪˈnuːt/", "pos": "adj.", "meaning_zh": "微小的；细致的", "example": "minute details"},
    ], "tip": "“分钟”读 /ˈmɪnɪt/；形容词“微小的、细致的”读 /maɪˈnuːt/。"},
    "bow": {"variants": [
        {"ipa": "/boʊ/", "pos": "n./v.", "meaning_zh": "弓；蝴蝶结；鞠躬", "example": "tie a bow"},
        {"ipa": "/baʊ/", "pos": "v./n.", "meaning_zh": "鞠躬；低头；船头", "example": "bow to the audience"},
    ], "tip": "“弓/蝴蝶结”常读 /boʊ/；“鞠躬/船头”读 /baʊ/。"},
    "sow": {"variants": [
        {"ipa": "/soʊ/", "pos": "v.", "meaning_zh": "播种；散布", "example": "Farmers sow seeds in spring."},
        {"ipa": "/saʊ/", "pos": "n.", "meaning_zh": "母猪", "example": "a sow and her piglets"},
    ], "tip": "动词“播种”读 /soʊ/；名词“母猪”读 /saʊ/。"},
    "wound": {"variants": [
        {"ipa": "/wuːnd/", "pos": "n./v.", "meaning_zh": "伤口；伤害", "example": "clean the wound"},
        {"ipa": "/waʊnd/", "pos": "v.", "meaning_zh": "wind 的过去式：缠绕；蜿蜒", "example": "He wound the rope around the post."},
    ], "tip": "“伤口/伤害”读 /wuːnd/；wind 的过去式“缠绕”读 /waʊnd/。"},
    "bass": {"variants": [
        {"ipa": "/beɪs/", "pos": "adj./n.", "meaning_zh": "低音的；男低音；贝斯", "example": "a bass guitar"},
        {"ipa": "/bæs/", "pos": "n.", "meaning_zh": "鲈鱼（一种鱼）", "example": "grilled bass"},
    ], "tip": "音乐相关读 /beɪs/；鱼“鲈鱼”读 /bæs/。"},
    "does": {"variants": [
        {"ipa": "/dʌz/", "pos": "v.", "meaning_zh": "do 的第三人称单数", "example": "She does her homework."},
        {"ipa": "/doʊz/", "pos": "n.", "meaning_zh": "doe 的复数：雌鹿", "example": "two does in the field"},
    ], "tip": "助动词“做”读 /dʌz/；名词复数“雌鹿”读 /doʊz/。"},
    "separate": {"variants": [
        {"ipa": "/ˈseprət/", "pos": "adj.", "meaning_zh": "分开的；单独的", "example": "two separate rooms"},
        {"ipa": "/ˈsepəreɪt/", "pos": "v.", "meaning_zh": "分开；分离", "example": "Separate the egg whites."},
    ], "tip": "形容词词尾读轻音 /-rət/；动词词尾读 /-reɪt/。"},
    "graduate": {"variants": [
        {"ipa": "/ˈɡrædʒuət/", "pos": "n./adj.", "meaning_zh": "毕业生；研究生的", "example": "a college graduate"},
        {"ipa": "/ˈɡrædʒueɪt/", "pos": "v.", "meaning_zh": "毕业", "example": "She graduated last year."},
    ], "tip": "名词/形容词词尾读 /-ət/；动词读 /-eɪt/。"},
    "estimate": {"variants": [
        {"ipa": "/ˈestɪmeɪt/", "pos": "v.", "meaning_zh": "估计；估算", "example": "We estimate the cost at $500."},
        {"ipa": "/ˈestɪmət/", "pos": "n.", "meaning_zh": "估计；估价", "example": "a rough estimate"},
    ], "tip": "动词词尾读 /-meɪt/；名词词尾读 /-mət/。"},
    "associate": {"variants": [
        {"ipa": "/əˈsoʊsieɪt/", "pos": "v.", "meaning_zh": "联想；联系；交往", "example": "People associate green with nature."},
        {"ipa": "/əˈsoʊsiət/", "pos": "n./adj.", "meaning_zh": "同事；伙伴；副的；准的", "example": "an associate professor"},
    ], "tip": "动词词尾读 /-eɪt/；名词/形容词词尾读 /-ət/。"},
    "appropriate": {"variants": [
        {"ipa": "/əˈproʊpriət/", "pos": "adj.", "meaning_zh": "合适的；恰当的", "example": "an appropriate answer"},
        {"ipa": "/əˈproʊprieɪt/", "pos": "v.", "meaning_zh": "拨出（款项）；挪用；占用", "example": "funds appropriated for research"},
    ], "tip": "形容词词尾读 /-ət/；动词词尾读 /-eɪt/。"},
    "delegate": {"variants": [
        {"ipa": "/ˈdelɪɡət/", "pos": "n.", "meaning_zh": "代表；会议代表", "example": "a delegate to the conference"},
        {"ipa": "/ˈdelɪɡeɪt/", "pos": "v.", "meaning_zh": "委派；授权；下放", "example": "Delegate tasks to your team."},
    ], "tip": "名词词尾读 /-ɡət/；动词词尾读 /-ɡeɪt/。"},
    "advocate": {"variants": [
        {"ipa": "/ˈædvəkeɪt/", "pos": "v.", "meaning_zh": "提倡；主张；拥护", "example": "They advocate clean energy."},
        {"ipa": "/ˈædvəkət/", "pos": "n.", "meaning_zh": "倡导者；拥护者；律师", "example": "an advocate for education"},
    ], "tip": "动词词尾读 /-keɪt/；名词词尾读 /-kət/。"},
    "moderate": {"variants": [
        {"ipa": "/ˈmɑːdərət/", "pos": "adj./n.", "meaning_zh": "温和的；适度的；温和派", "example": "moderate exercise"},
        {"ipa": "/ˈmɑːdəreɪt/", "pos": "v.", "meaning_zh": "缓和；主持（讨论）；调节", "example": "moderate a debate"},
    ], "tip": "形容词词尾读 /-rət/；动词词尾读 /-reɪt/。"},
    "alternate": {"variants": [
        {"ipa": "/ˈɔːltərnət/", "pos": "adj./n.", "meaning_zh": "交替的；轮流的；候补者", "example": "alternate weeks"},
        {"ipa": "/ˈɔːltərneɪt/", "pos": "v.", "meaning_zh": "交替；轮流", "example": "Day alternates with night."},
    ], "tip": "形容词词尾读 /-nət/；动词词尾读 /-neɪt/。"},
    "resume": {"variants": [
        {"ipa": "/rɪˈzuːm/", "pos": "v.", "meaning_zh": "重新开始；恢复；继续", "example": "Resume the meeting after lunch."},
        {"ipa": "/ˈrezjuːmeɪ/", "pos": "n.", "meaning_zh": "简历；个人履历（r é sum é）", "example": "Send us your resume."},
    ], "tip": "动词“恢复”读 /rɪˈzuːm/；名词“简历”读 /ˈrezjuːmeɪ/。"},
    "conduct": {"variants": [
        {"ipa": "/kənˈdʌkt/", "pos": "v.", "meaning_zh": "进行；实施；引导；指挥", "example": "conduct a study"},
        {"ipa": "/ˈkɑːndʌkt/", "pos": "n.", "meaning_zh": "行为；举止；管理方式", "example": "a code of conduct"},
    ], "tip": "动词重音在后；名词重音在前。"},
    "conflict": {"variants": [
        {"ipa": "/ˈkɑːnflɪkt/", "pos": "n.", "meaning_zh": "冲突；矛盾；争执", "example": "a conflict of interest"},
        {"ipa": "/kənˈflɪkt/", "pos": "v.", "meaning_zh": "冲突；抵触；相矛盾", "example": "The two accounts conflict."},
    ], "tip": "名词重音在前；动词重音在后。"},
    "permit": {"variants": [
        {"ipa": "/pərˈmɪt/", "pos": "v.", "meaning_zh": "允许；准许", "example": "Weather permits a picnic."},
        {"ipa": "/ˈpɜːrmɪt/", "pos": "n.", "meaning_zh": "许可证；执照", "example": "a work permit"},
    ], "tip": "动词重音在后；名词重音在前。"},
    "rebel": {"variants": [
        {"ipa": "/rɪˈbel/", "pos": "v.", "meaning_zh": "反叛；反抗；造反", "example": "Teenagers often rebel against rules."},
        {"ipa": "/ˈrebl/", "pos": "n.", "meaning_zh": "反叛者；叛逆者", "example": "He is a rebel at heart."},
    ], "tip": "动词重音在后；名词重音在前。"},
    "suspect": {"variants": [
        {"ipa": "/səˈspekt/", "pos": "v.", "meaning_zh": "怀疑；猜想", "example": "I suspect he is right."},
        {"ipa": "/ˈsʌspekt/", "pos": "n.", "meaning_zh": "嫌疑犯；可疑分子", "example": "the main suspect"},
    ], "tip": "动词重音在后；名词重音在前。"},
    "increase": {"variants": [
        {"ipa": "/ɪnˈkriːs/", "pos": "v.", "meaning_zh": "增加；增长；提高", "example": "Prices increased sharply."},
        {"ipa": "/ˈɪŋkriːs/", "pos": "n.", "meaning_zh": "增加；增长；增幅", "example": "a sharp increase in prices"},
    ], "tip": "动词重音在后；名词重音在前。"},
    "decrease": {"variants": [
        {"ipa": "/dɪˈkriːs/", "pos": "v.", "meaning_zh": "减少；降低", "example": "Sales decreased last year."},
        {"ipa": "/ˈdiːkriːs/", "pos": "n.", "meaning_zh": "减少；下降；减少量", "example": "a decrease in traffic"},
    ], "tip": "动词重音在后；名词重音在前。"},
    "survey": {"variants": [
        {"ipa": "/ˈsɜːrveɪ/", "pos": "n.", "meaning_zh": "调查；测量；概览", "example": "a recent survey"},
        {"ipa": "/sərˈveɪ/", "pos": "v.", "meaning_zh": "调查；勘测；审视", "example": "We surveyed 500 students."},
    ], "tip": "名词重音在前；动词重音在后。"},
    "export": {"variants": [
        {"ipa": "/ɪkˈspɔːrt/", "pos": "v.", "meaning_zh": "出口；输出", "example": "China exports electronics."},
        {"ipa": "/ˈekspɔːrt/", "pos": "n.", "meaning_zh": "出口；出口商品", "example": "oil exports"},
    ], "tip": "动词重音在后；名词重音在前。"},
    "import": {"variants": [
        {"ipa": "/ɪmˈpɔːrt/", "pos": "v.", "meaning_zh": "进口；输入；引进", "example": "They import coffee."},
        {"ipa": "/ˈɪmpɔːrt/", "pos": "n.", "meaning_zh": "进口；进口商品", "example": "food imports"},
    ], "tip": "动词重音在后；名词重音在前。"},
    "progress": {"variants": [
        {"ipa": "/ˈprɑːɡres/", "pos": "n.", "meaning_zh": "进步；进展；前进", "example": "make progress"},
        {"ipa": "/prəˈɡres/", "pos": "v.", "meaning_zh": "前进；进展；推进", "example": "The project is progressing well."},
    ], "tip": "名词重音在前 /ˈprɑːɡres/；动词重音在后 /prəˈɡres/。"},
    "subject": {"variants": [
        {"ipa": "/ˈsʌbdʒɪkt/", "pos": "n./adj.", "meaning_zh": "科目；主题；主语；受……支配的", "example": "a difficult subject"},
        {"ipa": "/səbˈdʒekt/", "pos": "v.", "meaning_zh": "使遭受；使服从", "example": "subject the data to analysis"},
    ], "tip": "名词重音在前；动词重音在后。"},
    "insult": {"variants": [
        {"ipa": "/ɪnˈsʌlt/", "pos": "v.", "meaning_zh": "侮辱；辱骂", "example": "He insulted her."},
        {"ipa": "/ˈɪnsʌlt/", "pos": "n.", "meaning_zh": "侮辱；冒犯", "example": "an insult to readers"},
    ], "tip": "动词重音在后；名词重音在前。"},
}


def _load_cmudict(path: Path = CMUDICT_PATH) -> dict[str, list[tuple[str, ...]]]:
    entries: dict[str, list[tuple[str, ...]]] = defaultdict(list)
    try:
        with open(path, encoding="utf-8", errors="ignore") as fh:
            for line in fh:
                if not line or line.startswith(";;;"):
                    continue
                parts = line.split()
                if len(parts) < 2:
                    continue
                word = re.sub(r"\(\d+\)$", "", parts[0]).lower()
                phones = tuple(parts[1:])
                if phones not in entries[word]:
                    entries[word].append(phones)
    except OSError:
        return {}
    return dict(entries)


_CMU_CACHE: dict[str, list[tuple[str, ...]]] | None = None
_PHONE_INDEX: dict[tuple[str, ...], set[str]] | None = None
_STRESS_INDEX: dict[tuple[str, ...], set[tuple[str, ...]]] | None = None


def _ensure_index() -> None:
    global _CMU_CACHE, _PHONE_INDEX, _STRESS_INDEX
    if _PHONE_INDEX is not None:
        return
    entries = _load_cmudict()
    _CMU_CACHE = entries
    phones: dict[tuple[str, ...], set[str]] = defaultdict(set)
    stress: dict[tuple[str, ...], set[tuple[str, ...]]] = defaultdict(set)
    for word, prons in entries.items():
        for pron in prons:
            key = tuple(re.sub(r"\d$", "", ph) for ph in pron)
            phones[key].add(word)
            stress[word].add(key)
    _PHONE_INDEX = dict(phones)
    _STRESS_INDEX = dict(stress)


def _arpa_ipa(pron: tuple[str, ...]) -> str:
    out: list[str] = []
    for ph in pron:
        stress = ph[-1] if ph[-1:].isdigit() else ""
        base = ph[:-1] if stress else ph
        piece = _ARPA_TO_IPA.get(base, base.lower())
        if stress == "1":
            piece = "ˈ" + piece
        elif stress == "2":
            piece = "ˌ" + piece
        out.append(piece)
    return "/" + "".join(out) + "/"


def _index_sqlite() -> sqlite3.Connection | None:
    if not _SQLITE_PATH.exists():
        return None
    try:
        conn = sqlite3.connect(f"file:{_SQLITE_PATH}?mode=ro", uri=True, timeout=5)
        conn.execute("SELECT 1 FROM entries LIMIT 1")
        return conn
    except sqlite3.Error:
        return None


@lru_cache(maxsize=1)
def _freq_ranks() -> dict[str, int]:
    conn = _index_sqlite()
    if conn is None:
        return {}
    try:
        rows = conn.execute("SELECT word, rank FROM freq_rank").fetchall()
    except sqlite3.Error:
        rows = []
    finally:
        conn.close()
    return {str(w).lower(): int(r) for w, r in rows}


def _short_meaning(text: str, limit: int = 30) -> str:
    """Compact dictionary gloss for chips: drop POS/domain markers and cut at a natural break."""
    value = re.sub(r"\[[^\]]{1,8}\]", "", text or "")
    value = re.sub(r"^[a-zA-Z&]{1,6}\.\s*", "", value.strip())
    value = re.sub(r"\s+", " ", value).strip(" ；;，,。")
    if len(value) <= limit:
        return value
    cut = max(value.rfind("；", 0, limit), value.rfind("，", 0, limit), value.rfind(",", 0, limit), value.rfind(";", 0, limit))
    return (value[:cut] if cut >= 6 else value[:limit]) + "…"


def _is_name_sense(text: str) -> bool:
    return ("人名" in text) or ("姓氏" in text) or ("地名" in text)


def _senses_for(term: str, limit: int = 3) -> list[dict]:
    conn = _index_sqlite()
    if conn is None:
        return []
    try:
        row = conn.execute("SELECT translation FROM entries WHERE word = ? LIMIT 1", (term.lower(),)).fetchone()
    except sqlite3.Error:
        row = None
    finally:
        conn.close()
    if not row or not row[0]:
        return []
    raw = str(row[0]).replace("\\n", "\n")
    lines = [re.sub(r"\s+", " ", line).strip() for line in raw.split("\n") if line.strip()]
    senses: list[dict] = []
    for line in lines:
        m = re.match(r"^([a-zA-Z]+)\.\s*(.+)$", line)
        if m:
            pos, body = m.group(1) + ".", m.group(2)
        else:
            pos, body = "", line
        # Split by Chinese semicolon into short senses; keep the first two per POS line.
        parts = [p.strip(" ；;，,。") for p in re.split(r"[；;]", body) if p.strip(" ；;，,。")]
        for part in parts[:2]:
            part = re.sub(r"[（(][^）)]{0,12}[）)]", "", part).strip()
            part = re.sub(r"\[[^\]]{1,8}\]", "", part).strip()
            if not part or _is_name_sense(part):
                continue
            sense = {"pos": pos, "meaning_zh": part[:34]}
            if all((s["pos"], s["meaning_zh"]) != (sense["pos"], sense["meaning_zh"]) for s in senses):
                senses.append(sense)
            if len(senses) >= limit:
                return senses
    return senses


_CURATED_SOUND_GLOSS: dict[str, str] = {
    "won't": "will not 的缩写：不会；不愿意",
    "wont": "adj. 习惯于……的；n. 习惯",
}

# Relative "how common is this word" hints for words absent from the 10k frequency list.
_PROMINENCE_OVERRIDES: dict[str, float] = {
    "won't": 2800, "wont": 40, "delicate": 8000, "deliberate": 7800, "deliberation": 60,
}
_TAG_WEIGHTS = {"cet4": 40, "cet6": 35, "gk": 30, "zk": 15, "ky": 30, "tem4": 25, "ielts": 20, "toefl": 20, "tem8": 15, "gre": 8}

_NEAR_SOUND_TIPS: dict[frozenset[str], str] = {
    frozenset(("want", "won't")): "want /wɑːnt/ 想要；won't /woʊnt/ = will not“不会、不愿意”。只差一个元音，听力里最容易混。",
    frozenset(("quiet", "quite")): "quiet /ˈkwaɪət/ 安静的（比 quite 多一个弱读 /ə/）；quite /kwaɪt/ 相当、完全。",
    frozenset(("adapt", "adopt")): "adapt /əˈdæpt/ 适应、改编；adopt /əˈdɑːpt/ 采纳、收养。",
    frozenset(("affect", "effect")): "affect /əˈfekt/ 动词“影响”；effect /ɪˈfekt/ 多为名词“影响、效果”。",
    frozenset(("accept", "except")): "accept /əkˈsept/ 接受；except /ɪkˈsept/ 除……之外。",
    frozenset(("desert", "dessert")): "desert /ˈdezərt/ 沙漠；dessert /dɪˈzɜːrt/ 甜点（重音在后）。",
    frozenset(("live", "leave")): "live /lɪv/ 居住；leave /liːv/ 离开，注意 /ɪ/ 与 /iː/ 的长短。",
    frozenset(("ship", "sheep")): "ship /ʃɪp/ 船（短音 /ɪ/）；sheep /ʃiːp/ 绵羊（长音 /iː/）。",
    frozenset(("bad", "bed")): "bad /bæd/ 坏的；bed /bed/ 床，注意 /æ/ 与 /e/ 的口型区别。",
    frozenset(("work", "walk")): "work /wɜːrk/ 工作；walk /wɔːk/ 走路。",
    frozenset(("though", "thought")): "though /ðoʊ/ 虽然；thought /θɔːt/ 想法（think 的过去式），注意尾音 /t/。",
    frozenset(("aboard", "abroad")): "aboard /əˈbɔːrd/ 在船 / 飞机上；abroad /əˈbrɔːd/ 在国外。",
    frozenset(("angel", "angle")): "angel /ˈeɪndʒl/ 天使；angle /ˈæŋɡl/ 角度。",
    frozenset(("diary", "dairy")): "diary /ˈdaɪəri/ 日记；dairy /ˈderi/ 乳制品。",
    frozenset(("fill", "feel")): "fill /fɪl/ 填满；feel /fiːl/ 感觉。",
    frozenset(("sit", "seat")): "sit /sɪt/ 坐（动词）；seat /siːt/ 座位（名词）。",
    frozenset(("rise", "raise")): "rise /raɪz/ 上升（不及物）；raise /reɪz/ 举起、提高（及物）。",
}

_FORM_TIPS: dict[frozenset[str], str] = {
    frozenset(("deliberate", "delicate")): "deliberate /dɪˈlɪbərət/ 故意的、深思熟虑的；delicate /ˈdelɪkət/ 微妙的、易碎的、精致的。拼写只差中间 -ber- 与 -c-，写作时最容易混。",
    frozenset(("quiet", "quite")): "quiet 安静的（形容词）；quite 相当、完全（副词）。词尾 e / t 顺序不同。",
    frozenset(("diary", "dairy")): "diary 日记（i 在前）；dairy 乳制品、奶牛的。",
    frozenset(("adapt", "adopt")): "adapt 适应、改编；adopt 采纳、收养。中间是 a 还是 o 要看清。",
    frozenset(("desert", "dessert")): "desert 沙漠、抛弃（一个 s）；dessert 甜点（两个 s，重音在后）。",
    frozenset(("through", "thorough")): "through 穿过、通过；thorough 彻底的（多一个 o，读音 /ˈθɜːroʊ/）。",
    frozenset(("though", "thought")): "though 虽然；thought 想法 / think 的过去式，词尾多一个 t。",
    frozenset(("aboard", "abroad")): "aboard 在船 / 飞机上；abroad 在国外。",
    frozenset(("angel", "angle")): "angel 天使；angle 角度。",
    frozenset(("loose", "lose")): "loose 松的（形容词，两个 o）；lose 失去、输掉（动词，一个 o）。",
    frozenset(("advice", "advise")): "advice 名词“建议”；advise 动词“建议”。",
    frozenset(("practice", "practise")): "practice 名词“练习”；practise 英式动词“练习”。",
    frozenset(("affect", "effect")): "affect 动词“影响”；effect 名词“影响、效果”。",
    frozenset(("accept", "except")): "accept 接受；except 除……之外。",
    frozenset(("breath", "breathe")): "breath /breθ/ 名词“呼吸”；breathe /briːð/ 动词“呼吸”。",
    frozenset(("cloth", "clothes")): "cloth 布料；clothes 衣服（复数）。",
    frozenset(("live", "life")): "live 居住、生活（动词）；life 生活、生命（名词）。",
    frozenset(("sit", "seat")): "sit 坐（动词）；seat 座位（名词）。",
    frozenset(("rise", "raise")): "rise 上升（不及物）；raise 举起、提高（及物）。",
}

_DERIV_SUFFIXES = (
    "ations", "ation", "itions", "ition", "tions", "tion", "sions", "sion", "ments", "ment",
    "nesses", "ness", "ities", "ity", "ically", "ical", "ally", "ously", "ous", "ively", "ive",
    "fully", "ful", "lessly", "less", "ings", "ing", "ied", "ies", "ed", "es", "s", "ers", "er",
    "ors", "or", "ists", "ist", "isms", "ism", "ables", "able", "ibles", "ible", "ly", "y", "al",
)
_VOWELS = {"AA", "AE", "AH", "AO", "AW", "AY", "EH", "ER", "EY", "IH", "IY", "OW", "OY", "UH", "UW"}
# Consonant swaps that Chinese learners commonly confuse; other consonant swaps are ignored.
_CONSONANT_PAIRS = {
    frozenset(p) for p in (
        ("R", "L"), ("N", "L"), ("W", "V"), ("S", "TH"), ("Z", "DH"), ("T", "TH"), ("D", "DH"),
        ("S", "SH"), ("Z", "ZH"), ("CH", "SH"), ("JH", "ZH"), ("P", "B"), ("T", "D"), ("K", "G"),
        ("F", "V"), ("S", "Z"), ("M", "N"), ("N", "NG"), ("F", "H"),
    )
}
_BLOCKLIST = {"shit", "fuck", "fucked", "fucking", "cunt", "bitch", "dick", "cock", "piss", "slut", "whore", "ass", "asses"}
_PROPER_RE = re.compile(r"[\(（][A-Z][a-z]+[\)）]|人名|姓氏|地名|男子名|女子名")

_ALL_PHONES: list[str] | None = None
_FORM_INDEX: dict[str, list[tuple[str, str]]] | None = None


def _prominence(term: str, tags: str = "") -> float:
    """Rough frequency / exam-importance score (higher = more common)."""
    key = (term or "").lower()
    if key in _PROMINENCE_OVERRIDES:
        return float(_PROMINENCE_OVERRIDES[key])
    score = 0.0
    rank = _freq_ranks().get(key)
    if rank:
        score += 10000.0 - min(rank, 9999)
    for tag in (tags or "").split():
        score += _TAG_WEIGHTS.get(tag, 0)
    return score


def _tags_for(term: str, lexicon: Lexicon) -> str:
    entry = lexicon.lookup(term)
    return " ".join(entry.tags or []) if entry is not None else ""


def _lexicon_entry(term: str, lexicon: Lexicon) -> tuple[object | None, str]:
    """Return (entry, lemma). Inflected words such as 'went' fall back to their base entry."""
    entry = lexicon.lookup(term)
    if entry is not None and entry.translation:
        return entry, ""
    lemma = lexicon.lemmatize(term)
    if lemma and lemma != term:
        base = lexicon.lookup(lemma)
        if base is not None and base.translation:
            return base, lemma
    return None, ""


def _is_proper_entry(entry) -> bool:
    return bool(_PROPER_RE.search(entry.translation or ""))


def _make_item(term, lexicon, *, kind, note, common, entry=None, lemma="", ipa_hint="") -> dict:
    if entry is None:
        entry, lemma = _lexicon_entry(term, lexicon)
    ipa = ipa_hint or ""
    meaning = ""
    level = "extended"
    if entry is not None:
        ipa = ipa or lexicon.display_ipa(entry)
        meaning = _short_meaning(lexicon.concise_meaning(entry.translation, max_len=60), 28)
        level = lexicon.level_of(entry)
    if not meaning:
        meaning = _CURATED_SOUND_GLOSS.get(term, "")
    if not ipa and _CMU_CACHE:
        prons = _CMU_CACHE.get(term)
        if prons:
            ipa = _arpa_ipa(prons[0])
    if lemma and meaning:
        meaning = _short_meaning(f"{lemma} 的变形：{meaning}", 30)
    return {
        "term": term,
        "ipa": ipa or None,
        "meaning_zh": meaning,
        "level": level,
        "kind": kind,
        "note": note,
        "common": bool(common),
    }


def _derived_pair(a: str, b: str) -> bool:
    """True when one word is a morphological / derivational form of the other."""
    def norm(w: str) -> str:
        w = w.lower()
        if w.endswith("ate") and len(w) > 5:
            return w[:-1]
        if w.endswith("e"):
            return w[:-1]
        if w.endswith("y") and len(w) > 3:
            return w[:-1] + "i"
        return w

    if len(a) < 3 or len(b) < 3:
        return False
    for cand, base in ((b, a), (a, b)):
        for suf in _DERIV_SUFFIXES:
            if len(cand) > len(suf) + 2 and cand.endswith(suf):
                stem = cand[: -len(suf)]
                if stem == base or stem + "e" == base or stem == norm(base) or norm(stem) == norm(base):
                    return True
    return False


def _ensure_all_phones() -> list[str]:
    global _ALL_PHONES
    if _ALL_PHONES is None:
        _ensure_index()
        phones: set[str] = set()
        for prons in (_CMU_CACHE or {}).values():
            for pron in prons:
                for ph in pron:
                    phones.add(re.sub(r"\d$", "", ph))
        _ALL_PHONES = sorted(phones)
    return _ALL_PHONES


def _exact_homophones(term: str, lexicon: Lexicon) -> list[dict]:
    _ensure_index()
    if not _CMU_CACHE:
        return []
    prons = _CMU_CACHE.get(term)
    if not prons:
        return []
    mates: set[str] = set()
    for pron in prons:
        key = tuple(re.sub(r"\d$", "", ph) for ph in pron)
        mates |= _PHONE_INDEX.get(key, set())
    mates.discard(term)
    ranks = _freq_ranks()
    target_key = _variant_key(term)
    filtered: list[str] = []
    for mate in mates:
        if not mate or "'" in mate or len(mate) < 2 or mate.endswith("'s"):
            continue
        if mate == term or _variant_key(mate) == target_key:
            continue
        filtered.append(mate)
    scored: list[tuple[int, int, int, str]] = []
    for mate in filtered:
        entry = lexicon.lookup(mate)
        if entry is None or not entry.translation:
            continue
        if _is_proper_entry(entry):
            continue
        rank = ranks.get(mate, 0)
        if not rank and len(mate) <= 3:
            continue
        scored.append((0 if rank else 1, rank or 10_000, len(mate), mate))
    scored.sort()
    out: list[dict] = []
    for _rare, _rank, _len, mate in scored[:4]:
        entry = lexicon.lookup(mate)
        if entry is None:
            continue
        groups = [g for g in HOMOPHONE_TIPS if term in g and mate in g]
        group = sorted(groups, key=len, reverse=True)[0] if groups else None
        note = HOMOPHONE_TIPS[group] if group else f"{term} 与 {mate} 读音完全相同，注意拼写和词义不同。"
        out.append(
            {
                "term": mate,
                "ipa": lexicon.display_ipa(entry),
                "meaning_zh": _short_meaning(lexicon.concise_meaning(entry.translation, max_len=60), 28),
                "level": lexicon.level_of(entry),
                "note": note,
            }
        )
    return out


def _near_sounds(term: str, lexicon: Lexicon, exclude: set[str]) -> list[dict]:
    """Words whose pronunciation differs from `term` by exactly one phoneme."""
    _ensure_index()
    if not _CMU_CACHE:
        return []
    all_phones = _ensure_all_phones()
    curated_map: dict[str, list[str]] = defaultdict(list)
    for group in _NEAR_SOUND_TIPS:
        names = sorted(group)
        if len(names) == 2:
            curated_map[names[0]].append(names[1])
            curated_map[names[1]].append(names[0])
    curated_terms = set(curated_map.get(term, []))
    found: set[str] = set()
    for mate in curated_terms:
        if mate != term and mate not in exclude:
            found.add(mate)
    for pron in _CMU_CACHE.get(term) or []:
        base = tuple(re.sub(r"\d$", "", ph) for ph in pron)
        cands: set[tuple[str, ...]] = set()
        for i in range(len(base)):
            cands.add(base[:i] + base[i + 1 :])
        for i in range(len(base) + 1):
            for ph in all_phones:
                cands.add(base[:i] + (ph,) + base[i:])
        for i in range(len(base)):
            for ph in all_phones:
                if ph != base[i]:
                    cands.add(base[:i] + (ph,) + base[i + 1 :])
        for cand in cands:
            for mate in _PHONE_INDEX.get(cand, ()):
                if mate == term or mate in exclude or mate in found:
                    continue
                if not re.fullmatch(r"[a-z]+", mate):
                    continue
                if _variant_key(mate) == _variant_key(term):
                    continue
                if _derived_pair(mate, term) or _derived_pair(term, mate):
                    continue
                if mate in _BLOCKLIST:
                    continue
                if len(term) <= 3 or len(base) <= 3:
                    if len(cand) != len(base) or cand == base:
                        continue
                    diffs = [j for j in range(len(base)) if base[j] != cand[j]]
                    if len(diffs) != 1 or not ({base[diffs[0]], cand[diffs[0]]} <= _VOWELS):
                        continue
                else:
                    if len(cand) == len(base):
                        diffs = [j for j in range(len(base)) if base[j] != cand[j]]
                        if len(diffs) != 1:
                            continue
                        x, y = base[diffs[0]], cand[diffs[0]]
                        if not ((x in _VOWELS and y in _VOWELS) or frozenset((x, y)) in _CONSONANT_PAIRS):
                            continue
                    elif len(base) < 5 or len(cand) < 4:
                        continue
                entry, lemma = _lexicon_entry(mate, lexicon)
                if entry is None or _is_proper_entry(entry):
                    continue
                tags = " ".join(entry.tags or [])
                if not _prominence(mate, tags) and len(mate) <= 3:
                    continue
                found.add(mate)
    def _is_inflection(mate: str, other: str) -> bool:
        return mate != other and mate.startswith(other) and mate[len(other):] in {"s", "es", "ed", "d", "ing", "er", "est"}
    others = set(exclude) | found
    found = {m for m in found if not any(_is_inflection(m, o) for o in others if o != m)}
    ranks = _freq_ranks()
    scored: list[tuple[int, int, int, str]] = []
    for mate in found:
        entry, _lemma = _lexicon_entry(mate, lexicon)
        tags = " ".join(entry.tags or []) if entry is not None else ""
        cur = 0 if mate in curated_terms else 1
        rank = ranks.get(mate, 99999)
        scored.append((cur, rank, len(mate), mate))
    scored.sort()
    out: list[dict] = []
    for _cur, _rank, _len, mate in scored[:4]:
        entry, lemma = _lexicon_entry(mate, lexicon)
        tip = _NEAR_SOUND_TIPS.get(frozenset((term, mate)))
        if not tip:
            tip = f"读音相近（只差一个音），注意区分 {term} 与 {mate} 的发音和词义。"
        ipa_hint = ""
        if entry is not None and lemma and _CMU_CACHE:
            prons = _CMU_CACHE.get(mate)
            if prons:
                ipa_hint = _arpa_ipa(prons[0])
        out.append(
            _make_item(mate, lexicon, kind="near", note=tip, common=False, entry=entry, lemma=lemma, ipa_hint=ipa_hint)
        )
    return out


def _sounds(term: str, lexicon: Lexicon) -> list[dict]:
    exact = _exact_homophones(term, lexicon)
    exact_terms = {x["term"] for x in exact}
    near = _near_sounds(term, lexicon, exact_terms)
    target_prom = _prominence(term, _tags_for(term, lexicon))
    result: list[dict] = []
    for kind, rows in (("exact", exact), ("near", near)):
        for row in rows:
            mate = row["term"]
            prom = _prominence(mate, _tags_for(mate, lexicon))
            row["kind"] = kind
            row["common"] = bool(target_prom > 0 and prom > target_prom * 1.02)
            result.append(row)
    exact_rows = [r for r in result if r["kind"] == "exact"][:4]
    near_rows = [r for r in result if r["kind"] == "near"][:4]
    return (exact_rows + near_rows)[:5]


def _form_index() -> dict[str, list[tuple[str, str]]]:
    global _FORM_INDEX
    if _FORM_INDEX is not None:
        return _FORM_INDEX
    index: dict[str, list[tuple[str, str]]] = defaultdict(list)
    conn = _index_sqlite()
    if conn is not None:
        try:
            rows = conn.execute("SELECT word, tag, translation FROM entries").fetchall()
        except sqlite3.Error:
            rows = []
        finally:
            conn.close()
        for word, tag, translation in rows:
            w = (word or "").lower()
            tr = translation or ""
            if not tr or len(w) < 4 or not w.isalpha() or not w.isascii():
                continue
            if _PROPER_RE.search(tr):
                continue
            index[w[0]].append((w, " ".join((tag or "").split())))
    _FORM_INDEX = dict(index)
    return _FORM_INDEX


def _edit_distance(a: str, b: str, limit: int) -> int:
    """Damerau-Levenshtein distance with early exit once it exceeds `limit`."""
    la, lb = len(a), len(b)
    if abs(la - lb) > limit:
        return limit + 1
    prev2: list[int] | None = None
    prev = list(range(lb + 1))
    for i in range(1, la + 1):
        cur = [i] + [0] * lb
        row_min = i
        for j in range(1, lb + 1):
            cost = 0 if a[i - 1] == b[j - 1] else 1
            val = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + cost)
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                val = min(val, prev2[j - 2] + cost)  # type: ignore[index]
            cur[j] = val
            if val < row_min:
                row_min = val
        if row_min > limit:
            return limit + 1
        prev2, prev = prev, cur
    return prev[lb]


def _similar_forms(term: str, lexicon: Lexicon, sound_terms: set[str]) -> list[dict]:
    if len(term) < 4 or not term.isalpha():
        return []
    index = _form_index()
    maxd = 1 if len(term) <= 5 else 2 if len(term) <= 7 else 3
    threshold = 0.72 if len(term) <= 7 else 0.68
    target_key = _variant_key(term)
    target_prom = _prominence(term, _tags_for(term, lexicon))
    candidates: list[tuple[float, float, int, int, str, str]] = []
    for mate, tags in index.get(term[0], ()):
        if mate == term or mate in sound_terms or mate in _BLOCKLIST:
            continue
        diff = len(mate) - len(term)
        if abs(diff) > maxd:
            continue
        if _variant_key(mate) == target_key:
            continue
        if _derived_pair(mate, term) or _derived_pair(term, mate):
            continue
        dist = _edit_distance(term, mate, maxd)
        if dist < 1 or dist > maxd:
            continue
        score = 1 - dist / max(len(term), len(mate))
        if score < threshold:
            continue
        common_prefix = 0
        for x, y in zip(term, mate):
            if x == y:
                common_prefix += 1
            else:
                break
        if common_prefix < 2 and not (dist == 1 and abs(diff) <= 1):
            continue
        candidates.append((_prominence(mate, tags), score, -abs(diff), dist, mate, tags))
    candidates.sort(key=lambda x: (-x[0], -x[1], -x[2], x[3], x[4]))
    out: list[dict] = []
    for prom, score, _ad, dist, mate, _tags in candidates[:4]:
        entry = lexicon.lookup(mate)
        if entry is None or not entry.translation or _is_proper_entry(entry):
            continue
        tip = _FORM_TIPS.get(frozenset((term, mate)))
        if not tip:
            tip = f"拼写相近（差 {dist} 个字母），注意区分 {term} 与 {mate} 的拼写和词义。"
        item = _make_item(mate, lexicon, kind="near_form", note=tip, common=False, entry=entry)
        item["distance"] = dist
        item["similarity"] = round(score, 2)
        item["common"] = bool(target_prom > 0 and prom > target_prom * 1.02)
        out.append(item)
    return out


def _heteronyms(term: str) -> list[dict]:
    curated = HOMOGRAPH_NOTES.get(term)
    if curated:
        return [
            {
                "term": term,
                "ipa": [v["ipa"] for v in curated["variants"]],
                "variants": curated["variants"],
                "tip": curated["tip"],
                "source": "curated",
            }
        ]
    _ensure_index()
    if not _CMU_CACHE:
        return []
    prons = _CMU_CACHE.get(term) or []
    # Automatic detection only for stress-shift pairs (noun vs verb), e.g. present / record / object.
    by_stressless: dict[tuple[str, ...], list[tuple[str, ...]]] = {}
    for pron in prons:
        base = tuple(re.sub(r"\d$", "", ph) for ph in pron)
        by_stressless.setdefault(base, []).append(pron)
    distinct = []
    for base, variants in by_stressless.items():
        uniq = []
        for v in variants:
            if v not in uniq:
                uniq.append(v)
        if len(uniq) > 1:
            distinct.append((base, uniq))
    if not distinct:
        return []
    _base, variants = distinct[0]
    chosen = variants[:2]
    ipas = [_arpa_ipa(v) for v in chosen]
    return [
        {
            "term": term,
            "ipa": ipas,
            "variants": [{"ipa": ipa, "pos": "", "meaning_zh": "", "example": ""} for ipa in ipas],
            "tip": "同一个拼写有两种重音位置，通常对应不同词性：名词 / 形容词重音多在前，动词重音多在后；具体词义见下方“一词多义”。",
            "source": "cmudict",
        }
    ]


_CACHE_VERSION = 1
_DB_WRITE_LOCK = threading.Lock()


def _db_read(term_key: str) -> dict | None:
    """Read a persisted confusables payload; never let cache problems break a request."""
    try:
        from app.db import get_session_factory
        from app.models import ConfusableCache

        db = get_session_factory()()
        try:
            row = db.get(ConfusableCache, term_key)
            if row is not None and int(row.version or 0) == _CACHE_VERSION:
                return dict(row.payload or {})
            return None
        finally:
            db.close()
    except Exception:
        return None


def _db_write(term_key: str, data: dict) -> None:
    """Persist a computed payload so cold starts / restarts reuse it (best effort, never raises)."""
    try:
        from app.db import get_session_factory
        from app.models import ConfusableCache

        with _DB_WRITE_LOCK:
            db = get_session_factory()()
            try:
                row = db.get(ConfusableCache, term_key)
                if row is None:
                    db.add(ConfusableCache(term_key=term_key, version=_CACHE_VERSION, payload=data))
                else:
                    row.version = _CACHE_VERSION
                    row.payload = data
                db.commit()
            except Exception:
                db.rollback()
            finally:
                db.close()
    except Exception:
        return


@lru_cache(maxsize=4096)
def _build(term_key: str) -> dict:
    term = term_key.strip().lower()
    if not term or " " in term:
        return {}
    # L1 (memory LRU) is handled by lru_cache itself; this is the L2 SQLite cache lookup.
    cached = _db_read(term_key)
    if cached is not None:
        return cached
    lexicon = get_lexicon()
    sounds = _sounds(term, lexicon)
    forms = _similar_forms(term, lexicon, {x["term"] for x in sounds})
    heteronyms = _heteronyms(term)
    senses = _senses_for(term, limit=4) if len(term) >= 3 else []
    # Same-spelling multiple meanings are only interesting when there are 2+ distinct POS/senses.
    if len(senses) < 2 and not heteronyms:
        senses = []
    result: dict = {}
    if sounds:
        result["sounds"] = sounds
    if forms:
        result["forms"] = forms
    if heteronyms:
        result["heteronyms"] = heteronyms
    if senses:
        result["senses"] = senses
    _db_write(term_key, result)
    return result


def for_word(term: str | None, item_type: str = "word") -> dict | None:
    """Return 近似音 / 近似形 / 一词多音 / 一词多义 notes for a vocabulary card, or None."""
    if item_type == "phrase":
        return None
    key = (term or "").strip().lower().replace("’", "'")
    if not key or not key.replace("-", "").replace("'", "").isalpha():
        return None
    data = _build(key)
    return data or None


def ipa_for(term: str | None) -> str | None:
    """Pronunciation IPA from CMUdict for any word (also inflected forms), or None."""
    if not term:
        return None
    _ensure_index()
    key = term.strip().lower().replace("’", "'")
    prons = (_CMU_CACHE or {}).get(key)
    if not prons:
        return None
    return _arpa_ipa(prons[0])


def ipa_for_text(text: str | None) -> str | None:
    """IPA for a word or a short phrase (joins each word's CMU pronunciation), or None."""
    if not text:
        return None
    _ensure_index()
    raw = str(text).strip().lower().replace("’", "'")
    tokens = re.findall(r"[a-z]+(?:'[a-z]+)*", raw)
    if not tokens:
        return None
    parts: list[str] = []
    for tok in tokens:
        prons = (_CMU_CACHE or {}).get(tok)
        if not prons:
            return None
        parts.append(_arpa_ipa(prons[0]).strip("/"))
    return "/" + " ".join(parts) + "/"


def clear_cache() -> None:
    _build.cache_clear()
