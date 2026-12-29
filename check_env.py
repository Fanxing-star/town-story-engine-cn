"""Town Story Engine CN — 中文环境自检与连通性诊断脚本。

用法：
    python check_env.py                      # 检查环境（不修改系统）
    python check_env.py --fix --mirror       # 自动用国内清华镜像安装缺失 Python 包
    python check_env.py --test-llm           # 额外实测 .env 大模型 API 连通性
    python check_env.py --test-tts           # 额外实测 edge-tts 中文配音连通性
"""

import argparse
import importlib
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.abspath(__file__))
CORE_DIR = os.path.join(ROOT, "bounce", "core")
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
if CORE_DIR not in sys.path:
    sys.path.insert(0, CORE_DIR)

import settings  # noqa: E402

WIN = sys.platform == "win32"
MAC = sys.platform == "darwin"
TSINGHUA_MIRROR = "https://pypi.tuna.tsinghua.edu.cn/simple"

CORE_PACKAGES = [
    ("openai", "openai", "OpenAI 兼容大模型 API 调用"),
    ("dotenv", "python-dotenv", ".env 环境变量读取"),
    ("jieba", "jieba", "中文分词与短句字幕切分"),
    ("PIL", "pillow", "中文字幕图像绘制"),
    ("numpy", "numpy", "音频与图像数值处理"),
    ("edge_tts", "edge-tts", "免费中文语音合成"),
    ("gradio", "gradio", "中文 WebUI 界面"),
]

RENDER_PACKAGES = [
    ("scipy", "scipy", "音频重采样与信号处理"),
    ("cv2", "opencv-python-headless", "视频帧与接触表处理"),
    ("soundfile", "soundfile", "音频文件读写"),
    ("pocketsphinx", "pocketsphinx", "英文语音对齐（可选）"),
]

BADGE = {
    "ok": "[通过]",
    "missing": "[缺失]",
    "optional": "[可选]",
    "fail": "[失败]",
}


def _mask_secret(secret):
    s = (secret or "").strip()
    if not s:
        return "（未设置）"
    if len(s) <= 8:
        return s[:2] + "****"
    return f"{s[:4]}****{s[-4:]}"


def _importable(mod_name):
    try:
        importlib.import_module(mod_name)
        return True
    except Exception:  # noqa: BLE001
        return False


def _install_packages(pip_names, use_mirror=False):
    if not pip_names:
        return True
    cmd = [sys.executable, "-m", "pip", "install"]
    if use_mirror:
        cmd += ["-i", TSINGHUA_MIRROR]
    cmd += pip_names
    print("  正在安装依赖：" + " ".join(pip_names))
    return subprocess.run(cmd).returncode == 0


def _check_python():
    v = sys.version_info
    ver_str = f"{v.major}.{v.minor}.{v.micro}"
    if v >= (3, 10):
        return {
            "name": "Python 版本",
            "status": "ok",
            "detail": f"Python {ver_str}（满足 ≥ 3.10）",
            "fix": "",
            "required": True,
        }
    return {
        "name": "Python 版本",
        "status": "missing",
        "detail": f"Python {ver_str} 版本过低（需 ≥ 3.10）",
        "fix": "请前往 https://www.python.org/downloads/ 安装 Python 3.11 或 3.12（勾选 Add python.exe to PATH）。",
        "required": True,
    }


def _check_packages(fix=False, use_mirror=False):
    items = []
    missing_core = []
    for mod, pip_name, desc in CORE_PACKAGES:
        if not _importable(mod):
            missing_core.append((mod, pip_name, desc))
    missing_render = []
    for mod, pip_name, desc in RENDER_PACKAGES:
        if not _importable(mod):
            missing_render.append((mod, pip_name, desc))

    if fix and (missing_core or missing_render):
        to_install = [p for _, p, _ in missing_core + missing_render]
        _install_packages(to_install, use_mirror=use_mirror)
        importlib.invalidate_caches()
        missing_core = [x for x in missing_core if not _importable(x[0])]
        missing_render = [x for x in missing_render if not _importable(x[0])]

    mirror_tip = f"pip install -i {TSINGHUA_MIRROR} "
    if not missing_core:
        items.append({
            "name": "核心 Python 依赖",
            "status": "ok",
            "detail": f"已就绪 {len(CORE_PACKAGES)}/{len(CORE_PACKAGES)} 个（剧本/配音/字幕/WebUI）",
            "fix": "",
            "required": True,
        })
    else:
        pips = " ".join(p for _, p, _ in missing_core)
        items.append({
            "name": "核心 Python 依赖",
            "status": "missing",
            "detail": "缺失：" + "、".join(f"{p}（{d}）" for _, p, d in missing_core),
            "fix": f"运行：python check_env.py --fix --mirror  或  {mirror_tip}{pips}",
            "required": True,
        })

    if not missing_render:
        items.append({
            "name": "渲染后期 Python 依赖",
            "status": "ok",
            "detail": f"已就绪 {len(RENDER_PACKAGES)}/{len(RENDER_PACKAGES)} 个（scipy/opencv/soundfile/pocketsphinx）",
            "fix": "",
            "required": False,
        })
    else:
        pips = " ".join(p for _, p, _ in missing_render)
        items.append({
            "name": "渲染后期 Python 依赖",
            "status": "optional",
            "detail": "未安装：" + "、".join(f"{p}（{d}）" for _, p, d in missing_render),
            "fix": f"运行视频合成/混音前需安装：{mirror_tip}{pips}",
            "required": False,
        })
    return items


def _check_ffmpeg():
    ff = shutil.which("ffmpeg")
    fp = shutil.which("ffprobe")
    if ff and fp:
        return {
            "name": "FFmpeg / FFprobe",
            "status": "ok",
            "detail": f"已安装：{ff}",
            "fix": "",
            "required": True,
        }
    if WIN:
        fix_tip = "运行：winget install -e --id Gyan.FFmpeg  （安装后重开终端即可生效）"
    elif MAC:
        fix_tip = "运行：brew install ffmpeg"
    else:
        fix_tip = "运行：sudo apt-get install -y ffmpeg"
    detail = "未检测到 ffmpeg" if not ff else "已检测到 ffmpeg，但缺少 ffprobe"
    return {
        "name": "FFmpeg / FFprobe",
        "status": "missing",
        "detail": f"{detail}（用于音频处理与视频合成）",
        "fix": fix_tip,
        "required": True,
    }


def _check_blender():
    exe = settings.blender_exe(required=False)
    if not exe:
        if WIN:
            fix_tip = (
                "下载安装 Blender 4.2+：https://www.blender.org/download/  "
                "或运行：winget install -e --id BlenderFoundation.Blender  "
                "（如已装在自定义盘符，请在 settings.json 的 \"blender\" 填入 blender.exe 完整路径）"
            )
        elif MAC:
            fix_tip = "运行：brew install --cask blender  或从 https://www.blender.org/download/ 下载"
        else:
            fix_tip = "从 https://www.blender.org/download/ 下载解压，或在 settings.json 配置 \"blender\" 路径"
        return {
            "name": "Blender 3D 引擎",
            "status": "missing",
            "detail": "未检测到 Blender（仅在执行 3D 渲染预览/成片时需要）",
            "fix": fix_tip,
            "required": True,
        }
    try:
        r = subprocess.run(
            [exe, "-b", "--factory-startup", "--python-expr", "import bpy;print('BLV', bpy.app.version_string)"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
        )
        ver = next((ln.split("BLV", 1)[1].strip() for ln in (r.stdout or "").splitlines() if ln.startswith("BLV")), "?")
    except Exception as exc:  # noqa: BLE001
        return {
            "name": "Blender 3D 引擎",
            "status": "fail",
            "detail": f"找到 {exe}，但启动自检失败：{exc}",
            "fix": "请重新安装 Blender 4.2+ 官方版本。",
            "required": True,
        }

    parts = ver.split(".")
    try:
        ver_tuple = (int(parts[0]), int(parts[1]) if len(parts) > 1 else 0)
    except ValueError:
        ver_tuple = (0, 0)
    if ver_tuple >= (4, 2):
        return {
            "name": "Blender 3D 引擎",
            "status": "ok",
            "detail": f"Blender {ver}（{exe}）",
            "fix": "",
            "required": True,
        }
    return {
        "name": "Blender 3D 引擎",
        "status": "fail",
        "detail": f"Blender {ver} 版本过旧（需要 4.2 或更高版本）",
        "fix": "请前往 https://www.blender.org/download/ 升级至 Blender 4.2+。",
        "required": True,
    }


def _check_cjk_fonts():
    try:
        import fonts as cjk_fonts  # noqa: PLC0415
        p2d, _ = cjk_fonts.find_cjk_font(
            preferred=settings.load().get("subtitle", {}).get("font") or None,
            for_blender=False,
            verify=True,
        )
        p3d, _ = cjk_fonts.find_cjk_font(for_blender=True, verify=True)
        total = len(cjk_fonts.list_available_cjk_fonts())
        return {
            "name": "系统中文字体 (CJK)",
            "status": "ok",
            "detail": f"已探测到 {total} 个可用字体 | 2D字幕：{p2d} | 3D标牌：{p3d}",
            "fix": "",
            "required": True,
        }
    except Exception as exc:  # noqa: BLE001
        return {
            "name": "系统中文字体 (CJK)",
            "status": "missing",
            "detail": str(exc).splitlines()[0],
            "fix": str(exc),
            "required": True,
        }


def _check_llm(test_llm=False):
    cfg = settings.llm_config()
    base = cfg["base_url"] or "（未配置）"
    model = cfg["model"] or "（未配置）"
    masked_key = _mask_secret(cfg["api_key"])
    env_exists = os.path.exists(os.path.join(ROOT, ".env"))

    if not cfg["api_key"]:
        fix_tip = (
            "复制 .env.example 为 .env（Windows：copy .env.example .env），"
            "填入 DeepSeek / 通义千问 / 智谱 GLM 的 LLM_API_KEY。"
        )
        return {
            "name": "大模型 API 配置",
            "status": "optional",
            "detail": f".env={'已创建' if env_exists else '未创建'} | Base URL={base} | Model={model} | Key={masked_key}",
            "fix": fix_tip,
            "required": False,
        }

    if not test_llm:
        return {
            "name": "大模型 API 配置",
            "status": "ok",
            "detail": f"Provider={cfg['provider']} | Model={model} | Base URL={base} | Key={masked_key}",
            "fix": "如需实测连通性，请加参数：python check_env.py --test-llm",
            "required": False,
        }

    try:
        from ai.llm_client import LLMClient  # noqa: PLC0415
        client = LLMClient()
        reply = client.complete_json(
            [{"role": "user", "content": '请仅返回 JSON：{"ok": true}'}],
            temperature=0.0,
        )
        ok_preview = (reply or "").replace("\n", " ").strip()[:60]
        return {
            "name": "大模型 API 连通性",
            "status": "ok",
            "detail": f"连接成功！Model={client.model} | Key={masked_key} | 响应={ok_preview}",
            "fix": "",
            "required": False,
        }
    except Exception as exc:  # noqa: BLE001
        return {
            "name": "大模型 API 连通性",
            "status": "fail",
            "detail": f"连接失败（Model={model}, Base URL={base}, Key={masked_key}）：{exc}",
            "fix": "请检查 .env 中的 LLM_BASE_URL、LLM_MODEL 与 LLM_API_KEY 是否匹配，或检查网络代理/余额。",
            "required": False,
        }


def _check_tts(test_tts=False):
    cfg = settings.load()["voice"]
    voice = cfg.get("edge_voice", "zh-CN-YunxiNeural")
    if not _importable("edge_tts"):
        return {
            "name": "中文配音 (edge-tts)",
            "status": "missing",
            "detail": "未安装 edge-tts",
            "fix": f"运行：pip install -i {TSINGHUA_MIRROR} edge-tts",
            "required": True,
        }
    if not test_tts:
        return {
            "name": "中文配音 (edge-tts)",
            "status": "ok",
            "detail": f"已就绪 | 默认音色={voice} | 语速={cfg.get('speed', 1.1)} | 音量={cfg.get('volume', '+0%')}",
            "fix": "如需实测网络合成，请加参数：python check_env.py --test-tts",
            "required": False,
        }
    try:
        sys.path.insert(0, os.path.join(ROOT, "audio_tools"))
        import make_voice  # noqa: PLC0415
        with tempfile.TemporaryDirectory() as tmp:
            mp3 = make_voice.edge("你好，环境自检通过。", voice, 1.0, tmp, volume="+0%")
            size = os.path.getsize(mp3)
        return {
            "name": "中文配音连通性",
            "status": "ok",
            "detail": f"合成成功（音色={voice}，{size} bytes）",
            "fix": "",
            "required": False,
        }
    except Exception as exc:  # noqa: BLE001
        return {
            "name": "中文配音连通性",
            "status": "fail",
            "detail": f"edge-tts 网络合成失败：{exc}",
            "fix": "请检查网络连接、系统时间是否准确，或升级 edge-tts：pip install -U edge-tts",
            "required": False,
        }


def format_report(items):
    lines = ["=== Town Story Engine CN 环境自检报告 ===", ""]
    for it in items:
        badge = BADGE.get(it["status"], f"[{it['status']}]")
        lines.append(f"{badge} {it['name']}：{it['detail']}")
        if it.get("fix") and it["status"] != "ok":
            for fl in str(it["fix"]).splitlines():
                lines.append(f"       -> 修复建议：{fl}")
        elif it.get("fix") and it["status"] == "ok":
            lines.append(f"       -> 提示：{it['fix']}")
    lines.append("")

    missing_req = [it for it in items if it.get("required") and it["status"] in ("missing", "fail")]
    optional_issues = [it for it in items if (not it.get("required")) and it["status"] in ("missing", "fail")]
    if not missing_req and not optional_issues:
        lines.append("结论：全部环境就绪！可直接运行 python webui.py 或 python make_video.py demo。")
    elif not missing_req:
        lines.append("结论：核心环境已就绪，仍有部分可选组件待完善（详见上方提示）。")
    else:
        names = "、".join(it["name"] for it in missing_req)
        lines.append(f"结论：尚有 {len(missing_req)} 项必备组件未就绪（{names}）。")
        lines.append("说明：即使暂未安装 Blender/FFmpeg，仍可正常使用剧本生成（generate_story.py）、中文配音与 WebUI 编排。")
    return "\n".join(lines)


def run_diagnostics(fix=False, use_mirror=False, test_llm=False, test_tts=False):
    """Run all environment checks. Returns (items, report_text, core_ready)."""
    items = [_check_python()]
    items.extend(_check_packages(fix=fix, use_mirror=use_mirror))
    items.append(_check_ffmpeg())
    items.append(_check_blender())
    items.append(_check_cjk_fonts())
    items.append(_check_llm(test_llm=test_llm))
    items.append(_check_tts(test_tts=test_tts))
    core_ready = all(it["status"] == "ok" for it in items if it.get("required"))
    return items, format_report(items), core_ready


def main():
    ap = argparse.ArgumentParser(description="Town Story Engine CN 中文环境自检工具")
    ap.add_argument("--fix", action="store_true", help="自动安装缺失的 Python 依赖包")
    ap.add_argument("--mirror", action="store_true", help="配合 --fix 使用清华 PyPI 国内镜像源")
    ap.add_argument("--test-llm", action="store_true", help="实测 .env 大模型 API 连通性")
    ap.add_argument("--test-tts", action="store_true", help="实测 edge-tts 中文配音网络连通性")
    args = ap.parse_args()

    _items, report, core_ready = run_diagnostics(
        fix=args.fix,
        use_mirror=args.mirror,
        test_llm=args.test_llm,
        test_tts=args.test_tts,
    )
    print(report)
    return 0 if core_ready else 1


if __name__ == "__main__":
    raise SystemExit(main())
