"""Prepare voiceover audio: tighten pauses, speed to a target length, and align words/tokens.

    python bounce/tools/vo_prep.py <clip_dir> <script.txt> [target_seconds=89] [max_pause=0.22]

Reads <clip_dir>/audio/vo_raw.(mp3|wav) (and optional audio/vo_raw_marks.json from edge-tts).
Writes <clip_dir>/audio/vo.wav (48 kHz mono) and
<clip_dir>/timings.json = {"words": [...], "times": [[start, end], ...], "duration": ..., "lang": "zh"|"en"}.

Chinese mode (auto-detected):
  - Tokenizes script with bounce/core/zh_text.py (jieba + punctuation attachment)
  - Softly caps atempo to [0.85, 1.22] to avoid distorting Chinese tones
  - Aligns via 3-tier fallback:
      1. edge-tts WordBoundary marks remapped through silence cuts & tempo
      2. edge-tts SentenceBoundary marks remapped through silence cuts & tempo
      3. Energy-based speech interval detection (VAD) + Chinese character weights
"""
import json
import os
import subprocess
import sys
import wave

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
BOUNCE = os.path.dirname(HERE)
ROOT = os.path.dirname(BOUNCE)
sys.path.insert(0, os.path.join(ROOT, "audio_tools"))
sys.path.insert(0, os.path.join(BOUNCE, "core"))
import zh_text  # noqa: E402

SR = 24000


def _narrate():
    import narrate as N  # noqa: PLC0415
    return N


def remap_time(t, cuts, speed=1.0):
    """Map an original raw timestamp through removed silence spans [(c0, c1), ...] and atempo speed."""
    off = 0.0
    val = float(t)
    for c0, c1 in cuts:
        if val >= c1:
            off += c1 - c0
        elif val > c0:
            val = c0
            break
    return max(0.0, (val - off) / max(1e-6, float(speed)))


def tidy_with_cuts(a, sr, max_pause=0.22):
    """Trim leading/trailing silence and shorten inner pauses, returning (audio, cuts_in_seconds).

    `cuts` lists (start_s, end_s) spans removed relative to the *original* input array `a`.
    """
    if len(a) == 0:
        return a, []
    N = _narrate()
    hop = int(sr * 0.01)
    db = N.envelope_db(a, sr)
    loud = db > np.percentile(db, 95) - 38
    idx = np.nonzero(loud)[0]
    if len(idx) == 0:
        return a, []

    lead_samp = max(0, idx[0] * hop - int(0.01 * sr))
    tail_samp = min(len(a), (idx[-1] + 1) * hop + int(0.03 * sr))
    cuts = []
    if lead_samp > 0:
        cuts.append((0.0, lead_samp / sr))

    trimmed = a[lead_samp:tail_samp]
    db_t = N.envelope_db(trimmed, sr)
    quiet = np.append(db_t < np.percentile(db_t, 95) - 38, False)
    parts, pos, s0, fade = [], 0, None, int(sr * 0.004)
    lead_s = lead_samp / sr
    for i, v in enumerate(quiet):
        if v and s0 is None:
            s0 = i
        if not v and s0 is not None:
            qs, qe = s0 * hop, i * hop
            s0 = None
            if (qe - qs) / sr > max_pause + 0.03:
                keep = int(max_pause * sr / 2)
                c0 = qs + keep
                c1 = qe - keep
                if c1 > c0:
                    seg = trimmed[pos:c0].copy()
                    if len(seg) > fade:
                        seg[-fade:] *= np.linspace(1, 0, fade)
                    parts.append(seg)
                    cuts.append((lead_s + c0 / sr, lead_s + c1 / sr))
                    pos = c1
    parts.append(trimmed[pos:].copy())
    if tail_samp < len(a):
        cuts.append((tail_samp / sr, len(a) / sr))
    return np.concatenate(parts), cuts


def detect_speech_intervals(a, sr, min_len=0.08, merge_gap=0.14):
    """Simple RMS-envelope VAD returning [(start_s, end_s), ...] speech regions."""
    if len(a) == 0:
        return []
    N = _narrate()
    hop = int(sr * 0.01)
    db = N.envelope_db(a, sr)
    loud = np.append(db > np.percentile(db, 95) - 34, False)
    intervals = []
    s0 = None
    for i, v in enumerate(loud):
        if v and s0 is None:
            s0 = i
        elif not v and s0 is not None:
            intervals.append([s0 * 0.01, i * 0.01])
            s0 = None
    merged = []
    for s, e in intervals:
        if merged and s - merged[-1][1] < merge_gap:
            merged[-1][1] = e
        else:
            merged.append([s, e])
    return [(s, e) for s, e in merged if e - s >= min_len]


def _remap_marks(marks, cuts, speed):
    out = []
    for m in (marks or []):
        if len(m) < 3:
            continue
        s = remap_time(m[0], cuts, speed)
        e = remap_time(m[1], cuts, speed)
        if e < s:
            e = s + 0.02
        out.append([round(s, 4), round(e, 4), m[2]])
    return out


def align_chinese_from_marks(script_text, marks, duration, cuts=(), speed=1.0, speech_intervals=None):
    """Tokenize Chinese script and align to duration using edge-tts marks remapped by (cuts, speed).

    Returns:
        (tokens, times, method_name)
    """
    toks = zh_text.tokenize(script_text)
    word_marks = _remap_marks((marks or {}).get("word_marks"), cuts, speed)
    sent_marks = _remap_marks((marks or {}).get("sentence_marks"), cuts, speed)

    method = "char_weight"
    if word_marks:
        res = zh_text._align_from_marks(toks, word_marks, duration)
        if res is not None:
            return toks, res, "edge_word_boundary"
    if sent_marks:
        res = zh_text._align_from_marks(toks, sent_marks, duration)
        if res is not None:
            return toks, res, "edge_sentence_boundary"
    if speech_intervals:
        method = "vad_char_weight"
    times = zh_text.align_tokens_with_marks(toks, duration, speech_intervals=speech_intervals)
    return toks, times, method


def _read_wav_via_ffmpeg(path, sr, tmp_path):
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", path, "-ar", str(sr), "-ac", "1", tmp_path], check=True)
    with wave.open(tmp_path) as f:
        return np.frombuffer(f.readframes(f.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0


def _write_wav(path, a, sr):
    with wave.open(path, "w") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((np.clip(a, -1, 1) * 32767).astype(np.int16).tobytes())


def main():
    clip, script = sys.argv[1], sys.argv[2]
    target = float(sys.argv[3]) if len(sys.argv) > 3 else 89.0
    maxp = float(sys.argv[4]) if len(sys.argv) > 4 else 0.22
    audio_dir = os.path.join(clip, "audio")
    raw = [os.path.join(audio_dir, f) for f in os.listdir(audio_dir) if f.startswith("vo_raw.")][0]
    tmp_wav = os.path.join(audio_dir, "_tmp.wav")

    with open(script, encoding="utf-8") as f:
        script_text = f.read().strip()
    is_zh = zh_text.has_cjk(script_text)

    a_raw = _read_wav_via_ffmpeg(raw, SR, tmp_wav)
    raw_dur = len(a_raw) / SR
    a_tidy, cuts = tidy_with_cuts(a_raw, SR, maxp)
    d0 = len(a_tidy) / SR

    if is_zh:
        speed = min(1.22, max(0.85, d0 / max(1.0, target))) if d0 > target * 1.02 else 1.0
    else:
        speed = min(1.25, max(1.0, d0 / max(1.0, target)))

    tight = os.path.join(audio_dir, "_tight.wav")
    _write_wav(tight, a_tidy, SR)
    out48 = os.path.join(audio_dir, "vo.wav")
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-i", tight, "-filter:a", "atempo=%.4f" % speed, "-ar", "48000",
         "-ac", "1", out48],
        check=True,
    )
    a_final = _read_wav_via_ffmpeg(out48, SR, tmp_wav)
    dur = len(a_final) / SR

    for p in (tmp_wav, tight):
        if os.path.exists(p):
            try:
                os.remove(p)
            except OSError:
                pass

    if is_zh:
        marks_path = os.path.join(audio_dir, "vo_raw_marks.json")
        marks = None
        if os.path.exists(marks_path):
            with open(marks_path, encoding="utf-8") as f:
                marks = json.load(f)
        speech_ivs = detect_speech_intervals(a_final, SR)
        toks, T, method = align_chinese_from_marks(
            script_text, marks, dur, cuts=cuts, speed=speed, speech_intervals=speech_ivs
        )
        with open(os.path.join(clip, "timings.json"), "w", encoding="utf-8") as f:
            json.dump(
                {"words": toks, "times": [[round(s, 3), round(e, 3)] for s, e in T], "duration": round(dur, 3), "lang": "zh"},
                f,
                ensure_ascii=False,
                indent=2,
            )
        print(
            "raw %.1fs  tidy %.1fs  speed %.3f  final %.1fs  tokens %d  lang=zh  method=%s"
            % (raw_dur, d0, speed, dur, len(toks), method)
        )
    else:
        toks = script_text.split()
        N = _narrate()
        align = N.aligner()
        raw_t = align(a_final, toks)
        T = N.fill(raw_t, toks, dur)
        with open(os.path.join(clip, "timings.json"), "w", encoding="utf-8") as f:
            json.dump(
                {"words": toks, "times": [[round(s, 3), round(e, 3)] for s, e in T], "duration": round(dur, 3), "lang": "en"},
                f,
                ensure_ascii=False,
                indent=0,
            )
        miss = sum(1 for x in raw_t if x is None)
        print(
            "raw %.1fs  tidy %.1fs  speed %.3f  final %.1fs  words %d  unaligned %d"
            % (raw_dur, d0, speed, dur, len(toks), miss)
        )


if __name__ == "__main__":
    main()
