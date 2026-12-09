"""Coordinate recovery after an administrator approves a claim."""


class RecoveryCoordinationAgent:
    def complete_handover(self, db, claim_id):
        claim = db.execute(
            """SELECT ownership_claims.*, found_items.status AS item_status,
                      found_items.title AS item_title, found_items.user_id AS finder_id
            FROM ownership_claims
            JOIN found_items ON found_items.id=ownership_claims.found_item_id
            WHERE ownership_claims.id=?""",
            (claim_id,),
        ).fetchone()
        if claim is None:
            raise ValueError("Ownership claim not found.")
        if claim["status"] != "approved":
            raise ValueError("An administrator must approve this claim before handover.")
        if claim["item_status"] == "returned":
            raise ValueError("This item has already been marked as returned.")

        db.execute(
            "UPDATE found_items SET status='returned' WHERE id=?",
            (claim["found_item_id"],),
        )
        db.execute(
            "UPDATE ownership_claims SET status='returned' WHERE id=?", (claim_id,)
        )
        other_claimants = db.execute(
            """SELECT claimant_user_id FROM ownership_claims
            WHERE found_item_id=? AND id!=? AND status IN ('pending', 'approved')""",
            (claim["found_item_id"], claim_id),
        ).fetchall()
        db.execute(
            """UPDATE ownership_claims SET status='closed'
            WHERE found_item_id=? AND id!=? AND status IN ('pending', 'approved')""",
            (claim["found_item_id"], claim_id),
        )
        db.execute(
            "UPDATE potential_matches SET status='resolved' WHERE found_item_id=?",
            (claim["found_item_id"],),
        )
        return {
            "item_title": claim["item_title"],
            "finder_id": claim["finder_id"],
            "claimant_id": claim["claimant_user_id"],
            "found_item_id": claim["found_item_id"],
            "closed_claimant_ids": [row["claimant_user_id"] for row in other_claimants],
        }
