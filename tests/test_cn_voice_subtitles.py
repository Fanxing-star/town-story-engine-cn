"""Tests for Step 2: Chinese demo plan, jieba tokenization, timing alignment, short captions, CJK fonts, and Pillow rendering."""

import json
import os
import sys
import tempfile
import unittest

from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CORE = os.path.join(ROOT, "bounce", "core")
TOOLS = os.path.join(ROOT, "bounce", "tools")
for p in (ROOT, CORE, TOOLS):
    if p not in sys.path:
        sys.path.insert(0, p)

from ai.prompts import load_engine_catalog  # noqa: E402
from ai.validator import validate_and_normalize_plan  # noqa: E402
import fonts  # noqa: E402
import picture_check  # noqa: E402
import post  # noqa: E402
import vo_prep  # noqa: E402
import zh_text  # noqa: E402

DEMO_CN_DIR = os.path.join(ROOT, "examples", "demo_cn")


class TestChineseVoiceAndSubtitles(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = load_engine_catalog(ROOT)
        with open(os.path.join(DEMO_CN_DIR, "script.txt"), encoding="utf-8") as f:
            cls.script = f.read().strip()
        with open(os.path.join(DEMO_CN_DIR, "plan.json"), encoding="utf-8") as f:
            cls.plan = json.load(f)

    def test_demo_cn_plan_passes_validator_and_picture_check(self):
        _, errors, _ = validate_and_normalize_plan(self.plan, self.catalog)
        self.assertEqual(errors, [], f"validator errors: {errors}")

        pic_problems = []
        for i, missing, _waived, _warn in picture_check.check_plan(self.plan):
            for word, need in missing:
                pic_problems.append(f"beat {i} missing {word!r}: {need}")
        self.assertEqual(pic_problems, [], f"picture_check problems: {pic_problems}")

    def test_zh_tokenize_align_and_short_captions(self):
        toks = zh_text.tokenize(self.script)
        self.assertGreater(len(toks), 15)
        self.assertTrue(all(zh_text.norm_token(t) for t in toks))

        # Simulate edge-tts sentence boundary marks for the 3 sentences (plus one inner pause cut)
        fake_marks = {
            "word_marks": [],
            "sentence_marks": [
                [0.10, 3.30, "在这个小镇，谁喊你的名字，你就会立刻摔倒。"],
                [3.60, 8.00, "小明最讨厌自己的名字，可同桌小美天天喊个不停。小明！小明！"],
                [8.30, 11.40, "于是他把名字改成了谁也念不出来的字。"],
            ],
        }
        cuts = [(0.0, 0.08), (3.35, 3.55)]
        speed = 1.05
        duration = vo_prep.remap_time(11.45, cuts, speed)
        aligned_toks, times, method = vo_prep.align_chinese_from_marks(
            self.script, fake_marks, duration, cuts=cuts, speed=speed
        )
        self.assertEqual(method, "edge_sentence_boundary")
        self.assertEqual(len(aligned_toks), len(times))

        # Strictly monotonic start times within [0, duration]
        for i in range(len(times)):
            s, e = times[i]
            self.assertGreaterEqual(s, 0.0)
            self.assertLessEqual(e, duration + 1e-3)
            self.assertLess(s, e)
            if i > 0:
                self.assertGreater(s, times[i - 1][0])

        caps = zh_text.build_captions(aligned_toks, times, duration, mode="clause", max_chars=6, min_chars=2)
        self.assertGreaterEqual(len(caps), 6)
        for t0, t1, txt in caps:
            self.assertLess(t0, t1)
            self.assertTrue(txt.strip())
            self.assertLessEqual(zh_text.visual_width(txt), 6.2, f"caption too wide: {txt!r}")

    def test_cjk_font_detection(self):
        path_2d, _ = fonts.find_cjk_font(for_blender=False, verify=True)
        path_3d, _ = fonts.find_cjk_font(for_blender=True, verify=True)
        self.assertTrue(os.path.isfile(path_2d))
        self.assertTrue(os.path.isfile(path_3d))
        if sys.platform == "win32":
            self.assertTrue(
                path_3d.lower().endswith((".ttf", ".otf")),
                f"expected standalone .ttf/.otf for Blender on Windows, got {path_3d}",
            )

    def test_post_renders_chinese_caption_and_wraps(self):
        # Verify wrapping prevents overflow on a long no-space Chinese string
        long_zh = "凌晨两点便利店千万不要抬头看天花板上的倒影"
        f = post._font("word", 34, text=long_zh)
        lines = post._wrap(f, long_zh, 0.0, 540 * 0.9)
        self.assertGreaterEqual(len(lines), 2)
        for ln in lines:
            self.assertLessEqual(post._advances(f, ln, 0.0)[1], 540 * 0.9 + 2)

        # Render caption onto a synthetic dark frame and assert pixels actually changed
        with tempfile.TemporaryDirectory() as tmp:
            fp = os.path.join(tmp, "0001.png")
            Image.new("RGB", (540, 960), (20, 30, 50)).save(fp)
            data = {
                "fps": 24,
                "captions": [[0.0, 2.0, "立刻摔倒", "word"]],
                "effects": [],
            }
            post.captions(tmp, data)
            out_im = Image.open(fp).convert("RGB")
            extrema = out_im.getextrema()
            # Drawn white caption with black stroke must change pixel range vs solid (20,30,50)
            self.assertGreater(extrema[0][1], 200)
            self.assertLess(extrema[0][0], 10)


if __name__ == "__main__":
    unittest.main()
