from datetime import datetime, timedelta
from time import time

import fsrs
from sqlalchemy import func, select

from .database import Card, Deck, Domain, Review
from .transfer import LIMITS, clean
from .views import HOME, LIBRARY, Screen, attachment, date_label, extras, short


class Library:
    def library(self, page=0):
        names = self.db.execute(
            select(Domain, func.count(Deck.id))
            .outerjoin(Deck)
            .group_by(Domain.id)
            .order_by(Domain.name)
        ).all()
        screen = Screen(
            "📚 Library\nChoose a domain or create your own."
            if names
            else "📚 Your library is empty\n\nCreate a domain, then add a deck inside it. You choose all the names."
        )
        screen.page(
            [(f"{d.name} · {n} decks", f"domain:{d.id}") for d, n in names],
            page,
            "library",
        )
        return (
            screen.add(("＋ New domain", "newdomain"))
            .add(("Search", "search"), ("Archive", "archive"))
            .add(HOME)
        )

    def domain_view(self, id, page=0):
        domain = self.db.get(Domain, id)
        decks = self.db.execute(
            select(Deck, func.count(Card.id))
            .outerjoin(Card, (Card.deck_id == Deck.id) & ~Card.archived)
            .where(Deck.domain_id == id)
            .group_by(Deck.id)
            .order_by(Deck.name)
        ).all()
        s = Screen(
            f"📂 {domain.name}\n{len(decks)} decks · {sum(n for _, n in decks)} active cards"
        )
        s.page(
            [
                (
                    f"{'✓ ' if d.id == self.profile.current_deck else ''}{d.name} · {n}",
                    f"deck:{d.id}",
                )
                for d, n in decks
            ],
            page,
            f"domain:{id}",
        )
        s.add(("＋ New deck", f"newdeck:{id}"))
        if decks:
            s.add(("Study this domain", f"scope:{id}"))
        s.add(("Rename", f"rename:domain:{id}"))
        if not decks:
            s.add(("Delete empty domain", f"remove:domain:{id}"))
        return s.add(LIBRARY, HOME)

    def deck_view(self, id, page=0):
        deck = self.db.get(Deck, id)
        self.profile.current_deck = id
        cards = self.db.scalars(
            select(Card).where(Card.deck_id == id, ~Card.archived).order_by(Card.id)
        ).all()
        s = Screen(f"📖 {deck.path}\nCurrent deck · {len(cards)} active cards")
        s.add(("＋ Add card", "add"), ("Study deck", f"only:{id}"))
        self.card_list(s, cards, page, f"deck:{id}")
        s.add(("Rename", f"rename:deck:{id}"), ("Archive", "archive"))
        if not self.db.scalar(select(Card.id).where(Card.deck_id == id)):
            s.add(("Delete empty deck", f"remove:deck:{id}"))
        return s.add(("‹ Domain", f"domain:{deck.domain_id}"), HOME)

    def card_list(self, s, cards, page, target):
        self.origin = f"{target}:{page}"
        return s.page(
            [
                (
                    f"{'📦 ' if c.archived else ''}{c.difficulty}/5 · {c.phrase}",
                    f"card:{c.id}",
                )
                for c in cards
            ],
            page,
            target,
        )

    def find_cards(self, archive, page):
        cards = self.db.scalars(select(Card).order_by(Card.id.desc())).all()
        if archive:
            cards = [c for c in cards if c.archived]
        else:
            cards = [
                c
                for c in cards
                if self.query.casefold()
                in f"{c.deck.path} {c.phrase} {c.definition} {c.tags} {c.notes} {c.example}".casefold()
            ]
        title = "📦 Archive" if archive else f"Results for “{short(self.query)}”"
        s = Screen(f"{title} · {len(cards)} cards")
        self.card_list(s, cards, page, "archive" if archive else "results")
        return s.add(("Search again", "search")).add(LIBRARY, HOME)

    def show_card(self, id):
        c = self.db.get(Card, id)
        n, miss, last = self.db.execute(
            select(
                func.count(),
                func.count().filter(Review.grade == 1),
                func.max(Review.reviewed),
            ).where(Review.card_id == id)
        ).one()
        memory = fsrs.Card.from_json(c.memory).difficulty if c.memory else None
        label = f"{memory:.1f}/10" if memory else "Unrated"
        text = (
            f"{'📦 Archived' if c.archived else '📝 Card'} #{id} · {c.deck.path}\n"
            f"Difficulty {c.difficulty}/5 · FSRS {label}\n\n{c.phrase}\n\n{c.definition}{extras(c)}"
            f"\n\n{n} reviews · {miss} forgotten\nLast · {date_label(last)}\nDue · {date_label(c.due)}"
        )
        s = Screen(text)
        if c.file_id:
            s.add(*attachment(c))
        return s.add(
            ("Edit", f"edit:{id}"),
            ("Restore" if c.archived else "Archive", f"toggle:{id}"),
            ("Delete", f"remove:card:{id}"),
        ).add(("‹ List", self.origin), ("＋ Add", "add"), HOME)

    def edit_card(self, id):
        s = Screen(f"Edit card #{id}\nChoose the field to change.")
        fields = [*LIMITS, "difficulty", "media"]
        for i in range(0, len(fields), 2):
            s.add(*[(k.title(), f"field:{id}:{k}") for k in fields[i : i + 2]])
        return s.add(("Move to deck", f"move:{id}"), ("‹ Card", f"card:{id}"))

    def named(self, kind, name, parent=None, id=None):
        name = clean("name", name)
        model = {"deck": Deck, "domain": Domain}[kind]
        stmt = select(model)
        if id:
            obj = self.db.get(model, id)
            if kind == "deck":
                parent = obj.domain_id
        if kind == "deck":
            stmt = stmt.where(Deck.domain_id == parent)
        if any(
            o.id != id and o.name.casefold() == name.casefold() for o in self.db.scalars(stmt)
        ):
            raise ValueError(f"A {kind} with this name already exists.")
        if not id:
            obj = model()
            if kind == "deck":
                obj.domain_id = parent
            self.db.add(obj)
        obj.name = name
        self.db.flush()
        return self.deck_view(obj.id) if kind == "deck" else self.domain_view(obj.id)

    def add_card(self, quick=""):
        if not self.profile.current_deck:
            return self.library()
        self.draft = {}
        if quick:
            parts = quick.split("|")
            if len(parts) not in (2, 3):
                raise ValueError("Use /add phrase | definition | 3")
            self.draft = {
                "phrase": clean("phrase", parts[0]),
                "definition": clean("definition", parts[1]),
                "difficulty": clean("difficulty", parts[2] if len(parts) > 2 else "3"),
            }
            return self.save_card()
        return self.ask("phrase", f"＋ {self.current.path}\n\nSend a phrase, term or question.")

    def save_card(self):
        card = Card(deck_id=self.profile.current_deck, **self.draft)
        self.db.add(card)
        self.db.flush()
        self.draft = {}
        self.origin = f"deck:{card.deck_id}"
        s = self.show_card(card.id)
        s.text = "✓ Saved · Use Edit to add examples, links or media.\n\n" + s.text
        return s

    def statistics(self, scope=None, id=None, page=0):
        statement = select(Review)
        cards = select(Card).where(~Card.archived)
        title = "All domains"
        if scope:
            if scope == "domain":
                title = self.db.get(Domain, id).name
                clause = Card.deck_id.in_(select(Deck.id).where(Deck.domain_id == id))
            else:
                title = self.db.get(Deck, id).path
                clause = Card.deck_id == id
            statement = statement.join(Card).where(clause)
            cards = cards.where(clause)
        active = self.db.scalars(cards).all()
        reviews = self.db.scalars(statement).all()
        now = time()
        today = datetime.now().date()
        dates = [datetime.fromtimestamp(r.reviewed).date() for r in reviews]
        days = set(dates)
        day = today if today in days else today - timedelta(days=1)
        streak = 0
        while day in days:
            streak += 1
            day -= timedelta(days=1)
        total = len(reviews)
        recall = round(100 * sum(r.grade > 1 for r in reviews) / total) if total else 0
        misses = {}
        for r in reviews:
            if r.grade == 1:
                misses[r.card_id] = misses.get(r.card_id, 0) + 1
        worst = sorted((c for c in active if c.id in misses), key=lambda c: -misses[c.id])[:3]
        due = sum(c.due <= now for c in active)
        upcoming = sum(now < c.due <= now + 86400 for c in active)
        mastered = sum(c.due > now + 21 * 86400 for c in active)
        s = Screen(
            f"📊 {title}\n\n{len(active)} active · {due} due now · {upcoming} in next 24 h"
            f"\n{mastered} scheduled over 21 days out\n\n{total} reviews · {recall}% recalled"
            f"\n{dates.count(today)} today · {sum(d >= today - timedelta(days=6) for d in dates)} in 7 days"
            f"\n🔥 {streak} day streak · {sum(r.seconds for r in reviews) // 60} min study time"
        )
        if worst:
            s.text += "\n\nMost forgotten\n" + "\n".join(
                f"{misses[c.id]}×  {short(c.phrase)}" for c in worst
            )
        if not scope:
            s.page(
                [(d.name, f"stats:domain:{d.id}") for d in self.db.scalars(select(Domain))],
                page,
                "stats",
            )
        elif scope == "domain":
            s.page(
                [
                    (d.name, f"stats:deck:{d.id}")
                    for d in self.db.scalars(select(Deck).where(Deck.domain_id == id))
                ],
                page,
                f"stats:domain:{id}",
            )
        if scope:
            s.add(("All statistics", "stats"))
        return s.add(HOME)
