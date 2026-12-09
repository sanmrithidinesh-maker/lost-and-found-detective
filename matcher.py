"""Local, explainable lost/found matching with an optional image-scoring hook.

The returned score is a weighted clue-similarity estimate. It is not a probability
and never proves ownership. A future vision model can be supplied as ``image_scorer``
without changing Flask routes or the text and metadata scoring functions.
"""

from dataclasses import dataclass
from datetime import datetime
import re


_STOP_WORDS = {
    "a", "an", "and", "at", "by", "for", "from", "in", "near", "of",
    "on", "the", "to", "with", "item", "lost", "found",
}
_WEIGHTS = {
    "name": 25,
    "category": 20,
    "description": 20,
    "color": 10,
    "location": 15,
    "date": 10,
    "image": 15,
}

_COLOR_ALIASES = {
    "black": {"black", "jet black"},
    "white": {"white", "cream", "ivory"},
    "gray": {"gray", "grey", "silver", "charcoal"},
    "blue": {"blue", "navy", "teal", "turquoise", "aqua", "cyan"},
    "green": {"green", "olive", "lime", "emerald"},
    "red": {"red", "maroon", "burgundy", "crimson"},
    "pink": {"pink", "magenta", "coral"},
    "purple": {"purple", "violet", "lavender"},
    "brown": {"brown", "tan", "beige", "khaki", "copper"},
    "orange": {"orange", "amber"},
    "yellow": {"yellow", "gold", "golden"},
}
_COLOR_LOOKUP = {
    alias: color for color, aliases in _COLOR_ALIASES.items() for alias in aliases
}


def _value(item, key, default=""):
    """Read from either a normal dict or a sqlite3.Row."""
    try:
        return item[key]
    except (KeyError, IndexError, TypeError):
        return default


@dataclass(frozen=True)
class MatchResult:
    """One ranked comparison with a score, label, reasons, and factor breakdown."""

    score: int
    confidence_label: str
    reasons: tuple[str, ...]
    components: dict


def _words(text):
    words = re.findall(r"[a-z0-9]+", str(text or "").casefold())
    return {word for word in words if len(word) > 1 and word not in _STOP_WORDS}


def _similarity(left, right):
    left_words, right_words = _words(left), _words(right)
    if not left_words or not right_words:
        return None
    return len(left_words & right_words) / len(left_words | right_words)


def _category_similarity(lost_item, found_item):
    left = str(_value(lost_item, "category")).strip().casefold()
    right = str(_value(found_item, "category")).strip().casefold()
    if not left or not right:
        return None
    return 1.0 if left == right else 0.0


def extract_colors(item):
    """Find normalized color names across item name and description."""
    text = " ".join(str(_value(item, field)) for field in ("title", "description")).casefold()
    found = set()
    for alias, canonical in sorted(_COLOR_LOOKUP.items(), key=lambda pair: -len(pair[0])):
        if re.search(rf"\b{re.escape(alias)}\b", text):
            found.add(canonical)
    return found


def _color_similarity(lost_item, found_item):
    lost_colors, found_colors = extract_colors(lost_item), extract_colors(found_item)
    if not lost_colors or not found_colors:
        return None
    return 1.0 if lost_colors & found_colors else 0.0


def _date_similarity(lost_item, found_item):
    try:
        lost_date = datetime.fromisoformat(lost_item["event_time"])
        found_date = datetime.fromisoformat(found_item["event_time"])
        hours_apart = abs((lost_date - found_date).total_seconds()) / 3600
    except (KeyError, TypeError, ValueError):
        return None
    # The date clue fades to zero after a week.
    return max(0.0, 1.0 - hours_apart / (24 * 7))


def _location_similarity(lost_item, found_item):
    similarity = _similarity(
        _value(lost_item, "location"), _value(found_item, "location")
    )
    if similarity is not None:
        return similarity
    left = str(_value(lost_item, "location")).strip().casefold()
    right = str(_value(found_item, "location")).strip().casefold()
    if left and right:
        return 1.0 if left == right else 0.0
    return None


def _confidence_label(score):
    if score >= 80:
        return "Strong clue overlap"
    if score >= 60:
        return "Good clue overlap"
    if score >= 40:
        return "Some clue overlap"
    return "Low clue overlap"


def explain_match(lost_item, found_item, image_scorer=None):
    """Compare two report mappings and explain the weighted 0–100 score.

    ``image_scorer`` is an optional callable accepting the two report mappings and
    returning a similarity value from 0 to 1. No image model or paid API is used by
    default. Image weight is included only when the hook returns a value.
    """
    factors = {
        "name": _similarity(_value(lost_item, "title"), _value(found_item, "title")),
        "category": _category_similarity(lost_item, found_item),
        "description": _similarity(
            _value(lost_item, "description"), _value(found_item, "description")
        ),
        "color": _color_similarity(lost_item, found_item),
        "location": _location_similarity(lost_item, found_item),
        "date": _date_similarity(lost_item, found_item),
    }
    if image_scorer is not None:
        image_value = image_scorer(lost_item, found_item)
        factors["image"] = (
            max(0.0, min(1.0, float(image_value))) if image_value is not None else None
        )

    applicable_weight = sum(_WEIGHTS[key] for key, value in factors.items() if value is not None)
    weighted_points = sum(
        _WEIGHTS[key] * value for key, value in factors.items() if value is not None
    )
    score = round(100 * weighted_points / applicable_weight) if applicable_weight else 0

    components = {
        key: {
            "similarity": round(value * 100) if value is not None else None,
            "weight": _WEIGHTS[key],
        }
        for key, value in factors.items()
    }
    reasons = []
    if factors["name"] is not None and factors["name"] >= 0.25:
        reasons.append("The item names share descriptive words.")
    if factors["category"] == 1.0:
        reasons.append(f"Both reports use the {_value(lost_item, 'category')} category.")
    if factors["description"] is not None and factors["description"] >= 0.2:
        reasons.append("The descriptions contain some of the same details.")
    shared_colors = extract_colors(lost_item) & extract_colors(found_item)
    if shared_colors:
        reasons.append("Both descriptions mention " + ", ".join(sorted(shared_colors)) + ".")
    if factors["location"] is not None and factors["location"] >= 0.2:
        reasons.append("The reported locations have words in common.")
    if factors["date"] is not None and factors["date"] >= 0.5:
        reasons.append("The reported times are within about 3½ days.")
    if factors.get("image") is not None and factors["image"] >= 0.5:
        reasons.append("The optional image model found visual similarities.")
    if not reasons:
        reasons.append("Only a small amount of report information overlaps.")

    return MatchResult(
        score=score,
        confidence_label=_confidence_label(score),
        reasons=tuple(reasons),
        components=components,
    )


def score_pair(lost_item, found_item):
    """Compatibility helper returning only the heuristic similarity score."""
    return explain_match(lost_item, found_item).score


def rank_candidates(lost_item, found_items, min_score=20, limit=5, image_scorer=None):
    """Rank found-item mappings by descending clue similarity."""
    ranked = [
        (explain_match(lost_item, found_item, image_scorer), found_item)
        for found_item in found_items
    ]
    ranked = [pair for pair in ranked if pair[0].score >= min_score]
    return sorted(ranked, key=lambda pair: pair[0].score, reverse=True)[:limit]


def find_matches(db, lost_item_id, limit=5, image_scorer=None):
    """Load one lost report and return its ranked potential found matches."""
    lost_item = db.execute(
        "SELECT * FROM lost_items WHERE id=?", (lost_item_id,)
    ).fetchone()
    if lost_item is None:
        return []
    found_items = db.execute(
        "SELECT * FROM found_items WHERE status != 'returned'"
    ).fetchall()
    return rank_candidates(lost_item, found_items, limit=limit, image_scorer=image_scorer)
