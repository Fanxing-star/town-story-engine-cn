"""Cross-platform CJK font auto-detection and fallback for Pillow (2D) and Blender (3D)."""

import glob
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ASSETS_FONTS_DIR = os.path.join(ROOT, "assets", "fonts")


def _windows_candidates(for_blender=False):
    win_fonts = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
    # Blender 4.x loads standalone .ttf/.otf much more reliably than .ttc collections
    if for_blender:
        names = [
            "Dengb.ttf",
            "simhei.ttf",
            "NotoSansSC-VF.ttf",
            "Deng.ttf",
            "STKAITI.TTF",
            "simfang.ttf",
            "msyhbd.ttc",
            "msyh.ttc",
            "simsun.ttc",
        ]
    else:
        names = [
            "msyhbd.ttc",
            "Dengb.ttf",
            "simhei.ttf",
            "NotoSansSC-VF.ttf",
            "msyh.ttc",
            "Deng.ttf",
            "simsun.ttc",
        ]
    return [(os.path.join(win_fonts, n), 0) for n in names]


def _macos_candidates():
    return [
        ("/System/Library/Fonts/PingFang.ttc", 0),
        ("/System/Library/Fonts/STHeiti Medium.ttc", 0),
        ("/System/Library/Fonts/STHeiti Light.ttc", 0),
        ("/System/Library/Fonts/Hiragino Sans GB.ttc", 0),
        ("/Library/Fonts/Arial Unicode.ttf", 0),
    ]


def _linux_candidates(for_blender=False):
    patterns = [
        "/usr/share/fonts/**/*NotoSansCJK*Bold*.ttc",
        "/usr/share/fonts/**/*NotoSansCJK*.otf",
        "/usr/share/fonts/**/*NotoSansSC*.ttf",
        "/usr/share/fonts/**/*NotoSansSC*.otf",
        "/usr/share/fonts/**/*SourceHanSans*.otf",
        "/usr/share/fonts/**/*SourceHanSans*.ttf",
        "/usr/share/fonts/**/*wqy-zenhei*.ttc",
        "/usr/share/fonts/**/*wqy-microhei*.ttc",
        "/usr/share/fonts/**/*DroidSansFallback*.ttf",
        "/usr/local/share/fonts/**/*Noto*CJK*",
        os.path.expanduser("~/.local/share/fonts/**/*Noto*"),
        os.path.expanduser("~/.local/share/fonts/**/*SourceHan*"),
    ]
    found = []
    for pat in patterns:
        for p in sorted(glob.glob(pat, recursive=True)):
            if p.lower().endswith((".ttf", ".otf", ".ttc")):
                found.append((p, 0))
    if for_blender:
        found.sort(key=lambda item: (0 if item[0].lower().endswith((".ttf", ".otf")) else 1, item[0]))
    return found


def _bundled_candidates(for_blender=False):
    if not os.path.isdir(ASSETS_FONTS_DIR):
        return []
    cjk_hints = ("noto", "sourcehan", "sc", "cjk", "han", "heiti", "yahei", "wqy", "zcool", "alimama", "deng")
    cands = []
    for fname in sorted(os.listdir(ASSETS_FONTS_DIR)):
        low = fname.lower()
        if not low.endswith((".ttf", ".otf", ".ttc")):
            continue
        if any(h in low for h in cjk_hints):
            cands.append((os.path.join(ASSETS_FONTS_DIR, fname), 0))
    if for_blender:
        cands.sort(key=lambda item: (0 if item[0].lower().endswith((".ttf", ".otf")) else 1, item[0]))
    return cands


def _verify_pillow_cjk(path, index=0):
    """Return True if Pillow can load this font and render a common Chinese glyph."""
    try:
        from PIL import ImageFont  # noqa: PLC0415
        font = ImageFont.truetype(path, 32, index=index)
        bbox = font.getbbox("中")
        return bool(bbox and (bbox[2] - bbox[0] > 0) and (bbox[3] - bbox[1] > 0))
    except Exception:  # noqa: BLE001
        return False


def _missing_font_message():
    if sys.platform == "win32":
        tip = "请在 Windows 设置 -> 时间和语言 -> 字体中安装“微软雅黑”或“黑体”，或将开源中文字体（如 NotoSansSC-Bold.ttf）放入 assets/fonts/。"
    elif sys.platform == "darwin":
        tip = "请确认系统已启用“苹方 / 黑体”字体，或将 NotoSansSC-Bold.ttf 放入 assets/fonts/。"
    else:
        tip = "请运行：sudo apt-get install -y fonts-noto-cjk（或 fonts-wqy-zenhei），或将 NotoSansSC-Bold.ttf 放入 assets/fonts/。"
    return (
        "未检测到可用的中文字体（CJK Font），继续渲染会导致字幕/标牌乱码或空白。\n"
        f"解决指引：{tip}\n"
        "也可以在 settings.json 的 \"subtitle.font\" 中手动指定中文字体文件绝对路径。"
    )


def find_cjk_font(preferred=None, for_blender=False, verify=True):
    """Locate a usable CJK font path and collection index.

    Returns:
        (font_path, font_index)
    Raises:
        RuntimeError with Chinese installation guidance if no CJK font is available.
    """
    candidates = []
    if preferred and os.path.isfile(preferred):
        candidates.append((os.path.abspath(preferred), 0))
    candidates.extend(_bundled_candidates(for_blender=for_blender))

    if sys.platform == "win32":
        candidates.extend(_windows_candidates(for_blender=for_blender))
    elif sys.platform == "darwin":
        candidates.extend(_macos_candidates())
    else:
        candidates.extend(_linux_candidates(for_blender=for_blender))

    seen = set()
    for path, idx in candidates:
        norm = os.path.normcase(os.path.abspath(path))
        if (norm, idx) in seen or not os.path.isfile(path):
            continue
        seen.add((norm, idx))
        if verify and not for_blender:
            if not _verify_pillow_cjk(path, idx):
                continue
        return path, idx

    # If strict Pillow verification wasn't possible (e.g. Blender embedded Python without Pillow),
    # return first existing file candidate before raising.
    if verify and for_blender:
        for path, idx in candidates:
            if os.path.isfile(path):
                return path, idx

    raise RuntimeError(_missing_font_message())


def list_available_cjk_fonts():
    """Return a deduplicated list of detected CJK font paths on the current machine."""
    cands = _bundled_candidates(for_blender=False)
    if sys.platform == "win32":
        cands.extend(_windows_candidates(for_blender=False))
    elif sys.platform == "darwin":
        cands.extend(_macos_candidates())
    else:
        cands.extend(_linux_candidates(for_blender=False))

    out = []
    seen = set()
    for path, _ in cands:
        if os.path.isfile(path):
            key = os.path.normcase(os.path.abspath(path))
            if key not in seen:
                seen.add(key)
                out.append(path)
    return out
