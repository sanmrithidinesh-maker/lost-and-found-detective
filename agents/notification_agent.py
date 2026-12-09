"""Queue in-app notifications; an external delivery adapter can be added later."""


class NotificationAgent:
    def notify(self, db, user_ids, message):
        notified = set()
        for user_id in user_ids:
            if user_id is None or user_id in notified:
                continue
            db.execute(
                "INSERT INTO notifications (user_id, message) VALUES (?, ?)",
                (user_id, message),
            )
            notified.add(user_id)
        return len(notified)
