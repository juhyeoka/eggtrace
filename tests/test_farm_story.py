import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from tools.farm_story import GPT_MODEL, generate_story, measured_change, story_prompt_version


def clip(early, middle, late):
    return {
        "duration": 12,
        "frames": [
            {"t": index, "motionPercent": motion}
            for index, motion in enumerate([early] * 4 + [middle] * 4 + [late] * 4)
        ],
    }


class FarmStoryTests(unittest.TestCase):
    def test_large_drop_and_rebound_are_described_in_order(self):
        self.assertIn("잠잠해졌다가 끝날 무렵 다시 분주", measured_change(clip(10, 4, 14)))

    def test_start_heavy_clip_has_the_opposite_comparison(self):
        self.assertIn("끝날 무렵엔 한결 잠잠", measured_change(clip(25, 18, 16)))
        self.assertIn("끝날 무렵에 닭들이 더 많이", measured_change(clip(16, 18, 25)))

    def test_small_or_missing_differences_are_not_added_to_the_story(self):
        self.assertEqual(measured_change(clip(4, 3.9, 3.6)), "")
        sparse = clip(10, 4, 14)
        for frame in sparse["frames"][4:8]:
            frame["measured"] = False
        self.assertEqual(measured_change(sparse), "")

    def test_codex_profile_uses_the_checked_story_and_keeps_the_recorded_change(self):
        story = {
            "heading": "긴 발판 위에 있는 닭들",
            "body": "갈색 닭들이 화면 왼쪽의 긴 발판에 서 있어요. 바닥에 있는 갈색 닭들 사이로 흰 닭도 보여요.",
            "watch_for": "버튼을 누르고 화면 가운데에 있는 흰 닭을 봐요.",
        }
        analysis = clip(10, 4, 14)
        analysis["summary"] = {"peakTime": 8.5, "averageMotionPercent": 9, "activeZoneLabel": "중앙"}
        with TemporaryDirectory() as directory:
            profile = Path(directory) / "runtime.json"
            profile.write_text("{}", encoding="utf-8")
            local_version = story_prompt_version(profile)
            profile.write_text(json.dumps({"provider": "codex", "codex": "/example/codex"}), encoding="utf-8")
            self.assertNotEqual(story_prompt_version(profile), local_version)
            with (
                patch("tools.farm_story.sample_frames", return_value=["frame"] * 5) as sample,
                patch("tools.farm_story.local_model") as local,
                patch("tools.farm_story.codex_chat", side_effect=[story, {"issue": ""}]) as codex,
            ):
                result = generate_story(Path("farm.mp4"), analysis, profile)
            sample.assert_called_once_with(Path("farm.mp4"), 12, 8.5, include_peak_context=True)
            local.assert_not_called()
            self.assertEqual(codex.call_count, 2)
            self.assertEqual(codex.call_args.args[:2], ("/example/codex", GPT_MODEL))
            self.assertEqual(result["model"], GPT_MODEL)
            self.assertEqual(result["body"], f"{story['body']} {measured_change(analysis)}")


if __name__ == "__main__":
    unittest.main()
