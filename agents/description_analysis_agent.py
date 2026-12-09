"""Extract useful report clues with local Python rules."""

from matcher import extract_colors


class DescriptionAnalysisAgent:
    """Identify words and colors that can help rank candidate reports."""

    def analyze(self, item):
        text = " ".join(
            str(item[field]) for field in ("title", "category", "description")
            if item[field]
        )
        words = sorted({word.casefold() for word in text.split() if len(word) > 2})
        return {
            "keywords": words[:30],
            "colors": sorted(extract_colors(item)),
            "category": item["category"],
        }
