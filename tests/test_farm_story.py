import unittest

from tools.farm_story import measured_change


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
        self.assertIn("중간에 움직임이 줄었다가", measured_change(clip(10, 4, 14)))

    def test_start_heavy_clip_has_the_opposite_comparison(self):
        self.assertIn("처음에 움직임이 많다가", measured_change(clip(25, 18, 16)))

    def test_small_or_missing_differences_are_not_added_to_the_story(self):
        self.assertEqual(measured_change(clip(4, 3.9, 3.6)), "")
        sparse = clip(10, 4, 14)
        for frame in sparse["frames"][4:8]:
            frame["measured"] = False
        self.assertEqual(measured_change(sparse), "")


if __name__ == "__main__":
    unittest.main()
