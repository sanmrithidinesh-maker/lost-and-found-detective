"""Coordinate report, matching, verification, notification, and recovery agents."""

import json

from agents.description_analysis_agent import DescriptionAnalysisAgent
from agents.image_analysis_agent import ImageAnalysisAgent
from agents.matching_agent import MatchingAgent
from agents.notification_agent import NotificationAgent
from agents.ownership_verification_agent import OwnershipVerificationAgent
from agents.recovery_coordination_agent import RecoveryCoordinationAgent


class WorkflowCoordinator:
    """Pass report data between small agents and log each workflow stage."""

    def __init__(self, upload_folder, vision_adapter=None):
        self.description_agent = DescriptionAnalysisAgent()
        self.image_agent = ImageAnalysisAgent(upload_folder, adapter=vision_adapter)
        self.matching_agent = MatchingAgent()
        self.verification_agent = OwnershipVerificationAgent()
        self.notification_agent = NotificationAgent()
        self.recovery_agent = RecoveryCoordinationAgent()

    def log_stage(self, db, stage, entity_type, entity_id, summary, details=None):
        """Write a demonstration log without answers, contacts, or image contents."""
        db.execute(
            """INSERT INTO workflow_logs
            (stage, entity_type, entity_id, summary, details_json)
            VALUES (?, ?, ?, ?, ?)""",
            (stage, entity_type, entity_id, summary, json.dumps(details or {})),
        )

    def _prepare_question(self, db, found_item):
        existing = db.execute(
            "SELECT id FROM verification_questions WHERE found_item_id=? LIMIT 1",
            (found_item["id"],),
        ).fetchone()
        if existing:
            return False
        question = self.verification_agent.question_for(found_item)
        db.execute(
            "INSERT INTO verification_questions (found_item_id, question_text) VALUES (?, ?)",
            (found_item["id"], question),
        )
        return True

    def prepare_found_item(self, db, found_item):
        """Ensure a found report has a safe prompt and log that workflow step."""
        created = self._prepare_question(db, found_item)
        self.log_stage(
            db, "verification_question", "found", found_item["id"],
            "A safe ownership prompt is ready for a future claimant.",
            {"created": created},
        )

    def process_report(self, db, report_type, item_id):
        """Analyse a new report, rank counterpart items, save pairs, and notify."""
        table = "lost_items" if report_type == "lost" else "found_items"
        item = db.execute(f"SELECT * FROM {table} WHERE id=?", (item_id,)).fetchone()
        if item is None:
            raise ValueError("The submitted report could not be found.")

        self.log_stage(db, "report_submitted", report_type, item_id, "Report accepted for processing.")
        if report_type == "found":
            self.prepare_found_item(db, item)
        description = self.description_agent.analyze(item)
        self.log_stage(
            db, "description_analysis", report_type, item_id,
            "Description clues extracted with local rules.",
            {"keyword_count": len(description["keywords"]), "colors": description["colors"]},
        )

        image_analysis = self.image_agent.analyze(item)
        self.log_stage(
            db, "image_analysis", report_type, item_id,
            "Image checked for availability; visual scoring is optional.",
            {"available": image_analysis["available"], "analyzed": image_analysis["analyzed"]},
        )

        image_scorer = self.image_agent.compare
        if report_type == "lost":
            candidates = db.execute(
                "SELECT * FROM found_items WHERE status != 'returned'"
            ).fetchall()
            ranked = self.matching_agent.rank(item, candidates, image_scorer=image_scorer)
            pairs = [(result, item, found) for result, found in ranked]
        else:
            lost_items = db.execute("SELECT * FROM lost_items WHERE status != 'returned'").fetchall()
            pairs = []
            for lost_item in lost_items:
                ranked = self.matching_agent.rank(
                    lost_item, [item], image_scorer=image_scorer
                )
                pairs.extend((result, lost_item, found) for result, found in ranked)
            pairs.sort(key=lambda row: row[0].score, reverse=True)

        persisted_pairs = []
        notification_count = 0
        for result, lost_item, found_item in pairs:
            self._prepare_question(db, found_item)
            cursor = db.execute(
                """INSERT OR IGNORE INTO potential_matches
                (lost_item_id, found_item_id, score) VALUES (?, ?, ?)""",
                (lost_item["id"], found_item["id"], result.score),
            )
            persisted_pairs.append({
                "lost_item_id": lost_item["id"],
                "found_item_id": found_item["id"],
                "score": result.score,
            })
            if cursor.rowcount:
                notification_count += self.notification_agent.notify(
                    db,
                    (lost_item["user_id"], found_item["user_id"]),
                    f"Possible item match: '{lost_item['title']}' and '{found_item['title']}' "
                    f"have {result.score}% clue similarity. Please review the matching dashboard.",
                )

        self.log_stage(
            db, "matching", report_type, item_id,
            f"Ranked {len(pairs)} potential match(es).",
            {"pairs": persisted_pairs},
        )
        self.log_stage(
            db, "verification_question", report_type, item_id,
            "Safe ownership prompts are available for found-item claims.",
            {"found_item_count": len({row[2]["id"] for row in pairs})},
        )
        self.notification_agent.notify(
            db, (item["user_id"],), f"Your {report_type} report '{item['title']}' has been processed."
        )
        self.log_stage(
            db, "notifications", report_type, item_id,
            f"Queued {notification_count} match notification(s) and a report update.",
            {"match_notification_count": notification_count},
        )
        return pairs

    def process_claim(self, db, claim_id):
        """Keep a submitted answer pending and send it to administrator review."""
        claim = db.execute(
            """SELECT ownership_claims.*, found_items.title AS item_title,
                      found_items.user_id AS finder_id
            FROM ownership_claims
            JOIN found_items ON found_items.id=ownership_claims.found_item_id
            WHERE ownership_claims.id=?""",
            (claim_id,),
        ).fetchone()
        if claim is None:
            raise ValueError("Ownership claim not found.")

        outcome = self.verification_agent.review_submission(claim["verification_answer"])
        db.execute(
            "UPDATE ownership_claims SET review_note=? WHERE id=?",
            (outcome["review_note"], claim_id),
        )
        self.log_stage(
            db, "ownership_verification", "claim", claim_id,
            "Claim response received; administrator review is required.",
            {"review_note": outcome["review_note"], "status": outcome["status"]},
        )
        self.log_stage(
            db, "administrator_review", "claim", claim_id,
            "Claim queued for administrator decision.",
        )
        self.notification_agent.notify(
            db,
            (claim["claimant_user_id"], claim["finder_id"]),
            f"An ownership claim for '{claim['item_title']}' is awaiting administrator review.",
        )

    def review_claim(self, db, claim_id, decision):
        """Save an administrator decision; only approved claims can be handed over."""
        if decision not in {"pending", "approved", "declined"}:
            raise ValueError("Choose pending, approved, or declined.")
        claim = db.execute(
            """SELECT ownership_claims.*, found_items.title AS item_title,
                      found_items.user_id AS finder_id
            FROM ownership_claims
            JOIN found_items ON found_items.id=ownership_claims.found_item_id
            WHERE ownership_claims.id=?""",
            (claim_id,),
        ).fetchone()
        if claim is None:
            raise ValueError("Ownership claim not found.")
        if claim["status"] in {"returned", "closed"}:
            raise ValueError("A returned or closed claim cannot be changed.")

        db.execute(
            "UPDATE ownership_claims SET status=? WHERE id=?", (decision, claim_id)
        )
        stage = "claim_approved" if decision == "approved" else "claim_declined" if decision == "declined" else "claim_review_updated"
        self.log_stage(
            db, "administrator_review", "claim", claim_id,
            f"Administrator set claim status to {decision}.", {"decision": decision},
        )
        if decision == "approved":
            self.log_stage(
                db, stage, "claim", claim_id,
                "Ownership claim approved; handover can now be coordinated.",
            )
        self.notification_agent.notify(
            db,
            (claim["claimant_user_id"], claim["finder_id"]),
            f"The ownership claim for '{claim['item_title']}' is {decision}.",
        )

    def coordinate_recovery(self, db, claim_id):
        """Complete the handover only after a recorded administrator approval."""
        result = self.recovery_agent.complete_handover(db, claim_id)
        self.log_stage(
            db, "recovery_completed", "claim", claim_id,
            "Administrator-confirmed handover recorded; found item marked returned.",
            {"found_item_id": result["found_item_id"]},
        )
        self.notification_agent.notify(
            db,
            (result["claimant_id"], result["finder_id"], *result["closed_claimant_ids"]),
            f"Recovery coordinated: '{result['item_title']}' has been marked returned.",
        )
        self.log_stage(
            db, "recovery_notifications", "claim", claim_id,
            "Recovery updates were queued for the claimant, finder, and other open claimants.",
            {"closed_claim_count": len(result["closed_claimant_ids"])},
        )
        return result
