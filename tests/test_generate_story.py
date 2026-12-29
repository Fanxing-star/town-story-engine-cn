"""Offline unit tests for Step 1: JSON extraction, schema validation, and auto-retry story generation."""

import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from ai.prompts import load_engine_catalog  # noqa: E402
from ai.validator import extract_json, validate_and_normalize_plan  # noqa: E402
from generate_story import generate_story  # noqa: E402


VALID_PLAN = {
    "cast": {"xiaoming": "red", "clerk": "gary"},
    "beats": [
        {
            "text": "深夜便利店禁止回头看。",
            "set": "school_hall_night",
            "place": {"xiaoming": [-8, 0.5, -90], "clerk": [6, -1.0, 90]},
            "do": [
                {"who": "xiaoming", "do": "run", "to": [0, 0.5], "at": 0},
                {"who": "clerk", "do": "point", "xy": [0, 0.5], "at": 0.2},
            ],
            "life": [0, 0],
        },
        {
            "text": "店员盯着我递来一把钥匙。",
            "set": "school_hall_night",
            "place": {"xiaoming": [-2.5, 0.5, 45], "clerk": [2.5, 0.5, -45]},
            "do": [
                {"who": "clerk", "do": "face", "face": "sus", "at": 0},
                {"who": "clerk", "do": "hold", "item": "remote", "at": 0.2},
            ],
            "life": [0, 0],
        },
        {
            "text": "我低头才发现影子先跑了。",
            "set": "bedroom",
            "place": {"xiaoming": [0, 0.5, 0]},
            "do": [
                {"who": "xiaoming", "do": "face", "face": "terror", "at": 0},
                {"who": "xiaoming", "do": "fall", "face": "scream", "at": 0.8},
            ],
            "life": [0, 0],
        },
    ],
}


class FakeLLMClient:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []
        self.model = "mock-deepseek"
        self.base_url = "https://mock.local/v1"
        self.max_retries = 3

    def complete_json(self, messages, temperature=None):
        self.calls.append(list(messages))
        return self.responses.pop(0)


class TestGenerateStory(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = load_engine_catalog(ROOT)

    def test_catalog_loaded(self):
        self.assertGreaterEqual(len(self.catalog["avatars"]), 33)
        self.assertIn("school_hall_night", self.catalog["sets"])
        self.assertIn("dining_room", self.catalog["sets"])
        self.assertIn("controller", self.catalog["hand_props"])
        self.assertIn("terror", self.catalog["faces"])

    def test_extract_json_variants(self):
        raw = json.dumps(VALID_PLAN, ensure_ascii=False)
        self.assertEqual(extract_json(raw)["cast"]["xiaoming"], "red")

        fenced = f"```json\n{raw}\n```"
        self.assertEqual(len(extract_json(fenced)["beats"]), 3)

        with_think = f"<think>先设计一个规则怪谈开场\n{{not json}}</think>\n说明文字：\n{raw}\n完毕。"
        self.assertEqual(extract_json(with_think)["beats"][0]["text"], "深夜便利店禁止回头看。")

    def test_validate_valid_plan(self):
        normalized, errors, _ = validate_and_normalize_plan(VALID_PLAN, self.catalog)
        self.assertEqual(errors, [])
        self.assertEqual(normalized["cast"]["xiaoming"], "red")

    def test_validate_invalid_plan_reports_all_errors(self):
        bad = {
            "cast": {"hero": "nonexistent_avatar"},
            "beats": [
                {
                    "text": "站着不动。",
                    "set": "mars_base",
                    "place": {"hero": [0, 0, 0]},
                    "do": [
                        {"who": "hero", "do": "teleport", "at": 0},
                        {"who": "hero", "do": "face", "face": "laser_eyes", "at": 0.2},
                    ],
                }
            ],
        }
        _, errors, _ = validate_and_normalize_plan(bad, self.catalog)
        joined = "\n".join(errors)
        self.assertIn("nonexistent_avatar", joined)
        self.assertIn("mars_base", joined)
        self.assertIn("teleport", joined)
        self.assertIn("laser_eyes", joined)
        self.assertIn("Hook", joined)

    def test_generate_story_retries_and_writes_utf8(self):
        bad_resp = json.dumps(
            {
                "cast": {"xiaoming": "red"},
                "beats": [
                    {
                        "text": "测试失败重试。",
                        "set": "invalid_room",
                        "place": {"xiaoming": [0, 0, 0]},
                        "do": [{"who": "xiaoming", "do": "explode", "at": 0}],
                    }
                ],
            },
            ensure_ascii=False,
        )
        good_resp = "<think>修正所有错误</think>\n" + json.dumps(VALID_PLAN, ensure_ascii=False)
        fake_client = FakeLLMClient([bad_resp, good_resp])

        with tempfile.TemporaryDirectory() as tmp:
            res = generate_story(
                topic="深夜便利店守则",
                style="规则怪谈",
                duration=30,
                max_retries=3,
                client=fake_client,
                repo_root=ROOT,
                output_root=tmp,
                clip_name="conv_store_test",
                write_files=True,
                verbose=False,
            )
            self.assertEqual(len(fake_client.calls), 2)
            # Second call should include repair prompt referencing the errors
            repair_msg = fake_client.calls[1][-1]["content"]
            self.assertIn("invalid_room", repair_msg)
            self.assertIn("explode", repair_msg)

            # Check written files in UTF-8
            for key in ("plan_path", "script_path", "story_path"):
                self.assertTrue(os.path.isfile(res[key]), f"missing {key}")

            with open(res["plan_path"], encoding="utf-8") as f:
                saved_plan = json.load(f)
            self.assertEqual(len(saved_plan["beats"]), 3)
            self.assertEqual(saved_plan["beats"][0]["text"], "深夜便利店禁止回头看。")

            with open(res["script_path"], encoding="utf-8") as f:
                saved_script = f.read()
            self.assertIn("深夜便利店禁止回头看。", saved_script)
            self.assertIn("我低头才发现影子先跑了。", saved_script)


if __name__ == "__main__":
    unittest.main()
