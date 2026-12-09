"""Small unit tests for the local matching engine. Uses Python's standard library."""

import json
from pathlib import Path
import unittest

from matcher import explain_match, rank_candidates


SAMPLE_PATH = Path(__file__).parents[1] / "sample_data" / "matching_cases.json"


class MatchingEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sample = json.loads(SAMPLE_PATH.read_text(encoding="utf-8"))
        cls.lost_item = cls.sample["lost_item"]
        cls.found_items = cls.sample["found_items"]

    def test_candidates_are_ranked_and_close_item_is_first(self):
        ranked = rank_candidates(self.lost_item, self.found_items)
        self.assertGreaterEqual(len(ranked), 2)
        self.assertEqual(ranked[0][1]["sample_id"], self.sample["expected_top_match"])
        scores = [result.score for result, _item in ranked]
        self.assertEqual(scores, sorted(scores, reverse=True))

    def test_explanation_names_the_overlapping_clues(self):
        result = explain_match(self.lost_item, self.found_items[0])
        explanation = " ".join(result.reasons).casefold()
        self.assertIn("category", explanation)
        self.assertIn("blue", explanation)
        self.assertIn("locations", explanation)
        self.assertGreaterEqual(result.score, 70)

    def test_wrong_color_lowers_the_score(self):
        wrong_color = dict(self.found_items[0])
        wrong_color["title"] = "Red backpack"
        wrong_color["description"] = "Red hiking bag with yellow triangle patch and front pockets"
        correct_score = explain_match(self.lost_item, self.found_items[0]).score
        wrong_color_score = explain_match(self.lost_item, wrong_color).score
        self.assertLess(wrong_color_score, correct_score)

    def test_missing_color_does_not_count_as_a_conflict(self):
        lost_without_color = dict(self.lost_item)
        found_without_color = dict(self.found_items[0])
        lost_without_color["title"] = "Hiking backpack"
        lost_without_color["description"] = "Hiking backpack with a triangle patch and front pockets"
        found_without_color["title"] = "Backpack"
        found_without_color["description"] = "Hiking bag with triangle patch and front pockets"
        result = explain_match(lost_without_color, found_without_color)
        self.assertIsNone(result.components["color"]["similarity"])
        self.assertGreaterEqual(result.score, 80)

    def test_image_model_can_be_injected_later(self):
        result = explain_match(
            self.lost_item,
            self.found_items[0],
            image_scorer=lambda _lost, _found: 0.9,
        )
        self.assertEqual(result.components["image"]["similarity"], 90)
        self.assertTrue(any("image model" in reason for reason in result.reasons))

    def test_unrelated_candidate_is_filtered_from_ranked_results(self):
        ranked = rank_candidates(self.lost_item, [self.found_items[2]])
        self.assertEqual(ranked, [])


if __name__ == "__main__":
    unittest.main()
