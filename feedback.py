"""Saves whether customers found an answer helpful."""

from datetime import datetime, timezone

# Kept apart from the store's tables, so older databases get it without a rebuild.
TABLE = """
CREATE TABLE IF NOT EXISTS feedback (
    id TEXT PRIMARY KEY,
    question TEXT NOT NULL,
    answer TEXT NOT NULL,
    helpful INTEGER NOT NULL,
    created_at TEXT NOT NULL
)
"""


class Feedback:
    def __init__(self, store):
        self.store = store
        with store.connect() as db:
            db.execute(TABLE)

    def save(self, answer_id, question, answer, helpful):
        """Save a rating. Rating the same answer again changes the first rating."""
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with self.store.connect() as db:
            db.execute(
                "INSERT INTO feedback (id, question, answer, helpful, created_at) "
                "VALUES (?, ?, ?, ?, ?) "
                "ON CONFLICT (id) DO UPDATE SET helpful = excluded.helpful",
                (answer_id, question, answer, int(helpful), now),
            )

    def remove(self, answer_id):
        with self.store.connect() as db:
            db.execute("DELETE FROM feedback WHERE id = ?", (answer_id,))

    def all(self):
        with self.store.connect() as db:
            rows = db.execute("SELECT * FROM feedback ORDER BY created_at DESC")
            return [dict(row) for row in rows.fetchall()]
