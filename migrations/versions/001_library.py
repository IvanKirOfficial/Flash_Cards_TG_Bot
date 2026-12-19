"""Start with an empty library. A database belongs to one Telegram account."""

from alembic import op

revision = "001"
down_revision = None


def upgrade():
    for statement in (
        """CREATE TABLE profile (
            id INTEGER PRIMARY KEY CHECK(id=1), telegram_id INTEGER NOT NULL,
            current_deck INTEGER REFERENCES deck(id) ON DELETE SET NULL)""",
        """CREATE TABLE domain (
            id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL UNIQUE COLLATE NOCASE)""",
        """CREATE TABLE deck (
            id INTEGER PRIMARY KEY AUTOINCREMENT, domain_id INTEGER NOT NULL REFERENCES domain(id),
            name TEXT NOT NULL COLLATE NOCASE, UNIQUE(domain_id, name))""",
        """CREATE TABLE card (
            id INTEGER PRIMARY KEY AUTOINCREMENT, deck_id INTEGER NOT NULL REFERENCES deck(id),
            phrase TEXT NOT NULL, definition TEXT NOT NULL,
            difficulty INTEGER NOT NULL CHECK(difficulty BETWEEN 1 AND 5),
            example TEXT NOT NULL, tags TEXT NOT NULL, notes TEXT NOT NULL, link TEXT NOT NULL,
            media_type TEXT NOT NULL, file_id TEXT NOT NULL,
            archived BOOLEAN NOT NULL, created INTEGER NOT NULL,
            memory TEXT, due INTEGER NOT NULL, last_grade INTEGER)""",
        "CREATE INDEX card_deck ON card(deck_id, archived, due)",
        """CREATE TABLE review (
            id INTEGER PRIMARY KEY, card_id INTEGER REFERENCES card(id) ON DELETE SET NULL,
            grade INTEGER NOT NULL CHECK(grade BETWEEN 1 AND 4),
            reviewed INTEGER NOT NULL, seconds INTEGER NOT NULL)""",
        "CREATE INDEX review_card ON review(card_id, reviewed)",
        """CREATE TABLE preset (
            id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE COLLATE NOCASE,
            settings JSON NOT NULL)""",
    ):
        op.execute(statement)
