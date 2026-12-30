"""ffmpeg helpers: probe, transcode, thumbnails and sentence-level clip slicing."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

# 逐句切片的边界策略：字幕/ASR 时间戳常有偏移，前后各扩展一点并允许相邻切片重叠，
# 保证句首/句尾语音不被截断；再用静音检测把边界吸附到靠近字幕边界的静音处，少带前后空白/伴奏。
CLIP_PAD_BEFORE_MS = 350
CLIP_PAD_AFTER_MS = 450
SILENCE_NOISE_DB = -32
SILENCE_MIN_DURATION_S = 0.10


def ffmpeg_available() -> bool:
    return bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))


def _run(cmd: list[str], timeout: int = 600) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)


def probe_media(path: str | Path) -> dict:
    path = Path(path)
    info = {"duration_ms": 0, "width": 0, "height": 0, "has_audio": False, "has_video": False,
            "video_codec": "", "audio_codec": "", "container": ""}
    ffprobe = shutil.which("ffprobe")
    if not ffprobe or not path.exists():
        return info
    try:
        proc = _run(
            [ffprobe, "-v", "error", "-show_entries",
             "format=duration,format_name:stream=codec_type,codec_name,width,height",
             "-of", "json", str(path)],
            timeout=30,
        )
        data = json.loads(proc.stdout or "{}")
        fmt = data.get("format", {})
        try:
            info["duration_ms"] = int(float(fmt.get("duration", 0) or 0) * 1000)
        except (TypeError, ValueError):
            info["duration_ms"] = 0
        info["container"] = fmt.get("format_name", "")
        for stream in data.get("streams", []):
            if stream.get("codec_type") == "video" and not info["has_video"]:
                info["has_video"] = True
                info["width"] = int(stream.get("width") or 0)
                info["height"] = int(stream.get("height") or 0)
                info["video_codec"] = stream.get("codec_name", "")
            elif stream.get("codec_type") == "audio" and not info["has_audio"]:
                info["has_audio"] = True
                info["audio_codec"] = stream.get("codec_name", "")
    except Exception:
        return info
    return info


def make_thumbnail(video_path: str | Path, dest: str | Path, at_ms: int | None = None) -> bool:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return False
    video_path, dest = Path(video_path), Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    info = probe_media(video_path)
    seek_ms = at_ms if at_ms is not None else min(max(1200, info["duration_ms"] * 0.12), max(0, info["duration_ms"] - 500))
    seek_ms = max(0, min(seek_ms, max(0, info["duration_ms"] - 200)))
    cmd = [
        ffmpeg, "-y", "-loglevel", "error", "-ss", f"{seek_ms / 1000:.3f}", "-i", str(video_path),
        "-frames:v", "1", "-vf", "scale=960:-2", "-q:v", "3", str(dest),
    ]
    try:
        proc = _run(cmd, timeout=40)
        return proc.returncode == 0 and dest.exists() and dest.stat().st_size > 1000
    except Exception:
        return False


def normalize_to_mp4(src: str | Path, dest: str | Path, max_height: int = 720) -> dict:
    """Transcode/remux uploaded media into a browser-friendly H.264/AAC MP4."""
    src, dest = Path(src), Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg = shutil.which("ffmpeg")
    info = probe_media(src)
    if not ffmpeg:
        if src.suffix.lower() == ".mp4":
            shutil.copyfile(src, dest)
            return probe_media(dest)
        raise RuntimeError("服务器未安装 ffmpeg，无法处理该视频格式。")
    # Browser-friendly MP4 with H.264/AAC and faststart is copied directly when already compliant.
    if (
        src.suffix.lower() == ".mp4"
        and info["video_codec"] == "h264"
        and (not info["has_audio"] or info["audio_codec"] in {"aac", "mp3"})
        and 0 < info["height"] <= max_height
    ):
        shutil.copyfile(src, dest)
        return probe_media(dest)
    info_out = probe_media(src)
    height = info_out["height"] or max_height
    vf = []
    if height > max_height:
        vf.append(f"scale=-2:{max_height}")
    cmd = [ffmpeg, "-y", "-loglevel", "error", "-i", str(src), "-map", "0:v:0"]
    if info_out["has_audio"]:
        cmd += ["-map", "0:a:0?"]
    if vf:
        cmd += ["-vf", ",".join(vf)]
    cmd += [
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "25", "-pix_fmt", "yuv420p",
        "-movflags", "+faststart",
    ]
    if info_out["has_audio"]:
        cmd += ["-c:a", "aac", "-b:a", "128k", "-ac", "2"]
    cmd += [str(dest)]
    try:
        proc = _run(cmd, timeout=1800)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("视频转码超时，请尝试更短的视频。") from exc
    if proc.returncode != 0 or not dest.exists() or dest.stat().st_size < 1000:
        message = (proc.stderr or "").strip().splitlines()[-1:] or ["转码失败"]
        raise RuntimeError(f"视频转码失败：{message[0][:160]}")
    return probe_media(dest)


def cut_excerpt(src: str | Path, dest: str | Path, start_ms: int, end_ms: int, max_height: int = 720) -> dict:
    src, dest = Path(src), Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("ffmpeg is required to cut excerpts")
    duration_s = max(0.5, (end_ms - start_ms) / 1000)
    cmd = [
        ffmpeg, "-y", "-loglevel", "error", "-ss", f"{start_ms / 1000:.3f}", "-t", f"{duration_s:.3f}",
        "-i", str(src), "-vf", f"scale=-2:{max_height}",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "25", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "128k", "-ac", "2", "-movflags", "+faststart", str(dest),
    ]
    proc = _run(cmd, timeout=600)
    if proc.returncode != 0 or not dest.exists():
        raise RuntimeError(f"剪辑节选失败：{(proc.stderr or '')[-200:]}")
    return probe_media(dest)


def make_clip_audio(clip_mp4: str | Path, dest_m4a: str | Path) -> bool:
    """Extract the audio track of a sentence clip into a tiny faststart .m4a (stream copy, no re-encode).

    The audio-only twin is what the web / mini-program players load for sentence-by-sentence
    listening: ~20-60 KB instead of 150-600 KB, so playback starts much sooner on slow links.
    """
    clip_mp4, dest_m4a = Path(clip_mp4), Path(dest_m4a)
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return False
    dest_m4a.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        ffmpeg, "-y", "-loglevel", "error", "-i", str(clip_mp4), "-vn",
        "-c:a", "copy", "-movflags", "+faststart", str(dest_m4a),
    ]
    try:
        proc = _run(cmd, timeout=60)
        if proc.returncode == 0 and dest_m4a.exists() and dest_m4a.stat().st_size > 300:
            return True
    except Exception:
        pass
    try:
        if dest_m4a.exists():
            dest_m4a.unlink()
    except OSError:
        pass
    return False


_SILENCE_START_RE = re.compile(r"silence_start:\s*([0-9.]+)")
_SILENCE_END_RE = re.compile(r"silence_end:\s*([0-9.]+)")


def detect_silences(
    video_path: str | Path,
    *,
    noise_db: float = SILENCE_NOISE_DB,
    min_duration: float = SILENCE_MIN_DURATION_S,
) -> list[tuple[int, int]]:
    """Detect silence ranges once per video; returns [(start_ms, end_ms), ...]."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return []
    cmd = [
        ffmpeg, "-hide_banner", "-nostats", "-i", str(video_path), "-vn",
        "-af", f"silencedetect=noise={noise_db}dB:d={min_duration}", "-f", "null", "-",
    ]
    try:
        proc = _run(cmd, timeout=1800)
    except Exception:
        return []
    silences: list[tuple[int, int]] = []
    start: int | None = None
    for line in (proc.stderr or "").splitlines():
        m = _SILENCE_START_RE.search(line)
        if m:
            start = int(float(m.group(1)) * 1000)
            continue
        m = _SILENCE_END_RE.search(line)
        if m and start is not None:
            end = int(float(m.group(1)) * 1000)
            if end > start:
                silences.append((start, end))
            start = None
    if start is not None:
        silences.append((start, start + 1))
    return silences


def snap_sentence_bounds(
    start_ms: int,
    end_ms: int,
    duration_ms: int,
    silences: list[tuple[int, int]],
    pad_before_ms: int = CLIP_PAD_BEFORE_MS,
    pad_after_ms: int = CLIP_PAD_AFTER_MS,
) -> tuple[int, int]:
    """Expand around the subtitle window (allowing overlap), then tighten to nearby silence.

    Only expands outward relative to ``[start_ms, end_ms]``: a silence spanning the subtitle
    boundary never shrinks the clip, so speech is never truncated.
    """
    win_start = max(0, int(start_ms) - pad_before_ms)
    win_end = min(duration_ms, int(end_ms) + pad_after_ms) if duration_ms else int(end_ms) + pad_after_ms
    if win_end <= win_start:
        win_end = win_start + 600
    start, end = win_start, win_end
    for s, e in silences:
        if e <= start_ms and e > start:
            start = e
        if s >= end_ms and s < end:
            end = s
    if end <= start:
        end = min(duration_ms, start + 600) if duration_ms else start + 600
    return start, end


def cut_audio_slice(video_path: str | Path, dest_m4a: str | Path, start_ms: int, end_ms: int) -> bool:
    """Cut a precise audio-only .m4a directly from the source video (no video encode)."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return False
    dest_m4a = Path(dest_m4a)
    dest_m4a.parent.mkdir(parents=True, exist_ok=True)
    duration_s = max(0.3, (end_ms - start_ms) / 1000)
    cmd = [
        ffmpeg, "-y", "-loglevel", "error", "-ss", f"{start_ms / 1000:.3f}", "-t", f"{duration_s:.3f}",
        "-i", str(video_path), "-vn", "-c:a", "aac", "-b:a", "96k", "-ac", "2",
        "-movflags", "+faststart", str(dest_m4a),
    ]
    try:
        proc = _run(cmd, timeout=180)
        return proc.returncode == 0 and dest_m4a.exists() and dest_m4a.stat().st_size > 300
    except Exception:  # pragma: no cover - environment dependent
        return False


def slice_sentences(
    video_path: str | Path,
    out_dir: str | Path,
    rel_prefix: str,
    sentences: list[dict],
    *,
    max_height: int = 480,
    workers: int = 4,
    pad_before_ms: int = CLIP_PAD_BEFORE_MS,
    pad_after_ms: int = CLIP_PAD_AFTER_MS,
    silences: list[tuple[int, int]] | None = None,
) -> dict[int, str | None]:
    """Cut one small MP4 and one audio-only M4A per sentence. Returns {idx: relative path under media or None}.

    `sentences` items need idx, start_ms, end_ms. Neighbouring clips may overlap so that
    sentence audio is never cut short; silence detection trims excess leading/trailing padding.
    """
    video_path, out_dir = Path(video_path), Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    audio_dir = out_dir.parent / f"{out_dir.name}_audio"
    audio_dir.mkdir(parents=True, exist_ok=True)
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("服务器未安装 ffmpeg，无法生成逐句切片。")
    info = probe_media(video_path)
    duration_ms = info["duration_ms"]
    if silences is None:
        silences = detect_silences(video_path)

    def cut(sent: dict) -> tuple[int, str | None, str]:
        idx = int(sent["idx"])
        start, end = snap_sentence_bounds(
            int(sent["start_ms"]), int(sent["end_ms"]), duration_ms, silences,
            pad_before_ms=pad_before_ms, pad_after_ms=pad_after_ms,
        )
        clip_duration = (end - start) / 1000
        dest = out_dir / f"s{idx + 1:03d}.mp4"
        cmd = [
            ffmpeg, "-y", "-loglevel", "error", "-ss", f"{start / 1000:.3f}", "-t", f"{clip_duration:.3f}",
            "-i", str(video_path), "-vf", f"scale=-2:{max_height}",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "27", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "96k", "-ac", "2", "-movflags", "+faststart", str(dest),
        ]
        try:
            proc = _run(cmd, timeout=180)
            if proc.returncode == 0 and dest.exists() and dest.stat().st_size > 500:
                # Cut the audio-only twin directly from the source so its bounds match the MP4 exactly.
                cut_audio_slice(video_path, audio_dir / f"s{idx + 1:03d}.m4a", start, end)
                return idx, f"{rel_prefix.rstrip('/')}/s{idx + 1:03d}.mp4", ""
            return idx, None, (proc.stderr or "ffmpeg failed")[-200:]
        except Exception as exc:  # pragma: no cover - environment dependent
            return idx, None, str(exc)

    results: dict[int, str | None] = {int(s["idx"]): None for s in sentences}
    errors: list[str] = []
    with ThreadPoolExecutor(max_workers=max(1, min(workers, len(sentences) or 1))) as pool:
        futures = [pool.submit(cut, s) for s in sentences]
        for fut in as_completed(futures):
            idx, rel, err = fut.result()
            results[idx] = rel
            if err:
                errors.append(err)
    if sentences and not any(results.values()):
        raise RuntimeError(f"逐句切片失败：{errors[:1]}")
    return results


def extract_wav(src: str | Path, dest: str | Path, *, max_seconds: int = 1800) -> bool:
    """Extract mono 16 kHz PCM WAV audio for speech recognition."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return False
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    info = probe_media(src)
    if not info["has_audio"] and not info["has_video"]:
        return False
    cmd = [
        ffmpeg, "-y", "-loglevel", "error", "-i", str(src), "-vn", "-ac", "1", "-ar", "16000",
        "-t", str(max_seconds), "-c:a", "pcm_s16le", str(dest),
    ]
    try:
        proc = _run(cmd, timeout=300)
        return proc.returncode == 0 and dest.exists() and dest.stat().st_size > 100
    except Exception:
        return False


def audio_duration_ms(path: str | Path) -> int:
    return int(probe_media(path).get("duration_ms") or 0)
