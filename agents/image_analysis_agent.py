"""Image-analysis adapter point. The default mode does not call an AI service."""

from pathlib import Path


class ImageAnalysisAgent:
    """Report image availability and optionally delegate to an injected adapter.

    An adapter can implement ``analyze(path)`` and ``compare(left_path, right_path)``.
    Keep credentials and model-specific code inside that adapter, not Flask routes.
    """

    def __init__(self, upload_folder, adapter=None):
        self.upload_folder = Path(upload_folder)
        self.adapter = adapter

    def _path_for(self, item):
        filename = item["image_filename"]
        if not filename or Path(filename).name != filename:
            return None
        path = self.upload_folder / filename
        return path if path.is_file() else None

    def analyze(self, item):
        path = self._path_for(item)
        if path is None:
            return {"available": False, "analyzed": False, "signals": []}
        if self.adapter is None:
            return {
                "available": True,
                "analyzed": False,
                "signals": [],
                "note": "Image saved; no vision model is configured.",
            }
        try:
            signals = self.adapter.analyze(path)
        except Exception:
            return {"available": True, "analyzed": False, "signals": []}
        return {"available": True, "analyzed": True, "signals": signals or []}

    def compare(self, left_item, right_item):
        """Return optional 0–1 visual similarity, or None in local-only mode."""
        if self.adapter is None or not hasattr(self.adapter, "compare"):
            return None
        left_path, right_path = self._path_for(left_item), self._path_for(right_item)
        if left_path is None or right_path is None:
            return None
        try:
            score = self.adapter.compare(left_path, right_path)
            if score is None:
                return None
            return max(0.0, min(1.0, float(score)))
        except Exception:
            return None
