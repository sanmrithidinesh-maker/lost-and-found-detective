"""Compare lost and found reports and return an explainable ranking."""

from matcher import rank_candidates


class MatchingAgent:
    def __init__(self, minimum_score=20, result_limit=5):
        self.minimum_score = minimum_score
        self.result_limit = result_limit

    def rank(self, lost_item, found_items, image_scorer=None):
        return rank_candidates(
            lost_item,
            found_items,
            min_score=self.minimum_score,
            limit=self.result_limit,
            image_scorer=image_scorer,
        )
