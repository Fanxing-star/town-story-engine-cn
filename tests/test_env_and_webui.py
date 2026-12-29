"""Smoke tests for Step 3: check_env diagnostics, Gradio WebUI construction, and MIT LICENSE preservation."""

import json
import os
import unittest
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import check_env  # noqa: E402
import webui  # noqa: E402


class TestEnvAndWebUI(unittest.TestCase):
    def test_license_preserved(self):
        lic_path = os.path.join(ROOT, "LICENSE")
        self.assertTrue(os.path.isfile(lic_path))
        with open(lic_path, encoding="utf-8") as f:
            txt = f.read()
        self.assertIn("MIT License", txt)
        self.assertIn("Copyright (c) 2026 Town Story Engine contributors", txt)

    def test_check_env_runs_and_masks_secrets(self):
        items, report, _core_ready = check_env.run_diagnostics(test_llm=False, test_tts=False)
        names = [it["name"] for it in items]
        self.assertIn("Python 版本", names)
        self.assertIn("Blender 3D 引擎", names)
        self.assertIn("FFmpeg / FFprobe", names)
        self.assertIn("系统中文字体 (CJK)", names)
        self.assertIn("Town Story Engine CN 环境自检报告", report)
        # Ensure masking helper hides real secret middle characters
        self.assertEqual(check_env._mask_secret("sk-1234567890abcdef"), "sk-1****cdef")
        self.assertNotIn("1234567890", check_env._mask_secret("sk-1234567890abcdef"))

    def test_webui_plan_validator(self):
        demo_plan_path = os.path.join(ROOT, "examples", "demo_cn", "plan.json")
        with open(demo_plan_path, encoding="utf-8") as f:
            plan_str = f.read()
        ok, report, normalized = webui.validate_plan_json_str(plan_str)
        self.assertTrue(ok, report)
        self.assertEqual(len(normalized["beats"]), 3)

        bad_ok, bad_report, _ = webui.validate_plan_json_str("{bad json")
        self.assertFalse(bad_ok)
        self.assertIn("JSON", bad_report)

        schema_ok, schema_report, _ = webui.validate_plan_json_str(json.dumps({"cast": {}, "beats": []}))
        self.assertFalse(schema_ok)
        self.assertIn("cast", schema_report)

    def test_webui_builds_blocks_cleanly(self):
        app = webui.build_app()
        self.assertIsNotNone(app)
        self.assertIn("demo_cn", webui.list_clips()[0])


if __name__ == "__main__":
    unittest.main()
