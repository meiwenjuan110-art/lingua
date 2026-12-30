from __future__ import annotations

import re

WORD_RE = re.compile(r"[A-Za-z]+(?:['’\-][A-Za-z]+)*")
CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]")

STOPWORDS: set[str] = {
    "a", "about", "above", "after", "again", "against", "all", "also", "am", "an", "and", "any", "are",
    "aren't", "as", "at", "be", "because", "been", "before", "being", "below", "between", "both", "but",
    "by", "can", "can't", "cannot", "could", "couldn't", "did", "didn't", "do", "does", "doesn't",
    "doing", "don't", "down", "during", "each", "few", "for", "from", "further", "get", "gets", "getting",
    "got", "had", "hadn't", "has", "hasn't", "have", "haven't", "having", "he", "he'd", "he'll", "he's",
    "her", "here", "here's", "hers", "herself", "him", "himself", "his", "how", "how's", "i", "i'd",
    "i'll", "i'm", "i've", "if", "in", "into", "is", "isn't", "it", "it's", "its", "itself", "just",
    "let's", "me", "might", "more", "most", "mustn't", "my", "myself", "no", "nor", "not", "now", "of",
    "off", "on", "once", "only", "or", "other", "ought", "our", "ours", "ourselves", "out", "over", "own",
    "same", "shan't", "she", "she'd", "she'll", "she's", "should", "shouldn't", "so", "some", "such",
    "than", "that", "that's", "the", "their", "theirs", "them", "themselves", "then", "there", "there's",
    "these", "they", "they'd", "they'll", "they're", "they've", "this", "those", "through", "to", "too",
    "under", "until", "up", "very", "was", "wasn't", "we", "we'd", "we'll", "we're", "we've", "were",
    "weren't", "what", "what's", "when", "when's", "where", "where's", "which", "while", "who", "who's",
    "whom", "why", "why's", "will", "with", "won't", "would", "wouldn't", "you", "you'd", "you'll",
    "you're", "you've", "your", "yours", "yourself", "yourselves",
    # high-frequency conversational fillers that rarely make useful vocabulary cards
    "okay", "ok", "yeah", "yes", "well", "really", "actually", "maybe", "perhaps", "quite", "rather",
    "thing", "things", "people", "person", "time", "times", "way", "ways", "lot", "lots", "kind", "sort",
    "like", "know", "think", "want", "need", "make", "makes", "making", "made", "go", "goes", "going",
    "went", "gone", "come", "comes", "coming", "came", "say", "says", "saying", "said", "tell", "tells",
    "told", "see", "sees", "seeing", "saw", "seen", "look", "looks", "looking", "take", "takes", "taking",
    "took", "taken", "give", "gives", "giving", "gave", "given", "one", "two", "three", "first", "second",
    "new", "good", "big", "small", "long", "little", "right", "different", "important", "sure",
    "many", "much", "every", "another", "even", "still", "back", "around", "though", "although", "us",
    "let", "put", "use", "used", "using", "able", "something", "anything", "everything", "nothing",
    "someone", "anyone", "everyone", "somebody", "anybody", "everybody", "today", "day", "days",
    "world", "year", "years", "part", "point", "mean", "means", "meaning", "call", "called", "calls",
    "try", "trying", "tried", "keep", "keeps", "keeping", "kept", "become", "becomes", "becoming",
    "became", "begin", "begins", "beginning", "began", "seem", "seems", "help", "helps", "helping",
    "talk", "talks", "talking", "talked", "work", "works", "working", "worked", "ask", "asks", "asked",
    "feel", "feels", "feeling", "felt", "find", "finds", "finding", "found", "may", "might", "must",
    "shall", "us", "im", "id", "ill", "ive", "dont", "doesnt", "didnt", "isnt", "arent", "wasnt",
    "werent", "wont", "cant", "couldnt", "shouldnt", "wouldnt", "thats", "theres", "whats", "lets",
}

CONTRACTIONS = {
    "it's": "it", "that's": "that", "there's": "there", "what's": "what", "who's": "who", "he's": "he",
    "she's": "she", "let's": "let", "i'm": "i", "i've": "i", "i'll": "i", "i'd": "i", "you're": "you",
    "you've": "you", "you'll": "you", "you'd": "you", "we're": "we", "we've": "we", "we'll": "we",
    "we'd": "we", "they're": "they", "they've": "they", "they'll": "they", "they'd": "they",
    "don't": "do", "doesn't": "does", "didn't": "did", "can't": "can", "cannot": "can", "couldn't": "could",
    "won't": "will", "wouldn't": "would", "shouldn't": "should", "isn't": "is", "aren't": "are",
    "wasn't": "was", "weren't": "were", "haven't": "have", "hasn't": "has", "hadn't": "had",
    "mustn't": "must", "ain't": "be", "gonna": "going", "wanna": "want", "gotta": "got",
}

IRREGULAR_LEMMAS = {
    "am": "be", "is": "be", "are": "be", "was": "be", "were": "be", "been": "be", "being": "be",
    "children": "child", "people": "person", "men": "man", "women": "woman", "feet": "foot",
    "teeth": "tooth", "mice": "mouse", "geese": "goose", "lives": "life", "wives": "wife",
    "knives": "knife", "leaves": "leaf", "halves": "half", "shelves": "shelf", "wolves": "wolf",
    "analyses": "analysis", "theses": "thesis", "hypotheses": "hypothesis", "crises": "crisis",
    "phenomena": "phenomenon", "criteria": "criterion", "data": "data", "media": "medium",
    "went": "go", "gone": "go", "did": "do", "done": "do", "had": "have", "said": "say",
    "made": "make", "took": "take", "taken": "take", "came": "come", "saw": "see", "seen": "see",
    "knew": "know", "known": "know", "thought": "think", "told": "tell", "gave": "give", "given": "give",
    "found": "find", "felt": "feel", "left": "leave", "kept": "keep", "held": "hold", "brought": "bring",
    "bought": "buy", "caught": "catch", "taught": "teach", "fought": "fight", "sought": "seek",
    "built": "build", "sent": "send", "spent": "spend", "lent": "lend", "meant": "mean", "met": "meet",
    "paid": "pay", "laid": "lay", "led": "lead", "fed": "feed", "read": "read", "heard": "hear",
    "understood": "understand", "stood": "stand", "took": "take", "shook": "shake", "spoke": "speak",
    "spoken": "speak", "broke": "break", "broken": "break", "chose": "choose", "chosen": "choose",
    "drove": "drive", "driven": "drive", "wrote": "write", "written": "write", "rose": "rise",
    "risen": "rise", "grew": "grow", "grown": "grow", "drew": "draw", "drawn": "draw", "flew": "fly",
    "flown": "fly", "blew": "blow", "blown": "blow", "threw": "throw", "thrown": "throw", "wore": "wear",
    "worn": "wear", "tore": "tear", "torn": "tear", "bore": "bear", "borne": "bear", "beat": "beat",
    "beaten": "beat", "began": "begin", "begun": "begin", "drank": "drink", "drunk": "drink",
    "sang": "sing", "sung": "sing", "swam": "swim", "swum": "swim", "ran": "run", "ate": "eat",
    "eaten": "eat", "fell": "fall", "fallen": "fall", "forgot": "forget", "forgotten": "forget",
    "hid": "hide", "hidden": "hide", "rode": "ride", "ridden": "ride", "rang": "ring", "rung": "ring",
    "sank": "sink", "sunk": "sink", "slept": "sleep", "sat": "sit", "won": "win", "lost": "lose",
    "better": "good", "best": "good", "worse": "bad", "worst": "bad", "further": "far", "farther": "far",
    "furthest": "far", "farthest": "far", "less": "little", "least": "little", "more": "much", "most": "much",
    "lying": "lie", "dying": "die", "tying": "tie", "making": "make", "taking": "take", "giving": "give",
    "coming": "come", "having": "have", "writing": "write", "using": "use", "losing": "lose",
    "arguing": "argue", "changing": "change", "choosing": "choose", "creating": "create",
}


def normalize_token(token: str) -> str:
    token = token.lower().replace("’", "'").replace("‐", "-").replace("–", "-")
    if token.endswith("'s"):
        token = token[:-2]
    if token in CONTRACTIONS:
        return CONTRACTIONS[token]
    token = token.replace("'", "")
    return token


def tokenize_words(text: str) -> list[str]:
    """Lowercased word tokens (contractions and possessives normalized)."""
    tokens: list[str] = []
    for match in WORD_RE.finditer(text or ""):
        raw = match.group(0)
        # Skip hyphenated compounds as single tokens only if they look like a word; split otherwise.
        for part in re.split(r"[-–—]", raw) if "-" in raw or "–" in raw or "—" in raw else [raw]:
            if not part:
                continue
            norm = normalize_token(part)
            if norm.isalpha() and len(norm) >= 1:
                tokens.append(norm)
    return tokens


def raw_tokens(text: str) -> list[str]:
    """Original-cased word tokens, useful for proper-noun detection."""
    return [m.group(0).replace("’", "'") for m in WORD_RE.finditer(text or "")]


def is_stopword(token: str) -> bool:
    return token in STOPWORDS


def contains_cjk(text: str) -> bool:
    return bool(CJK_RE.search(text or ""))


def english_ratio(text: str) -> float:
    cjk = len(CJK_RE.findall(text or ""))
    words = len(re.findall(r"[A-Za-z]+", text or ""))
    return words / max(1, words + cjk * 1.5)


# High-frequency words that make poor vocabulary cards for CET-4/6 learners (already known).
BASIC_VOCAB_WORDS = {
    "enough", "moment", "money", "week", "weeks", "side", "start", "started", "break", "full", "real",
    "five", "twice", "never", "since", "whereas", "level", "create", "created", "cause", "causes",
    "human", "humans", "question", "questions", "research", "language", "languages", "study", "student",
    "students", "learn", "learned", "listen", "listening", "idea", "ideas", "help", "helped", "know",
    "knows", "knew", "people", "thing", "things", "time", "times", "world", "year", "years", "day", "days",
    "work", "worked", "part", "point", "mean", "means", "call", "called", "try", "keep", "become", "begin",
    "seem", "talk", "asked", "feel", "felt", "find", "found", "give", "gave", "take", "took", "make", "made",
    "come", "came", "look", "want", "need", "used", "using", "good", "bad", "big", "small", "new", "old",
    "long", "short", "high", "low", "right", "wrong", "true", "false", "sure", "able", "many", "much",
    "more", "most", "less", "least", "first", "second", "third", "next", "last", "same", "other", "another",
    "each", "every", "both", "few", "some", "any", "all", "one", "two", "three", "four", "six", "seven",
    "eight", "nine", "ten", "hundred", "thousand", "million", "billion", "say", "said", "tell", "told",
    "think", "thought", "see", "saw", "seen", "get", "got", "go", "went", "gone", "do", "did", "done",
    "have", "had", "has", "will", "would", "can", "could", "should", "may", "might", "must", "shall",
    "very", "really", "quite", "just", "even", "still", "also", "too", "then", "now", "here", "there",
    "when", "where", "why", "how", "what", "which", "who", "whom", "whose", "that", "this", "these",
    "those", "he", "she", "it", "they", "we", "you", "i", "me", "him", "her", "them", "us", "my", "your",
    "his", "its", "our", "their", "myself", "yourself", "himself", "herself", "itself", "ourselves",
    "themselves", "yes", "no", "not", "okay", "well", "yeah", "oh", "ah", "um", "uh", "hello", "thank",
    "thanks", "please", "sorry", "sure", "ok", "lot", "lots", "kind", "sort", "bit", "little", "large",
    "great", "nice", "fine", "hard", "easy", "free", "open", "close", "near", "far", "away", "back",
    "down", "over", "under", "again", "around", "about", "after", "before", "between", "through", "into",
    "onto", "upon", "off", "out", "up", "in", "on", "at", "by", "for", "with", "from", "to", "of", "as",
    "soon", "truly", "somehow", "unfortunately", "afterward", "afterwards", "however", "therefore", "thus",
    "hence", "moreover", "furthermore", "nevertheless", "otherwise", "instead", "besides", "meanwhile",
    "anyway", "anyhow", "nowadays", "move", "moves", "moved", "moving", "sound", "sounds", "mouth", "hate",
    "writing", "writer", "number", "numbers", "success", "advice", "eye", "eyes", "ear", "ears", "speak",
    "speaks", "speaking", "spoke", "spoken", "color", "colours", "colors", "morning", "evening", "today",
    "tonight", "tomorrow", "yesterday", "weekend", "month", "months", "family", "friend", "friends", "home",
    "house", "school", "city", "country", "place", "case", "fact", "hand", "head", "face", "room", "door",
    "water", "food", "book", "books", "word", "words", "name", "mind", "life", "live", "lives", "living",
    "help", "helps", "helping", "talk", "talks", "talking", "ask", "asks", "asking", "answer", "answers",
    "start", "starts", "begin", "begins", "stop", "stops", "continue", "keep", "keeps", "let", "lets",
}

