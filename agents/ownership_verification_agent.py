"""Create safe prompts and keep ownership decisions in human review."""

import re


class OwnershipVerificationAgent:
    SAFE_QUESTION = (
        "Describe one specific feature of the item that is not shown in its public report. "
        "Do not include passwords, ID numbers, account details, or your home address."
    )
    _sensitive_terms = re.compile(
        r"\b(password|passcode|pin number|student id|passport|bank account|"
        r"credit card|social security|home address)\b",
        re.IGNORECASE,
    )

    def question_for(self, _found_item):
        """Return a generic prompt that does not reveal the hidden item details."""
        return self.SAFE_QUESTION

    def review_submission(self, answer):
        """Flag obviously sensitive answers; never approve ownership automatically."""
        if self._sensitive_terms.search(answer):
            return {
                "status": "pending",
                "review_note": "Check that the response does not contain sensitive information.",
            }
        if re.search(r"\b\d{8,}\b", answer):
            return {
                "status": "pending",
                "review_note": "Check the long number in the response before reviewing.",
            }
        return {"status": "pending", "review_note": "Ready for administrator review."}
