"""Make the narration for a video: <clip>/audio/vo_raw.(mp3|wav), from the clip's script.txt.

    python audio_tools/make_voice.py <clip_dir>                 use the voice picked in settings.json
    python audio_tools/make_voice.py <clip_dir> --provider edge --voice zh-CN-XiaoxiaoNeural --speed 1.1 --volume +5%
    python audio_tools/make_voice.py --list [provider]          show some voices you can pick

Three ways to make the voice (pick one in settings.json -> "voice" -> "provider"):

    edge        FREE. Microsoft's online voices (no account, no key). Needs internet.     (default)
                Saves word/sentence boundary marks to audio/vo_raw_marks.json for exact Chinese caption alignment.
    kokoro      FREE. Runs on your own computer, works offline. Downloads ~340 MB the first time. (English-focused)
    elevenlabs  The best voices. Needs an ElevenLabs key in keys.env (free plan: about 10 minutes a month).

If the picked one fails, the free ones are tried next, so you always get a voice.
"""
import argparse
import asyncio
import inspect
import json
import os
import sys
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import settings  # noqa: E402

DEFAULT_VOICE = {
    "edge": "zh-CN-YunxiNeural",
    "kokoro": "am_puck",
    "elevenlabs": "TX3LPaxmHKxFdv7VOQHJ",
}
SOME_VOICES = {
    "edge": [
        "zh-CN-YunxiNeural (云希 - 活泼叙事男声，默认)",
        "zh-CN-XiaoxiaoNeural (晓晓 - 自然亲切女声)",
        "zh-CN-YunyangNeural (云扬 - 沉稳解说男声)",
        "zh-CN-YunjianNeural (云健 - 热血解说男声)",
        "zh-CN-XiaoyiNeural (晓伊 - 温柔故事女声)",
        "zh-CN-YunxiaNeural (云夏 - 少年男声)",
        "zh-CN-liaoning-XiaobeiNeural (晓北 - 东北特色女声)",
        "en-US-AndrewNeural (English young man)",
        "en-US-AvaNeural (English young woman)",
        "...all of them: python -m edge_tts --list-voices",
    ],
    "kokoro": [
        "am_puck (young man, default)", "am_michael (man)", "am_adam (deep man)", "am_echo (man)",
        "af_heart (woman)", "af_bella (woman)", "af_nicole (soft woman)", "bm_george (British man)",
    ],
    "elevenlabs": [
        "TX3LPaxmHKxFdv7VOQHJ (Liam, default)", "pNInz6obpgDQGcFmaJgB (Adam)",
        "ErXwobaYiN019PkySvjV (Antoni)", "...or paste any voice id from elevenlabs.io/app/voice-library",
    ],
}
KOKORO_DIR = os.path.join(os.path.expanduser("~"), ".cache", "kokoro")
KOKORO_FILES = {
    "kokoro-v1.0.onnx": "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/kokoro-v1.0.onnx",
    "voices-v1.0.bin": "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/voices-v1.0.bin",
}


def _format_rate(speed):
    if isinstance(speed, str):
        s = speed.strip()
        if s.endswith("%"):
            return s if s.startswith(("+", "-")) else "+" + s
        try:
            speed = float(s)
        except ValueError:
            return "+0%"
    return "%+d%%" % round((float(speed) - 1.0) * 100)


def _format_volume(volume):
    if volume is None or volume == "":
        return "+0%"
    if isinstance(volume, str):
        v = volume.strip()
        if not v:
            return "+0%"
        if v.endswith("%"):
            return v if v.startswith(("+", "-")) else "+" + v
        try:
            volume = float(v)
        except ValueError:
            return "+0%"
    return "%+d%%" % round((float(volume) - 1.0) * 100)


async def _edge_stream_save(text, voice, rate, volume, audio_path):
    import edge_tts

    kwargs = {"rate": rate, "volume": volume}
    try:
        sig = inspect.signature(edge_tts.Communicate.__init__)
        if "boundary" in sig.parameters:
            kwargs["boundary"] = "WordBoundary"
    except (TypeError, ValueError):
        pass

    comm = edge_tts.Communicate(text, voice, **kwargs)
    word_marks = []
    sentence_marks = []
    with open(audio_path, "wb") as f:
        async for chunk in comm.stream():
            ctype = chunk.get("type")
            if ctype == "audio":
                f.write(chunk["data"])
            elif ctype == "WordBoundary":
                offset = float(chunk.get("offset", 0)) / 1e7
                dur = float(chunk.get("duration", 0)) / 1e7
                word_marks.append([round(offset, 4), round(offset + dur, 4), chunk.get("text", "")])
            elif ctype == "SentenceBoundary":
                offset = float(chunk.get("offset", 0)) / 1e7
                dur = float(chunk.get("duration", 0)) / 1e7
                sentence_marks.append([round(offset, 4), round(offset + dur, 4), chunk.get("text", "")])
    return word_marks, sentence_marks


def edge(text, voice, speed, out_dir, volume="+0%"):
    rate = _format_rate(speed)
    vol = _format_volume(volume)
    path = os.path.join(out_dir, "vo_raw.mp3")
    word_marks, sentence_marks = asyncio.run(_edge_stream_save(text, voice, rate, vol, path))
    if not os.path.exists(path) or os.path.getsize(path) < 2000:
        raise RuntimeError("Microsoft edge-tts sent back an empty voice file")

    marks_path = os.path.join(out_dir, "vo_raw_marks.json")
    marks_payload = {
        "voice": voice,
        "rate": rate,
        "volume": vol,
        "word_marks": word_marks,
        "sentence_marks": sentence_marks,
    }
    with open(marks_path, "w", encoding="utf-8") as f:
        json.dump(marks_payload, f, ensure_ascii=False, indent=2)
    return path


def kokoro_ready():
    return all(os.path.exists(os.path.join(KOKORO_DIR, f)) for f in KOKORO_FILES)


def kokoro_download():
    os.makedirs(KOKORO_DIR, exist_ok=True)
    for name, url in KOKORO_FILES.items():
        dst = os.path.join(KOKORO_DIR, name)
        if not os.path.exists(dst):
            print("downloading the free Kokoro voice model (%s, one time only)..." % name)
            urllib.request.urlretrieve(url, dst + ".part")
            os.replace(dst + ".part", dst)


def kokoro(text, voice, speed, out_dir, **_kw):
    import numpy as np
    import soundfile as sf
    from kokoro_onnx import Kokoro
    kokoro_download()
    tts = Kokoro(os.path.join(KOKORO_DIR, "kokoro-v1.0.onnx"), os.path.join(KOKORO_DIR, "voices-v1.0.bin"))
    samples, sr = tts.create(text, voice=voice, speed=float(speed), lang="en-us")
    path = os.path.join(out_dir, "vo_raw.wav")
    sf.write(path, np.asarray(samples, dtype=np.float32), sr)
    return path


def elevenlabs(text, voice, speed, out_dir, **_kw):
    key = settings.key("ELEVENLABS_API_KEY")
    if not key:
        raise RuntimeError("no ELEVENLABS_API_KEY in keys.env")
    req = urllib.request.Request(
        "https://api.elevenlabs.io/v1/text-to-speech/%s" % voice,
        data=json.dumps(dict(text=text, model_id="eleven_multilingual_v2",
                             voice_settings=dict(stability=0.45, similarity_boost=0.8,
                                                 speed=max(0.7, min(1.2, speed))))).encode("utf-8"),
        headers={"xi-api-key": key, "Content-Type": "application/json", "Accept": "audio/mpeg"})
    path = os.path.join(out_dir, "vo_raw.mp3")
    try:
        data = urllib.request.urlopen(req, timeout=300).read()
    except urllib.error.HTTPError as e:
        raise RuntimeError("ElevenLabs said no (HTTP %d): %s" % (e.code, e.read()[:300].decode("utf-8", "replace")))
    with open(path, "wb") as f:
        f.write(data)
    return path


PROVIDERS = dict(edge=edge, kokoro=kokoro, elevenlabs=elevenlabs)


def make(clip, provider=None, voice=None, speed=None, volume=None):
    cfg = settings.load()["voice"]
    provider = provider or cfg.get("provider", "edge")
    speed = float(speed if speed is not None else cfg.get("speed", 1.1))
    volume = volume if volume is not None else cfg.get("volume", "+0%")
    with open(os.path.join(clip, "script.txt"), encoding="utf-8") as f:
        text = f.read().strip()
    out_dir = os.path.join(clip, "audio")
    os.makedirs(out_dir, exist_ok=True)
    for old in ("vo_raw.mp3", "vo_raw.wav", "vo_raw_marks.json"):
        old_path = os.path.join(out_dir, old)
        if os.path.exists(old_path):
            os.remove(old_path)
    order = [provider] + [p for p in ("edge", "kokoro") if p != provider]
    for i, p in enumerate(order):
        v = (voice or cfg.get(p + "_voice")) if i == 0 else cfg.get(p + "_voice")
        v = (v or DEFAULT_VOICE[p]).split(" ")[0]
        try:
            if p == "edge":
                path = PROVIDERS[p](text, v, speed, out_dir, volume=volume)
            else:
                path = PROVIDERS[p](text, v, speed, out_dir)
            print("voice made with %s (%s) -> %s" % (p, v, path))
            return path
        except Exception as e:  # noqa: BLE001  (try the next free one)
            print("the %s voice did not work: %s" % (p, e))
    sys.exit("No voice could be made. Check your internet, or record yourself and save it as "
             + os.path.join(out_dir, "vo_raw.mp3"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("clip", nargs="?")
    ap.add_argument("--provider", choices=list(PROVIDERS))
    ap.add_argument("--voice")
    ap.add_argument("--speed", type=float)
    ap.add_argument("--volume", help="edge-tts volume adjustment, e.g. +0%%, +10%%, -5%%")
    ap.add_argument("--list", nargs="?", const="all")
    a = ap.parse_args()
    if a.list:
        for p, vs in SOME_VOICES.items():
            if a.list in ("all", p):
                print(p + ":")
                for v in vs:
                    print("   " + v)
        return
    if not a.clip:
        ap.error("give the clip folder, e.g. bounce/clips/my_video")
    make(a.clip, a.provider, a.voice, a.speed, a.volume)


if __name__ == "__main__":
    main()
