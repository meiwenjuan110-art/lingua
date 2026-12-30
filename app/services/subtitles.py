"""Subtitle parsing (SRT / WebVTT), bilingual detection and sentence reconstruction."""
from __future__ import annotations

import html
import re
from bisect import bisect_left
from dataclasses import dataclass

CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")
TAG_RE = re.compile(r"<[^>]+>")
ASS_TAG_RE = re.compile(r"\{\\[^}]+\}")
TIME_RE = re.compile(
    r"(?:(\d{1,2}):)?(\d{1,2}):(\d{2})[.,](\d{1,3})\s*-->\s*(?:(\d{1,2}):)?(\d{1,2}):(\d{2})[.,](\d{1,3})"
)
NON_SPEECH_RE = re.compile(
    r"[\(\（\[\【]\s*(?:laughter|laughs|laughing|applause|music|cheering|cheers|audience|inaudible|"
    r"笑|laughs|掌聲|掌声|笑聲|笑声|音樂|音乐|歡呼|欢呼)[^)）\]\】]*[\)\）\]\】]",
    re.IGNORECASE,
)
EN_SPEAKER_RE = re.compile(r"^([A-Z][A-Za-z.'\-]*(?:\s+[A-Z][A-Za-z.'\-]*){0,3})\s*:\s+(?=\S)")
ZH_SPEAKER_RE = re.compile(r"^([\u4e00-\u9fff·]{2,10})[：:]\s*(?=\S)")
SENTENCE_END_RE = re.compile(r"[.!?。！？][\"'”’)\]]*$")


@dataclass
class Cue:
    start_ms: int
    end_ms: int
    text: str
    zh_text: str = ""


def decode_subtitle(data: bytes) -> str:
    if data.startswith(b"\xff\xfe") or data.startswith(b"\xfe\xff"):
        try:
            return data.decode("utf-16").replace("\r\n", "\n").replace("\r", "\n")
        except UnicodeDecodeError:
            pass
    for enc in ("utf-8-sig", "utf-8", "gb18030", "big5", "utf-16"):
        try:
            text = data.decode(enc)
            if enc == "utf-16" and "\x00" in text:
                continue
            return text.replace("\r\n", "\n").replace("\r", "\n")
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace").replace("\r\n", "\n").replace("\r", "\n")


def _parse_time(hours: str | None, minutes: str, seconds: str, millis: str) -> int:
    h = int(hours or 0)
    m = int(minutes)
    s = int(seconds)
    ms = int(millis.ljust(3, "0")[:3]) if len(millis) <= 3 else int(millis[:3])
    return ((h * 60 + m) * 60 + s) * 1000 + ms


def _clean_inline(text: str) -> str:
    text = TAG_RE.sub("", text)
    text = ASS_TAG_RE.sub("", text)
    text = html.unescape(text).replace("\u200b", "").replace("\ufeff", "")
    text = text.replace("\u00a0", " ")
    return re.sub(r"[ \t]+", " ", text).strip()


def _is_cjk_ratio(text: str, threshold: float = 0.25) -> bool:
    cjk = len(CJK_RE.findall(text))
    letters = len(re.findall(r"[A-Za-z]", text))
    total = cjk + letters
    if total == 0:
        return False
    return (cjk / total) >= threshold


def _split_bilingual_lines(lines: list[str]) -> tuple[str, str]:
    """Split a mixed English/Chinese cue into (en, zh)."""
    en_lines: list[str] = []
    zh_lines: list[str] = []
    for line in lines:
        cjk = len(CJK_RE.findall(line))
        latin = len(re.findall(r"[A-Za-z]", line))
        if cjk == 0:
            en_lines.append(line)
        elif latin == 0 or cjk >= latin * 0.25:
            zh_lines.append(line)
        else:
            en_lines.append(line)
    en = " ".join(en_lines).strip()
    zh = "".join(zh_lines).strip()
    return en, zh


def _finalize_cues(raw: list[tuple[int, int, list[str]]]) -> list[Cue]:
    cues: list[Cue] = []
    seen: set[tuple[int, int, str]] = set()
    for start, end, lines in raw:
        if end <= start:
            continue
        cleaned = [_clean_inline(line) for line in lines]
        cleaned = [line for line in cleaned if line]
        if not cleaned:
            continue
        # Rolling captions repeat the previous line; drop consecutive duplicate lines.
        deduped: list[str] = []
        for line in cleaned:
            if not deduped or deduped[-1] != line:
                deduped.append(line)
        has_zh_line = any(CJK_RE.search(line) for line in deduped)
        has_en_line = any(not CJK_RE.search(line) and re.search(r"[A-Za-z]{2,}", line) for line in deduped)
        if has_zh_line and has_en_line:
            en, zh = _split_bilingual_lines(deduped)
            key = (start, end, en + "|" + zh)
            if key in seen:
                continue
            seen.add(key)
            cues.append(Cue(start, end, en, zh))
        else:
            text = " ".join(deduped).strip()
            key = (start, end, text)
            if key in seen:
                continue
            seen.add(key)
            cues.append(Cue(start, end, text))
    # Remove exact duplicate cues that are not adjacent (e.g. zh-tw VTT duplicates) and merge
    # rolling duplicates that repeat the same caption with slightly shifted timestamps.
    unique: list[Cue] = []
    seen_all: set[tuple[int, int, str, str]] = set()
    for cue in sorted(cues, key=lambda c: (c.start_ms, c.end_ms)):
        k = (cue.start_ms, cue.end_ms, cue.text, cue.zh_text)
        if k in seen_all:
            continue
        seen_all.add(k)
        if unique and unique[-1].text == cue.text and unique[-1].zh_text == cue.zh_text:
            gap = cue.start_ms - unique[-1].end_ms
            if -50 <= gap <= 400:
                unique[-1].end_ms = max(unique[-1].end_ms, cue.end_ms)
                continue
        unique.append(cue)
    return unique


def parse_vtt(text: str) -> list[Cue]:
    blocks = re.split(r"\n\s*\n", text.strip())
    raw: list[tuple[int, int, list[str]]] = []
    for block in blocks:
        lines = [line.rstrip() for line in block.split("\n") if line.strip()]
        if not lines:
            continue
        if lines[0].strip().upper().startswith(("WEBVTT", "NOTE", "STYLE", "REGION")):
            if len(lines) == 1:
                continue
            if lines[0].strip().upper().startswith("WEBVTT"):
                lines = lines[1:]
            else:
                continue
        time_idx = next((i for i, line in enumerate(lines) if "-->" in line), None)
        if time_idx is None:
            continue
        match = TIME_RE.search(lines[time_idx])
        if not match:
            continue
        start = _parse_time(match.group(1), match.group(2), match.group(3), match.group(4))
        end = _parse_time(match.group(5), match.group(6), match.group(7), match.group(8))
        body = [
            line for line in lines[time_idx + 1 :]
            if "-->" not in line and not re.fullmatch(r"\d{1,2}(?::\d{2}){1,2}[.,]\d{1,3}", line.strip())
        ]
        if not body:
            continue
        raw.append((start, end, body))
    return _finalize_cues(raw)


def parse_srt(text: str) -> list[Cue]:
    blocks = re.split(r"\n\s*\n", text.strip())
    raw: list[tuple[int, int, list[str]]] = []
    for block in blocks:
        lines = [line.rstrip() for line in block.split("\n") if line.strip()]
        if not lines:
            continue
        time_idx = next((i for i, line in enumerate(lines) if "-->" in line), None)
        if time_idx is None:
            continue
        match = TIME_RE.search(lines[time_idx])
        if not match:
            continue
        start = _parse_time(match.group(1), match.group(2), match.group(3), match.group(4))
        end = _parse_time(match.group(5), match.group(6), match.group(7), match.group(8))
        body = [
            line for line in lines[time_idx + 1 :]
            if "-->" not in line and not re.fullmatch(r"\d{1,2}(?::\d{2}){1,2}[.,]\d{1,3}", line.strip())
        ]
        if not body:
            continue
        raw.append((start, end, body))
    return _finalize_cues(raw)


ASS_TIME_RE = re.compile(r"(\d+):(\d{1,2}):(\d{1,2})(?:[.,](\d{1,3}))?")


def _parse_ass_time(value: str) -> int | None:
    match = ASS_TIME_RE.search((value or "").strip())
    if not match:
        return None
    h, m, s = int(match.group(1)), int(match.group(2)), int(match.group(3))
    frac = match.group(4) or "0"
    ms = int(frac.ljust(3, "0")[:3])
    return ((h * 60 + m) * 60 + s) * 1000 + ms


def _clean_ass_text(text: str) -> str:
    text = re.sub(r"\{[^}]*\}", "", text)
    text = re.sub(r"\\[Nn]", "\n", text)
    text = text.replace("\\h", " ")
    text = html.unescape(text).replace("\u200b", "").replace("\ufeff", "")
    return text.strip()


def parse_ass(text: str) -> list[Cue]:
    """Parse Advanced SubStation Alpha (.ass / .ssa) Dialogue events into cues."""
    raw: list[tuple[int, int, list[str]]] = []
    fields = ["layer", "start", "end", "style", "name", "marginl", "marginr", "marginv", "effect", "text"]
    in_events = False
    for line in text.split("\n"):
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            in_events = stripped.lower() == "[events]"
            continue
        if not in_events:
            continue
        low = stripped.lower()
        if low.startswith("format:"):
            names = [part.strip().lower() for part in stripped.split(":", 1)[1].split(",")]
            if "start" in names and "end" in names and "text" in names:
                fields = names
            continue
        if low.startswith("dialogue:"):
            body = stripped.split(":", 1)[1]
            parts = body.split(",", len(fields) - 1)
            if len(parts) < len(fields):
                continue
            row = dict(zip(fields, parts))
            start = _parse_ass_time(row.get("start", ""))
            end = _parse_ass_time(row.get("end", ""))
            if start is None or end is None or end <= start:
                continue
            cleaned = _clean_ass_text(row.get("text", ""))
            lines = [ln.strip() for ln in cleaned.split("\n") if ln.strip()]
            if lines:
                raw.append((start, end, lines))
    return _finalize_cues(raw)


def parse_subtitle(data: bytes, filename: str = "") -> list[Cue]:
    text = decode_subtitle(data)
    name = filename.lower()
    low = text.lower()
    if name.endswith((".ass", ".ssa")) or ("[events]" in low and "dialogue:" in low):
        cues = parse_ass(text)
        if cues:
            return cues
    if name.endswith(".vtt") or "WEBVTT" in text[:800].upper():
        cues = parse_vtt(text)
    else:
        cues = parse_srt(text)
    return cues


def cues_from_asr(segments: list[dict]) -> list[Cue]:
    return [Cue(int(seg["start_ms"]), int(seg["end_ms"]), str(seg["text"]).strip()) for seg in segments]


def _strip_speaker(text: str, lang: str = "en") -> str:
    if lang == "en":
        m = EN_SPEAKER_RE.match(text)
        if m:
            label = m.group(1)
            # Avoid stripping sentence-style labels such as "The point is: ...".
            if len(label.split()) <= 3 and not label.lower() in {"the", "this", "that", "it"}:
                return text[m.end() :].strip()
    else:
        m = ZH_SPEAKER_RE.match(text)
        if m:
            return text[m.end() :].strip()
    return text.strip()


def _remove_non_speech(text: str) -> str:
    return re.sub(r"\s{2,}", " ", NON_SPEECH_RE.sub(" ", text)).strip(" -–—")


def _split_cue_into_sentences(cue: Cue) -> list[Cue]:
    text = cue.text.strip()
    if not text:
        return []
    parts = re.split(r'(?<=[.!?])["\')\]]*\s+(?=[A-Z"\'\[(])', text)
    parts = [p.strip() for p in parts if p.strip()]
    if len(parts) <= 1:
        return [cue]
    total_chars = sum(len(p) for p in parts)
    duration = max(cue.end_ms - cue.start_ms, 400)
    out: list[Cue] = []
    cursor = cue.start_ms
    for i, part in enumerate(parts):
        share = duration * (len(part) / total_chars)
        end = cue.end_ms if i == len(parts) - 1 else min(cue.end_ms, cursor + max(350, int(share)))
        out.append(Cue(cursor, end, part, cue.zh_text))
        cursor = end
    return out


def _clean_zh_piece(piece: str) -> str:
    return _strip_speaker(_remove_non_speech(piece), "zh")


def clamp_cues(cues: list[Cue], duration_ms: int | None = None, *, min_ms: int = 160) -> list[Cue]:
    """Sort cues, drop those outside the video and clamp timestamps to [0, duration].

    Handles boundary subtitles: cues starting after the video ends, negative timestamps after a
    manual offset shift, or end times beyond the media duration.
    """
    out: list[Cue] = []
    limit = int(duration_ms) if duration_ms and duration_ms > 0 else None
    for cue in sorted(cues or [], key=lambda c: (c.start_ms, c.end_ms)):
        raw_start, raw_end = int(cue.start_ms), int(cue.end_ms)
        if limit is not None and raw_end <= 0:
            continue
        if limit is not None and raw_start >= limit - 60:
            continue
        start = max(0, raw_start)
        end = raw_end
        if limit is not None:
            end = min(end, limit)
        if end <= start:
            end = start + min_ms
            if limit is not None:
                end = min(end, limit)
        if end <= start:
            continue
        out.append(Cue(start, end, cue.text, cue.zh_text))
    return out


def _nearest_gap(sorted_values: list[int], target: float) -> float:
    if not sorted_values:
        return float("inf")
    pos = bisect_left(sorted_values, target)
    best = float("inf")
    if pos < len(sorted_values):
        best = abs(sorted_values[pos] - target)
    if pos > 0:
        best = min(best, abs(sorted_values[pos - 1] - target))
    return best


def estimate_timing_transform(en_cues: list[Cue], zh_cues: list[Cue]) -> tuple[float, int]:
    """Estimate the best affine mapping ``en_time ≈ scale * zh_time + shift_ms``.

    Handles a constant subtitle offset (Chinese track shifted a few seconds earlier / later) as
    well as linear fps drift (e.g. 23.976 vs 25 fps → ~4% stretch). Identity is always a candidate
    and is kept unless another transform clearly matches more cues.
    """
    if not en_cues or not zh_cues:
        return 1.0, 0
    en_sorted = sorted(en_cues, key=lambda c: c.start_ms)
    zh_sorted = sorted(zh_cues, key=lambda c: c.start_ms)
    en_starts = [int(c.start_ms) for c in en_sorted]
    zh_items = zh_sorted

    def sample(items, limit=80):
        if len(items) <= limit:
            return list(items)
        return [items[round(i * (len(items) - 1) / (limit - 1))] for i in range(limit)]

    en_sample = sample(en_starts)
    zh_sample = sample(zh_items)
    zh_starts = [int(c.start_ms) for c in zh_sample]

    candidates: list[tuple[float, float]] = [(1.0, 0.0)]

    # 1) Constant offset: densest cluster of pairwise diffs (en_start - zh_start).
    diffs: list[int] = []
    for zs in zh_starts:
        for es in en_sample:
            d = es - zs
            if -20000 <= d <= 20000:
                diffs.append(d)
    if diffs:
        bin_ms = 100
        buckets: dict[int, list[int]] = {}
        for d in diffs:
            buckets.setdefault(d // bin_ms, []).append(d)
        best_bin, best_count = None, 0
        for b in buckets:
            cnt = len(buckets.get(b, [])) + len(buckets.get(b - 1, [])) + len(buckets.get(b + 1, []))
            if cnt > best_count:
                best_bin, best_count = b, cnt
        if best_bin is not None:
            center = (best_bin + 0.5) * bin_ms
            cluster = sorted(d for d in diffs if abs(d - center) <= 450)
            if cluster:
                candidates.append((1.0, float(cluster[len(cluster) // 2])))

    # 2) Linear fit from relative-order anchors (works when both tracks cover the same span).
    n, m = len(en_sorted), len(zh_items)
    if n >= 2 and m >= 2:
        k = min(60, m)
        pts: list[tuple[float, float]] = []
        for i in range(k):
            j = round(i * (m - 1) / max(1, k - 1))
            e_idx = round(i * (n - 1) / max(1, k - 1))
            pts.append((float(zh_items[j].start_ms), float(en_sorted[e_idx].start_ms)))
        mean_x = sum(p[0] for p in pts) / len(pts)
        mean_y = sum(p[1] for p in pts) / len(pts)
        denom = sum((p[0] - mean_x) ** 2 for p in pts)
        if denom > 1e-6:
            a = sum((p[0] - mean_x) * (p[1] - mean_y) for p in pts) / denom
            a = max(0.80, min(1.25, a))
            b = mean_y - a * mean_x
            residuals = sorted(p[1] - (a * p[0] + b) for p in pts)
            b += residuals[len(residuals) // 2]
            candidates.append((a, b))

    # 3) Endpoint scale (first / last cue anchored).
    if n >= 2 and m >= 2:
        span_z = zh_items[-1].start_ms - zh_items[0].start_ms
        span_e = en_sorted[-1].start_ms - en_sorted[0].start_ms
        if span_z > 0 and span_e > 0:
            a = max(0.80, min(1.25, span_e / span_z))
            b = en_sorted[0].start_ms - a * zh_items[0].start_ms
            candidates.append((a, b))

    def score(cand: tuple[float, float]) -> tuple[int, float]:
        a, b = cand
        inliers = 0
        err = 0.0
        for zs in zh_starts:
            gap = _nearest_gap(en_starts, a * zs + b)
            if gap <= 650:
                inliers += 1
                err += gap
        return inliers, -err

    identity_score = score((1.0, 0.0))
    best = (1.0, 0.0)
    best_score = identity_score
    for cand in candidates[1:]:
        sc = score(cand)
        if sc > best_score:
            best = cand
            best_score = sc
    if best != (1.0, 0.0):
        min_gain = max(2, int(0.08 * len(zh_starts)))
        if best_score[0] < identity_score[0] + min_gain and identity_score[0] >= max(2, len(zh_starts) // 4):
            best = (1.0, 0.0)
    a, b = best
    if abs(a - 1.0) < 0.004:
        a = 1.0
    if abs(b) < 40:
        b = 0.0
    return float(a), int(round(b))


def estimate_time_shift(sentences: list[dict], zh_cues: list[Cue]) -> int:
    """Estimate constant timing offset between English sentence starts and Chinese cue starts."""
    if not sentences or not zh_cues:
        return 0
    starts = sorted(int(s["start_ms"]) for s in sentences)
    zh_starts = [int(c.start_ms) for c in zh_cues]
    if len(starts) > 120:
        starts = [starts[round(i * (len(starts) - 1) / 119)] for i in range(120)]
    if len(zh_starts) > 120:
        zh_starts = [zh_starts[round(i * (len(zh_starts) - 1) / 119)] for i in range(120)]
    diffs: list[int] = []
    for zs in zh_starts:
        for es in starts:
            d = es - zs
            if -15000 <= d <= 15000:
                diffs.append(d)
    if not diffs:
        return 0
    buckets: dict[int, int] = {}
    for d in diffs:
        b = d // 100
        buckets[b] = buckets.get(b, 0) + 1
    best_bin = max(buckets, key=lambda b: buckets.get(b, 0) + buckets.get(b - 1, 0) + buckets.get(b + 1, 0))
    center = (best_bin + 0.5) * 100
    cluster = sorted(d for d in diffs if abs(d - center) <= 1200)
    if not cluster:
        return 0
    return int(cluster[len(cluster) // 2])


def align_chinese_all(sentences: list[dict], zh_cues: list[Cue]) -> None:
    """Assign each Chinese cue to the best matching English sentence (monotonic, duplicate-free).

    Chinese fan-sub timings are often shifted or compressed relative to English cues, so we first
    estimate a global shift, then assign every cue to at most one sentence by overlap + midpoint.
    """
    if not sentences or not zh_cues:
        return
    shift = estimate_time_shift(sentences, zh_cues)
    buckets: dict[int, list[tuple[int, str]]] = {i: [] for i in range(len(sentences))}
    bounds = [(int(s["start_ms"]), int(s["end_ms"])) for s in sentences]

    for cue in zh_cues:
        text = _clean_zh_piece(cue.text)
        if not text:
            continue
        cs, ce = cue.start_ms + shift, cue.end_ms + shift
        dur = max(1, ce - cs)
        mid = (cs + ce) / 2
        best_idx = None
        best_score = 0.0
        for i, (s, e) in enumerate(bounds):
            w_start, w_end = s - 120, e + 180
            overlap = max(0, min(w_end, ce) - max(w_start, cs))
            ratio = overlap / dur
            inside_mid = w_start <= mid <= w_end
            if ratio >= 0.5 or inside_mid:
                score = ratio + (0.35 if inside_mid else 0.0)
                if score > best_score:
                    best_score = score
                    best_idx = i
        if best_idx is None:
            # Fallback: assign to the sentence whose start is closest if within a tolerant window.
            nearest = min(range(len(bounds)), key=lambda i: abs(bounds[i][0] - cs))
            if abs(bounds[nearest][0] - cs) <= 900:
                best_idx = nearest
        if best_idx is not None:
            buckets[best_idx].append((cs, text))

    for i, items in buckets.items():
        items.sort(key=lambda item: item[0])
        merged: list[str] = []
        seen: set[str] = set()
        for _, piece in items:
            norm = re.sub(r"\s+", "", piece)
            if not norm or norm in seen:
                continue
            if merged and norm in re.sub(r"\s+", "", merged[-1]):
                continue
            seen.add(norm)
            merged.append(piece)
        sentences[i]["text_zh"] = "".join(merged).strip() or sentences[i].get("text_zh")


def align_chinese(start_ms: int, end_ms: int, zh_cues: list[Cue], pad_ms: int = 180) -> str:
    """Convenience helper for single-interval alignment."""
    probe = [{"idx": 0, "start_ms": start_ms, "end_ms": end_ms, "text_zh": None}]
    align_chinese_all(probe, zh_cues)
    return probe[0].get("text_zh") or ""


def align_cue_zh(en_cues: list[Cue], zh_cues: list[Cue], gap_cost: float = 1100.0) -> list[Cue]:
    """Monotonically align English subtitle cues with Chinese cues via dynamic programming.

    Attaches the best matching Chinese cue text to each English cue so that sentence merging can
    simply join inline translations. Timing offsets (e.g. TED zh-CN captions shifted ~0.6 s earlier)
    and different cue splits are handled globally instead of per-sentence boundary heuristics.
    """
    en_list = [Cue(c.start_ms, c.end_ms, c.text, c.zh_text) for c in en_cues if (c.text or "").strip()]
    zh_raw = [Cue(c.start_ms, c.end_ms, (c.text or c.zh_text or "").strip()) for c in zh_cues]
    zh_list = [c for c in zh_raw if c.text]
    if not en_list:
        return []
    if not zh_list:
        return en_list
    n, m = len(en_list), len(zh_list)
    # Cap pathological sizes to avoid slow alignment on huge inputs; fall back to proportional index mapping.
    if n * m > 4_500_000:
        aligned: list[Cue] = []
        for i, c in enumerate(en_list):
            j = min(m - 1, int(i * m / max(1, n)))
            aligned.append(Cue(c.start_ms, c.end_ms, c.text, zh_list[j].text))
        return aligned

    INF = float("inf")
    dp = [[0.0] * (m + 1) for _ in range(n + 1)]
    back = [[0] * (m + 1) for _ in range(n + 1)]  # 1 diag, 2 up (skip en), 3 left (skip zh)
    for i in range(1, n + 1):
        dp[i][0] = i * gap_cost
        back[i][0] = 2
    for j in range(1, m + 1):
        dp[0][j] = j * gap_cost
        back[0][j] = 3
    for i in range(1, n + 1):
        e = en_list[i - 1]
        emid = (e.start_ms + e.end_ms) / 2
        row = dp[i]
        prev_row = dp[i - 1]
        for j in range(1, m + 1):
            z = zh_list[j - 1]
            zmid = (z.start_ms + z.end_ms) / 2
            # Compare starts, ends and midpoints; clipped so wildly different cues never beat gaps.
            mc = min(abs(e.start_ms - z.start_ms), abs(e.end_ms - z.end_ms), abs(emid - zmid), 2500.0)
            diag = prev_row[j - 1] + mc
            up = prev_row[j] + gap_cost
            left = row[j - 1] + gap_cost
            if diag <= up and diag <= left:
                row[j] = diag
                back[i][j] = 1
            elif up <= left:
                row[j] = up
                back[i][j] = 2
            else:
                row[j] = left
                back[i][j] = 3
    mapping: dict[int, str] = {}
    i, j = n, m
    while i > 0 and j > 0:
        b = back[i][j]
        if b == 1:
            mapping[i - 1] = zh_list[j - 1].text
            i -= 1
            j -= 1
        elif b == 2:
            i -= 1
        else:
            j -= 1
    out: list[Cue] = []
    for idx, c in enumerate(en_list):
        out.append(Cue(c.start_ms, c.end_ms, c.text, c.zh_text or mapping.get(idx, "")))
    return out


def _dedupe_en_text(text: str) -> str:
    """Remove immediately repeated clauses caused by rolling/duplicated VTT captions."""
    parts = text.split(", ")
    out: list[str] = []
    for part in parts:
        norm = re.sub(r"^(?:and|but|so)\s+", "", part.strip().lower())
        if out:
            prev_norm = re.sub(r"^(?:and|but|so)\s+", "", out[-1].strip().lower())
            if norm and norm == prev_norm:
                continue
        out.append(part)
    return ", ".join(out)


def _dedupe_zh_text(zh: str) -> str:
    """Clean mid-sentence speaker labels and duplicated clauses/halves from repeated captions."""
    zh = re.sub(r"([。！？!?；;])\s*[\u4e00-\u9fff·]{2,7}[：:]\s*", r"\1", zh)
    zh = re.sub(r"\s+", " ", zh).strip()
    parts = re.split(r"(，)", zh)
    clauses: list[str] = []
    out_parts: list[str] = []
    for token in parts:
        if token == "，":
            out_parts.append(token)
            continue
        norm = re.sub(r"\s+", "", token).strip("，。 ")
        if clauses and norm and norm == clauses[-1]:
            # Remove the duplicated clause but keep the comma that followed it.
            if out_parts and out_parts[-1] == "，":
                out_parts.pop()
            continue
        clauses.append(norm)
        out_parts.append(token)
    zh = "".join(out_parts)
    zh = re.sub(r"，\s*，", "，", zh).strip()
    compact = re.sub(r"[\s，。；：！？、,.!?;:]", "", zh)
    if len(compact) >= 12 and len(compact) % 2 == 0:
        half = compact[: len(compact) // 2]
        if half == compact[len(compact) // 2 :]:
            # Keep the first half in its original punctuated form.
            total = len(compact) // 2
            seen = 0
            cut = len(zh)
            for i, ch in enumerate(zh):
                if ch not in " \t，。；：！？、,.!?;:":
                    seen += 1
                if seen >= total:
                    cut = i + 1
                    while cut < len(zh) and zh[cut] in "。！？!?":
                        cut += 1
                    break
            return zh[:cut].strip()
    return zh


def reconstruct_sentences(
    cues: list[Cue],
    cues_zh: list[Cue] | None = None,
    *,
    max_ms: int = 14000,
    max_chars: int = 260,
    gap_ms: int = 1500,
    strip_speakers: bool = True,
    stats: dict | None = None,
) -> list[dict]:
    """Merge subtitle cues into sentence-sized units for listening practice.

    Handles English-only cues (with optional separate Chinese cue list) and single-file
    bilingual cues where each cue already carries zh_text. Separate Chinese tracks are aligned
    with an estimated affine timing transform (constant offset + fps drift) before monotonic DP.
    """
    sync_stats: dict = {"en_cues": len(cues or []), "zh_cues": len(cues_zh or [])}
    inline_ratio = (
        sum(1 for c in cues if (c.zh_text or "").strip()) / max(1, len(cues))
    )
    if cues_zh and inline_ratio < 0.5:
        # Separate English/Chinese files: align cues first so translation stays ordered correctly.
        zh_clean = []
        for c in cues_zh:
            t = _strip_speaker(_remove_non_speech(c.text or c.zh_text or ""), "zh")
            if t:
                zh_clean.append(Cue(c.start_ms, c.end_ms, t))
        scale, shift = estimate_timing_transform(cues, zh_clean)
        sync_stats["zh_scale"] = round(scale, 4)
        sync_stats["zh_shift_ms"] = int(shift)
        if zh_clean and (abs(scale - 1.0) > 1e-4 or shift != 0):
            shifted: list[Cue] = []
            for c in zh_clean:
                s2 = max(0, int(round(c.start_ms * scale + shift)))
                e2 = max(s2 + 80, int(round(c.end_ms * scale + shift)))
                shifted.append(Cue(s2, e2, c.text))
            zh_clean = shifted
        cues = align_cue_zh(cues, zh_clean)
        cues_zh = None

    en_segments: list[Cue] = []
    mixed_bilingual: list[bool] = []
    for cue in cues:
        text = _remove_non_speech(cue.text)
        if strip_speakers:
            text = _strip_speaker(text, "en")
        if not text or not re.search(r"[A-Za-z]", text):
            continue
        zh_text = cue.zh_text or ""
        sub_cues = _split_cue_into_sentences(Cue(cue.start_ms, cue.end_ms, text, zh_text))
        for sc in sub_cues:
            en_segments.append(sc)
            mixed_bilingual.append(bool(sc.zh_text))

    if not en_segments:
        return []

    using_inline_zh = sum(mixed_bilingual) >= max(1, int(len(en_segments) * 0.5))
    zh_source_cues: list[Cue] = []
    if cues_zh:
        for c in cues_zh:
            t = _remove_non_speech(c.text or c.zh_text or "")
            t = _strip_speaker(t, "zh")
            if t:
                zh_source_cues.append(Cue(c.start_ms, c.end_ms, t))
    elif using_inline_zh:
        zh_source_cues = [Cue(c.start_ms, c.end_ms, c.zh_text) for c in en_segments if c.zh_text]

    sentences: list[dict] = []
    buf: list[Cue] = []

    def flush() -> None:
        nonlocal buf
        if not buf:
            return
        text = re.sub(r"\s+", " ", " ".join(c.text for c in buf)).strip()
        text = _dedupe_en_text(text)
        start = buf[0].start_ms
        end = max(buf[-1].end_ms, start + 300)
        if not text:
            buf = []
            return
        # Skip rolling-caption duplicates that survived cue parsing.
        if sentences and re.sub(r"\W+", "", text.lower()) == re.sub(r"\W+", "", sentences[-1]["text_en"].lower()):
            if start - sentences[-1]["end_ms"] <= 700:
                sentences[-1]["end_ms"] = max(sentences[-1]["end_ms"], int(end))
                buf = []
                return
        if using_inline_zh:
            inline_parts: list[str] = []
            for c in buf:
                if c.zh_text:
                    inline_parts.append(_strip_speaker(_remove_non_speech(c.zh_text), "zh"))
            zh = "".join(p for p in inline_parts if p).strip()
            zh = _dedupe_zh_text(zh)
        else:
            zh = ""
        sentences.append(
            {
                "idx": len(sentences),
                "start_ms": int(start),
                "end_ms": int(end),
                "text_en": text,
                "text_zh": zh or None,
            }
        )
        buf = []

    for i, seg in enumerate(en_segments):
        if buf:
            gap = seg.start_ms - buf[-1].end_ms
            projected_duration = seg.end_ms - buf[0].start_ms
            projected_chars = sum(len(c.text) for c in buf) + 1 + len(seg.text)
            if gap > gap_ms or projected_duration > max_ms or projected_chars > max_chars:
                flush()
        buf.append(seg)
        joined = " ".join(c.text for c in buf)
        if SENTENCE_END_RE.search(joined) and SENTENCE_END_RE.search(seg.text):
            flush()
    flush()
    if not using_inline_zh and zh_source_cues:
        align_chinese_all(sentences, zh_source_cues)
    sync_stats["sentences"] = len(sentences)
    sync_stats["zh_matched_sentences"] = sum(1 for s in sentences if s.get("text_zh"))
    if stats is not None:
        stats.clear()
        stats.update(sync_stats)
    return sentences


def format_timestamp(ms: int) -> str:
    total_seconds = max(0, int(ms // 1000))
    m, s = divmod(total_seconds, 60)
    h, m = divmod(m, 60)
    return f"{h:02d}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def format_timestamp_ms(ms: int) -> str:
    ms = max(0, int(ms))
    h, rem = divmod(ms, 3600000)
    m, rem = divmod(rem, 60000)
    s, milli = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d}.{milli:03d}"
