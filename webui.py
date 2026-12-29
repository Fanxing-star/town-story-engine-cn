"""Town Story Engine CN — 轻量中文 Gradio WebUI 创作台。

启动方式：
    python webui.py
    python webui.py --port 7860 --no-browser
    python make_video.py webui
"""

import argparse
import glob
import inspect
import json
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
BOUNCE_DIR = os.path.join(ROOT, "bounce")
CLIPS_DIR = os.path.join(BOUNCE_DIR, "clips")
CORE_DIR = os.path.join(BOUNCE_DIR, "core")
TOOLS_DIR = os.path.join(BOUNCE_DIR, "tools")
AUDIO_DIR = os.path.join(ROOT, "audio_tools")
DEMO_CN_DIR = os.path.join(ROOT, "examples", "demo_cn")

for _p in (ROOT, CORE_DIR, TOOLS_DIR, AUDIO_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import check_env  # noqa: E402
import generate_story as GS  # noqa: E402
import settings  # noqa: E402
import zh_text  # noqa: E402
from ai.llm_client import LLMClient  # noqa: E402
from ai.prompts import load_engine_catalog  # noqa: E402
from ai.validator import validate_and_normalize_plan  # noqa: E402

BUILTIN_DEMO_LABEL = "demo_cn（内置中文示例）"

CN_VOICES = [
    ("云希（活泼叙事男声，默认）", "zh-CN-YunxiNeural"),
    ("晓晓（自然亲切女声）", "zh-CN-XiaoxiaoNeural"),
    ("云扬（沉稳解说男声）", "zh-CN-YunyangNeural"),
    ("云健（热血解说男声）", "zh-CN-YunjianNeural"),
    ("晓伊（温柔故事女声）", "zh-CN-XiaoyiNeural"),
    ("云夏（少年男声）", "zh-CN-YunxiaNeural"),
    ("晓北（东北特色女声）", "zh-CN-liaoning-XiaobeiNeural"),
]
VOICE_LABEL_TO_ID = {label: vid for label, vid in CN_VOICES}
VOICE_ID_TO_LABEL = {vid: label for label, vid in CN_VOICES}

STYLES = ["规则怪谈", "都市传说", "悬疑故事", "校园奇闻", "脑洞喜剧"]
VOLUMES = ["-10%", "-5%", "+0%", "+5%", "+10%"]
UTF8_ENV = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8")


def list_clips():
    names = [BUILTIN_DEMO_LABEL]
    if os.path.isdir(CLIPS_DIR):
        for entry in sorted(os.listdir(CLIPS_DIR)):
            full = os.path.join(CLIPS_DIR, entry)
            if os.path.isdir(full) and not entry.startswith("."):
                names.append(entry)
    return names


def resolve_clip_dir(clip_name):
    raw = (clip_name or "").strip()
    if not raw or raw == BUILTIN_DEMO_LABEL:
        return DEMO_CN_DIR, "demo_cn"
    if raw.startswith("demo_cn"):
        return os.path.join(CLIPS_DIR, "demo_cn"), "demo_cn"
    return os.path.join(CLIPS_DIR, raw), raw


def ensure_writable_clip(clip_name):
    """Ensure a writable folder exists under bounce/clips/<name> (copying demo_cn if selected)."""
    raw = (clip_name or "").strip()
    if not raw or raw == BUILTIN_DEMO_LABEL:
        dst = os.path.join(CLIPS_DIR, "demo_cn")
        os.makedirs(os.path.join(dst, "audio"), exist_ok=True)
        for fn in ("script.txt", "plan.json"):
            src = os.path.join(DEMO_CN_DIR, fn)
            tgt = os.path.join(dst, fn)
            if os.path.isfile(src) and not os.path.isfile(tgt):
                shutil.copyfile(src, tgt)
        story_p = os.path.join(dst, "story.py")
        if not os.path.isfile(story_p):
            with open(story_p, "w", encoding="utf-8") as f:
                f.write(GS.STUB)
        return dst, "demo_cn"
    dst = os.path.join(CLIPS_DIR, raw)
    os.makedirs(os.path.join(dst, "audio"), exist_ok=True)
    story_p = os.path.join(dst, "story.py")
    if not os.path.isfile(story_p):
        with open(story_p, "w", encoding="utf-8") as f:
            f.write(GS.STUB)
    return dst, raw


def validate_plan_json_str(plan_str):
    """Parse and validate plan.json text against engine catalog and picture_check.

    Returns:
        (ok, report_text, normalized_plan_dict_or_none)
    """
    text = (plan_str or "").strip()
    if not text:
        return False, "[错误] plan.json 内容为空。", None
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError as exc:
        return False, f"[错误] JSON 语法有误：{exc.msg}（第 {exc.lineno} 行第 {exc.colno} 列）", None

    catalog = load_engine_catalog(ROOT)
    normalized, errors, warnings = validate_and_normalize_plan(parsed, catalog)

    pic_issues = []
    if not errors:
        try:
            import picture_check  # noqa: PLC0415
            for i, missing, waived, warn in picture_check.check_plan(normalized):
                for word, need in missing:
                    pic_issues.append(f"beat {i}: 文案提到「{word}」，但画面未编排：{need}")
                for word, why in waived:
                    warnings.append(f"beat {i}: 已豁免「{word}」（{why}）")
                for w in warn:
                    warnings.append(f"beat {i}: {w}")
        except Exception as exc:  # noqa: BLE001
            warnings.append(f"画面校验跳过：{exc}")

    lines = []
    if errors:
        lines.append(f"[未通过] 发现 {len(errors)} 处结构/参数错误：")
        lines.extend(f"  - {e}" for e in errors[:20])
        return False, "\n".join(lines), normalized

    beats_n = len(normalized.get("beats", []))
    cast_n = len(normalized.get("cast", {}))
    lines.append(f"[通过] Schema 校验成功！共 {beats_n} 个分镜，{cast_n} 名角色。")
    if pic_issues:
        lines.append(f"[提示] picture_check 发现 {len(pic_issues)} 条画面匹配建议：")
        lines.extend(f"  - {p}" for p in pic_issues[:10])
    if warnings:
        lines.append(f"[警告] {len(warnings)} 条提示：")
        lines.extend(f"  - {w}" for w in warnings[:10])
    return True, "\n".join(lines), normalized


def _write_env_updates(updates):
    """Update specific KEY=VALUE pairs in .env while preserving unrelated lines and comments."""
    env_path = os.path.join(ROOT, ".env")
    lines = []
    if os.path.isfile(env_path):
        with open(env_path, encoding="utf-8") as f:
            lines = f.read().splitlines()
    elif os.path.isfile(os.path.join(ROOT, ".env.example")):
        with open(os.path.join(ROOT, ".env.example"), encoding="utf-8") as f:
            lines = f.read().splitlines()

    remaining = {k: str(v) for k, v in updates.items() if v is not None and str(v).strip() != ""}
    new_lines = []
    for ln in lines:
        stripped = ln.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            k = stripped.split("=", 1)[0].strip()
            if k in remaining:
                new_lines.append(f"{k}={remaining.pop(k)}")
                continue
        new_lines.append(ln)
    for k, v in remaining.items():
        new_lines.append(f"{k}={v}")

    with open(env_path, "w", encoding="utf-8") as f:
        f.write("\n".join(new_lines) + "\n")
    return env_path


def save_env_and_settings(
    provider,
    base_url,
    model,
    api_key,
    voice_label,
    speed,
    volume,
    max_chars,
    subtitle_font,
    render_jobs,
):
    env_updates = {
        "LLM_BASE_URL": base_url,
        "LLM_MODEL": model,
    }
    if api_key and api_key.strip():
        env_updates["LLM_API_KEY"] = api_key.strip()
    _write_env_updates(env_updates)

    cfg = settings.load()
    cfg["llm"]["provider"] = provider
    cfg["llm"]["base_url"] = (base_url or "").strip()
    cfg["llm"]["model"] = (model or "").strip()
    cfg["voice"]["edge_voice"] = VOICE_LABEL_TO_ID.get(voice_label, voice_label or "zh-CN-YunxiNeural")
    cfg["voice"]["speed"] = float(speed)
    cfg["voice"]["volume"] = volume or "+0%"
    cfg.setdefault("subtitle", {})
    cfg["subtitle"]["max_chars"] = int(max_chars)
    cfg["subtitle"]["font"] = (subtitle_font or "").strip()
    cfg["render_jobs"] = max(1, int(render_jobs))

    with open(settings.SETTINGS, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)

    key_status = "已更新" if (api_key and api_key.strip()) else "保持原状（未覆盖）"
    return f"[已保存] .env（API Key {key_status}）与 settings.json 已更新！\n默认音色：{cfg['voice']['edge_voice']} | 模型：{cfg['llm']['model']}"


def _load_cast_rows():
    catalog = load_engine_catalog(ROOT)
    return [[name, role or "内置角色"] for name, role in sorted(catalog["avatars"].items())]


def _collect_clip_outputs(clip_dir):
    audio_p = None
    for cand in ("audio/vo.wav", "audio/vo_raw.mp3", "audio/vo_raw.wav"):
        full = os.path.join(clip_dir, cand)
        if os.path.isfile(full):
            audio_p = full
            break
    video_p = os.path.join(clip_dir, "out.mp4")
    if not os.path.isfile(video_p):
        video_p = None
    sheets = sorted(glob.glob(os.path.join(clip_dir, "sheet_*.jpg")))
    return audio_p, video_p, sheets


def _load_clip_plan(clip_name):
    clip_dir, real_name = resolve_clip_dir(clip_name)
    plan_path = os.path.join(clip_dir, "plan.json")
    if not os.path.isfile(plan_path):
        return "", None, None, [], f"[提示] 项目 {real_name} 暂无 plan.json"
    with open(plan_path, encoding="utf-8") as f:
        plan_str = f.read()
    audio_p, video_p, sheets = _collect_clip_outputs(clip_dir)
    return plan_str, audio_p, video_p, sheets, f"[已加载] 项目：{real_name}（{plan_path}）"


def _on_provider_change(provider):
    preset = settings.LLM_PRESETS.get(provider, settings.LLM_PRESETS["custom"])
    return preset.get("base_url", ""), preset.get("model", "")


def _action_generate(
    topic,
    script_text,
    style,
    duration,
    clip_name,
    provider,
    base_url,
    model,
    api_key,
):
    topic = (topic or "").strip()
    script_text = (script_text or "").strip()
    if not topic and not script_text:
        return clip_name, "", "[错误] 请先输入故事主题，或展开“已有中文脚本”粘贴文案。"
    try:
        client = LLMClient(
            provider=provider or None,
            base_url=(base_url or "").strip() or None,
            model=(model or "").strip() or None,
            api_key=(api_key or "").strip() or None,
        )
        if not client.api_key:
            return (
                clip_name,
                "",
                "[错误] 未检测到 LLM_API_KEY。请在左侧“大模型设置”填入 API Key，或在“环境诊断与配置”Tab 保存到 .env。",
            )
        res = GS.generate_story(
            topic=topic or None,
            script_text=script_text or None,
            style=style,
            duration=float(duration),
            max_retries=client.max_retries,
            client=client,
            repo_root=ROOT,
            clip_name=(clip_name or "").strip() or None,
            write_files=True,
            verbose=False,
        )
        plan_str = json.dumps(res["plan"], ensure_ascii=False, indent=2)
        msg = (
            f"[生成成功] 项目：{res['clip_name']}\n"
            f"分镜数：{len(res['plan']['beats'])} | 角色数：{len(res['plan']['cast'])}\n"
            f"plan.json：{res['plan_path']}\n"
            f"script.txt：{res['script_path']}"
        )
        if res["warnings"]:
            msg += f"\n提示警告（{len(res['warnings'])} 条）：\n" + "\n".join(f"  - {w}" for w in res["warnings"][:8])
        return res["clip_name"], plan_str, msg
    except Exception as exc:  # noqa: BLE001
        return clip_name, "", f"[生成失败] {exc}"


def _action_save_and_check(clip_name, plan_str):
    ok, report, normalized = validate_plan_json_str(plan_str)
    if not ok:
        return report, plan_str
    clip_dir, real_name = ensure_writable_clip(clip_name)
    GS._write_clip_outputs(clip_dir, normalized)
    pretty = json.dumps(normalized, ensure_ascii=False, indent=2)
    return f"{report}\n[已保存] 项目 {real_name} -> {os.path.join(clip_dir, 'plan.json')}", pretty


def _action_voice_and_captions(clip_name, plan_str, voice_label, speed, volume, max_chars):
    ok, report, normalized = validate_plan_json_str(plan_str)
    if not ok:
        return None, "", f"[已中止] 请先修复 plan.json 错误：\n{report}"
    clip_dir, real_name = ensure_writable_clip(clip_name)
    GS._write_clip_outputs(clip_dir, normalized)

    voice_id = VOICE_LABEL_TO_ID.get(voice_label, voice_label or "zh-CN-YunxiNeural")
    try:
        import make_voice  # noqa: PLC0415
        import vo_prep  # noqa: PLC0415

        mp3_path = make_voice.make(clip_dir, provider="edge", voice=voice_id, speed=float(speed), volume=volume)
        script_path = os.path.join(clip_dir, "script.txt")
        with open(script_path, encoding="utf-8") as f:
            script_text = f.read().strip()

        marks_path = os.path.join(clip_dir, "audio", "vo_raw_marks.json")
        marks = {}
        if os.path.isfile(marks_path):
            with open(marks_path, encoding="utf-8") as f:
                marks = json.load(f)

        dur = max(
            [m[1] for m in marks.get("word_marks", [])]
            + [m[1] for m in marks.get("sentence_marks", [])]
            + [max(2.0, len(script_text) / 4.2)]
        )
        toks, times, method = vo_prep.align_chinese_from_marks(script_text, marks, dur)
        caps = zh_text.build_captions(toks, times, dur, mode="clause", max_chars=int(max_chars), min_chars=2)
        cap_lines = [f"[{t0:5.2f}s -> {t1:5.2f}s] {txt}" for t0, t1, txt in caps]

        # Write timings.json preview if ffmpeg isn't available yet
        if not shutil.which("ffmpeg"):
            with open(os.path.join(clip_dir, "timings.json"), "w", encoding="utf-8") as f:
                json.dump(
                    {
                        "words": toks,
                        "times": [[round(s, 3), round(e, 3)] for s, e in times],
                        "duration": round(dur, 3),
                        "lang": "zh",
                    },
                    f,
                    ensure_ascii=False,
                    indent=2,
                )

        size_kb = os.path.getsize(mp3_path) / 1024
        status = (
            f"[配音成功] 项目：{real_name} | 音色：{voice_id} | 大小：{size_kb:.1f} KB\n"
            f"对齐方式：{method} | 词元数：{len(toks)} | 字幕句数：{len(caps)}（每屏 ≤{int(max_chars)} 字）"
        )
        return mp3_path, "\n".join(cap_lines), status
    except Exception as exc:  # noqa: BLE001
        return None, "", f"[配音失败] {exc}"


def _action_render(clip_name, plan_str, mode):
    if mode in ("preview", "final", "post"):
        if not shutil.which("ffmpeg"):
            return None, [], "[无法渲染] 本机未检测到 FFmpeg。请先前往“环境诊断与配置”Tab 查看安装命令（Windows：winget install -e --id Gyan.FFmpeg）。"
    if mode in ("preview", "final"):
        if not settings.blender_exe(required=False):
            return None, [], "[无法渲染] 本机未检测到 Blender 4.2+。请先安装 Blender 或在 settings.json 中填入 blender.exe 路径。"

    ok, report, normalized = validate_plan_json_str(plan_str)
    if not ok:
        return None, [], f"[已中止] 请先修复 plan.json 错误：\n{report}"
    clip_dir, real_name = ensure_writable_clip(clip_name)
    GS._write_clip_outputs(clip_dir, normalized)

    cmd = [sys.executable, os.path.join(ROOT, "make_video.py"), mode, real_name]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", env=UTF8_ENV)
        _audio_p, video_p, sheets = _collect_clip_outputs(clip_dir)
        log = ((r.stdout or "") + "\n" + (r.stderr or "")).strip()[-3000:]
        if r.returncode != 0:
            return video_p, sheets, f"[渲染失败] 退出码 {r.returncode}\n{log}"
        return video_p, sheets, f"[渲染完成] 项目：{real_name}（模式：{mode}）\n{log}"
    except Exception as exc:  # noqa: BLE001
        return None, [], f"[渲染异常] {exc}"


def _action_diagnose(test_llm, test_tts):
    _items, report, _ok = check_env.run_diagnostics(test_llm=bool(test_llm), test_tts=bool(test_tts))
    return report


def _create_blocks():
    import gradio as gr  # noqa: PLC0415

    kwargs = {"title": "Town Story Engine CN - 中文短视频创作台"}
    try:
        sig = inspect.signature(gr.Blocks.__init__)
        if "theme" in sig.parameters:
            kwargs["theme"] = gr.themes.Soft()
    except (TypeError, ValueError):
        pass
    return gr.Blocks(**kwargs)


def build_app():
    import gradio as gr  # noqa: PLC0415

    llm_cfg = settings.llm_config()
    all_cfg = settings.load()
    voice_cfg = all_cfg.get("voice", {})
    sub_cfg = all_cfg.get("subtitle", {})
    default_voice_label = VOICE_ID_TO_LABEL.get(voice_cfg.get("edge_voice", "zh-CN-YunxiNeural"), CN_VOICES[0][0])

    demo_plan_path = os.path.join(DEMO_CN_DIR, "plan.json")
    default_plan_str = ""
    if os.path.isfile(demo_plan_path):
        with open(demo_plan_path, encoding="utf-8") as f:
            default_plan_str = f.read()

    cast_lineup_img = os.path.join(ROOT, "assets", "cast_lineup.jpg")
    if not os.path.isfile(cast_lineup_img):
        cast_lineup_img = None

    with _create_blocks() as app:
        gr.Markdown(
            "# Town Story Engine CN · 中文短视频创作台\n"
            "基于 [CocajolaOffical/town-story-engine](https://github.com/CocajolaOffical/town-story-engine) 中国本土化开源重构 | "
            "支持 **DeepSeek / 通义千问 / 智谱 GLM** + **中文 edge-tts 配音** + **jieba 短句字幕**"
        )

        with gr.Tabs():
            # ==================== Tab 1: 创作与渲染台 ====================
            with gr.Tab("故事创作与渲染台"):
                with gr.Row():
                    with gr.Column(scale=5):
                        topic_in = gr.Textbox(
                            label="故事主题",
                            placeholder="例如：深夜便利店守则 / 晚自习后教室后门不能打开",
                            lines=2,
                        )
                        with gr.Row():
                            ex1 = gr.Button("示例：深夜便利店守则", size="sm")
                            ex2 = gr.Button("示例：教室后门守则", size="sm")
                            ex3 = gr.Button("示例：说谎鼻子变长", size="sm")

                        with gr.Accordion("已有中文脚本（可选，填写则逐字保留并生成分镜）", open=False):
                            script_in = gr.Textbox(label="中文脚本正文", lines=5, placeholder="粘贴你的完整中文旁白...")

                        with gr.Row():
                            style_in = gr.Dropdown(label="题材风格", choices=STYLES, value="规则怪谈")
                            duration_in = gr.Slider(label="目标时长（秒）", minimum=15, maximum=120, step=5, value=45)
                            clip_name_in = gr.Textbox(label="项目名称（留空自动生成）", placeholder="demo_cn")

                        with gr.Accordion("大模型配置（留空 API Key 自动读取 .env）", open=False):
                            provider_in = gr.Dropdown(
                                label="服务商预设",
                                choices=list(settings.LLM_PRESETS.keys()),
                                value=llm_cfg["provider"] if llm_cfg["provider"] in settings.LLM_PRESETS else "deepseek",
                            )
                            base_url_in = gr.Textbox(label="LLM_BASE_URL", value=llm_cfg["base_url"])
                            model_in = gr.Textbox(label="LLM_MODEL", value=llm_cfg["model"])
                            api_key_in = gr.Textbox(label="LLM_API_KEY（临时覆盖，不打印）", type="password", value="")

                        with gr.Accordion("中文配音与字幕设置", open=True):
                            voice_in = gr.Dropdown(
                                label="中文配音员（edge-tts 免费）",
                                choices=[label for label, _ in CN_VOICES],
                                value=default_voice_label,
                            )
                            with gr.Row():
                                speed_in = gr.Slider(label="语速倍率", minimum=0.8, maximum=1.3, step=0.05, value=float(voice_cfg.get("speed", 1.1)))
                                volume_in = gr.Dropdown(label="音量", choices=VOLUMES, value=voice_cfg.get("volume", "+0%"))
                                max_chars_in = gr.Slider(label="字幕每屏字数", minimum=2, maximum=10, step=1, value=int(sub_cfg.get("max_chars", 6)))

                    with gr.Column(scale=7):
                        with gr.Row():
                            btn_gen = gr.Button("① 一键生成 plan.json", variant="primary")
                            btn_check = gr.Button("② 校验并保存")
                            btn_voice = gr.Button("③ 生成中文配音与字幕")
                        with gr.Row():
                            btn_preview = gr.Button("④ 渲染预览视频 (540p)")
                            btn_final = gr.Button("⑤ 渲染高清成片 (1080p)")

                        plan_editor = gr.Code(
                            label="plan.json（支持在线手动微调）",
                            value=default_plan_str,
                            language="json",
                            lines=16,
                        )
                        status_box = gr.Textbox(label="执行状态与日志", lines=6, interactive=False)

                with gr.Row():
                    with gr.Column(scale=5):
                        audio_out = gr.Audio(label="中文配音试听", type="filepath")
                        caps_out = gr.Textbox(label="动态短句字幕时间轴预览（jieba 切分）", lines=8, interactive=False)
                    with gr.Column(scale=7):
                        video_out = gr.Video(label="成片视频预览（需安装 Blender + FFmpeg）")
                        sheet_out = gr.Gallery(label="分镜接触表预览（sheet_*.jpg）", columns=2, height=220)

                ex1.click(lambda: "深夜便利店守则：凌晨两点后绝对不要看冰柜的玻璃倒影", outputs=topic_in)
                ex2.click(lambda: "晚自习下课后，如果教室后门自己开了，千万不要回头应声", outputs=topic_in)
                ex3.click(lambda: "在这个小镇，每说一次谎，你的鼻子就会立刻变长一截", outputs=topic_in)

                provider_in.change(_on_provider_change, inputs=provider_in, outputs=[base_url_in, model_in])

                btn_gen.click(
                    _action_generate,
                    inputs=[topic_in, script_in, style_in, duration_in, clip_name_in, provider_in, base_url_in, model_in, api_key_in],
                    outputs=[clip_name_in, plan_editor, status_box],
                )
                btn_check.click(_action_save_and_check, inputs=[clip_name_in, plan_editor], outputs=[status_box, plan_editor])
                btn_voice.click(
                    _action_voice_and_captions,
                    inputs=[clip_name_in, plan_editor, voice_in, speed_in, volume_in, max_chars_in],
                    outputs=[audio_out, caps_out, status_box],
                )
                btn_preview.click(
                    lambda cn, ps: _action_render(cn, ps, "preview"),
                    inputs=[clip_name_in, plan_editor],
                    outputs=[video_out, sheet_out, status_box],
                )
                btn_final.click(
                    lambda cn, ps: _action_render(cn, ps, "final"),
                    inputs=[clip_name_in, plan_editor],
                    outputs=[video_out, sheet_out, status_box],
                )

            # ==================== Tab 2: 项目管理与二次后期 ====================
            with gr.Tab("项目管理与二次后期"):
                with gr.Row():
                    clip_selector = gr.Dropdown(label="选择已有项目", choices=list_clips(), value=BUILTIN_DEMO_LABEL)
                    btn_refresh_clips = gr.Button("刷新列表", size="sm")
                    btn_load_clip = gr.Button("加载项目", variant="primary", size="sm")
                    btn_post_only = gr.Button("仅重做字幕与混音 (post)", size="sm")
                mgr_plan = gr.Code(label="项目 plan.json", language="json", lines=14)
                mgr_status = gr.Textbox(label="状态", lines=4, interactive=False)
                with gr.Row():
                    mgr_audio = gr.Audio(label="项目配音", type="filepath")
                    mgr_video = gr.Video(label="项目视频")
                mgr_sheets = gr.Gallery(label="接触表", columns=2, height=200)

                btn_refresh_clips.click(lambda: gr.update(choices=list_clips()), outputs=clip_selector)
                btn_load_clip.click(_load_clip_plan, inputs=clip_selector, outputs=[mgr_plan, mgr_audio, mgr_video, mgr_sheets, mgr_status])
                btn_post_only.click(
                    lambda cn, ps: _action_render(cn, ps, "post"),
                    inputs=[clip_selector, mgr_plan],
                    outputs=[mgr_video, mgr_sheets, mgr_status],
                )

            # ==================== Tab 3: 内置角色图鉴 ====================
            with gr.Tab("内置角色图鉴"):
                gr.Markdown("共内置 **33 个** 可直接使用的 Roblox 风格角色，`plan.json` 的 `cast` value 填入下方角色代号即可：")
                if cast_lineup_img:
                    gr.Image(value=cast_lineup_img, label="33 位内置角色全家福（assets/cast_lineup.jpg）", interactive=False)
                gr.Dataframe(
                    headers=["角色代号 (avatar)", "定位说明"],
                    value=_load_cast_rows(),
                    interactive=False,
                )

            # ==================== Tab 4: 环境诊断与全局配置 ====================
            with gr.Tab("环境诊断与全局配置"):
                with gr.Row():
                    with gr.Column(scale=6):
                        gr.Markdown("### 环境自检")
                        with gr.Row():
                            chk_llm = gr.Checkbox(label="同时实测大模型 API 连通性", value=False)
                            chk_tts = gr.Checkbox(label="同时实测 edge-tts 网络连通性", value=False)
                        btn_diag = gr.Button("一键运行环境自检", variant="primary")
                        diag_out = gr.Textbox(label="自检结果", lines=16, interactive=False)
                    with gr.Column(scale=6):
                        gr.Markdown("### 保存默认配置到 `.env` 与 `settings.json`")
                        cfg_provider = gr.Dropdown(
                            label="默认大模型服务商",
                            choices=list(settings.LLM_PRESETS.keys()),
                            value=llm_cfg["provider"] if llm_cfg["provider"] in settings.LLM_PRESETS else "deepseek",
                        )
                        cfg_base = gr.Textbox(label="默认 LLM_BASE_URL", value=llm_cfg["base_url"])
                        cfg_model = gr.Textbox(label="默认 LLM_MODEL", value=llm_cfg["model"])
                        cfg_key = gr.Textbox(label="默认 LLM_API_KEY（留空不覆盖现有值）", type="password", value="")
                        cfg_voice = gr.Dropdown(
                            label="默认中文配音员",
                            choices=[label for label, _ in CN_VOICES],
                            value=default_voice_label,
                        )
                        with gr.Row():
                            cfg_speed = gr.Slider(label="默认语速", minimum=0.8, maximum=1.3, step=0.05, value=float(voice_cfg.get("speed", 1.1)))
                            cfg_vol = gr.Dropdown(label="默认音量", choices=VOLUMES, value=voice_cfg.get("volume", "+0%"))
                            cfg_chars = gr.Slider(label="默认每屏字幕字数", minimum=2, maximum=10, step=1, value=int(sub_cfg.get("max_chars", 6)))
                        with gr.Row():
                            cfg_font = gr.Textbox(label="自定义中文字体路径（留空自动探测）", value=sub_cfg.get("font", ""))
                            cfg_jobs = gr.Slider(label="并发渲染进程数 (render_jobs)", minimum=1, maximum=6, step=1, value=int(all_cfg.get("render_jobs", 3)))
                        btn_save_cfg = gr.Button("保存全局配置", variant="secondary")
                        cfg_status = gr.Textbox(label="保存状态", lines=3, interactive=False)

                cfg_provider.change(_on_provider_change, inputs=cfg_provider, outputs=[cfg_base, cfg_model])
                btn_diag.click(_action_diagnose, inputs=[chk_llm, chk_tts], outputs=diag_out)
                btn_save_cfg.click(
                    save_env_and_settings,
                    inputs=[cfg_provider, cfg_base, cfg_model, cfg_key, cfg_voice, cfg_speed, cfg_vol, cfg_chars, cfg_font, cfg_jobs],
                    outputs=cfg_status,
                )

    return app


def main():
    ap = argparse.ArgumentParser(description="Town Story Engine CN Gradio WebUI")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=7860)
    ap.add_argument("--share", action="store_true")
    ap.add_argument("--no-browser", action="store_true")
    args = ap.parse_args()

    app = build_app()
    launch_kwargs = {
        "server_name": args.host,
        "server_port": args.port,
        "share": args.share,
        "inbrowser": not args.no_browser,
    }
    try:
        import gradio as gr  # noqa: PLC0415
        sig = inspect.signature(app.launch)
        if "theme" in sig.parameters:
            launch_kwargs["theme"] = gr.themes.Soft()
    except (TypeError, ValueError):
        pass

    print(f"Town Story Engine CN WebUI 已启动：http://{args.host}:{args.port}")
    app.launch(**launch_kwargs)


if __name__ == "__main__":
    main()
