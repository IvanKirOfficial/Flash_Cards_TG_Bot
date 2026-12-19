"""Session selection, quiz generation and grading. No Telegram dependencies."""

import random
from dataclasses import dataclass, field
from datetime import UTC, datetime
from time import monotonic, time
from unicodedata import normalize

import fsrs
from sqlalchemy import select

from .database import Card, Deck, Review

MODES = ("Classic", "Multiple choice", "Written", "Mixed")
DIRECTIONS = ("Phrase → Definition", "Definition → Phrase", "Both ways")
FILTERS = ("All", "Due", "New", "Mistakes")
GRADES = ("Forgot", "Hard", "Good", "Easy")
scheduler = fsrs.Scheduler()


@dataclass
class Settings:
    domain: int | None = None
    decks: list[int] = field(default_factory=list)
    count: int = 20
    shuffle: bool = True
    timer: int = 0
    levels: list[int] = field(default_factory=lambda: list(range(1, 6)))
    mode: str = MODES[0]
    direction: str = DIRECTIONS[0]
    selection: str = FILTERS[0]
    archived: bool = False
    schedule: bool = True


def pool(settings):
    query = select(Card).join(Card.deck)
    if settings.decks:
        query = query.where(Card.deck_id.in_(settings.decks))
    elif settings.domain:
        query = query.where(Deck.domain_id == settings.domain)
    if not settings.archived:
        query = query.where(Card.archived.is_(False))
    return query


def eligible(settings):
    query = pool(settings).where(Card.difficulty.in_(settings.levels))
    match settings.selection:
        case "Due":
            query = query.where(Card.due <= int(time())).order_by(Card.due == 0, Card.due)
        case "New":
            query = query.where(Card.last_grade.is_(None))
        case "Mistakes":
            query = query.where(Card.last_grade == 1)
    return query.order_by(Card.id)


def select_ids(db, settings):
    ids = list(db.scalars(eligible(settings).with_only_columns(Card.id)))
    if settings.shuffle:
        random.shuffle(ids)
    return ids[: settings.count or None]


def canonical(value):
    return " ".join(normalize("NFC", value).casefold().split())


@dataclass
class Question:
    prompt: str
    answer: str
    mode: str
    reverse: bool
    choices: list[str] = field(default_factory=list)
    fallback: bool = False


def make_question(db, card, settings):
    mode = settings.mode
    if mode == "Mixed":
        mode = random.choice(MODES[:-1])
    reverse = settings.direction == DIRECTIONS[1] or (
        settings.direction == DIRECTIONS[2] and random.choice([True, False])
    )
    front, back = (Card.definition, Card.phrase) if reverse else (Card.phrase, Card.definition)
    q = Question(getattr(card, front.key), getattr(card, back.key), mode, reverse)
    if mode == "Multiple choice":
        pairs = db.execute(pool(settings).with_only_columns(front, back)).all()
        # Exclude every valid answer to this prompt, including alternate translations.
        valid = {canonical(b) for a, b in pairs if canonical(a) == canonical(q.prompt)}
        alternatives = {canonical(b): b for _, b in pairs if canonical(b) not in valid}
        if alternatives:
            q.choices = random.sample(
                list(alternatives.values()), min(3, len(alternatives))
            ) + [q.answer]
            random.shuffle(q.choices)
        if not q.choices or sum(map(len, q.choices)) + len(q.prompt) > 3300:
            q.choices.clear()
            q.mode, q.fallback = "Classic", True
    return q


@dataclass
class Run:
    settings: Settings
    ids: list[int]
    index: int = 0
    grades: list[int] = field(default_factory=list)
    mistakes: list[int] = field(default_factory=list)
    skipped: int = 0
    seconds: int = 0
    question: Question | None = None
    stage: str = "question"
    feedback: str = ""
    started: float = field(default_factory=monotonic)
    spent: float = 0

    @property
    def current(self):
        return self.ids[self.index]

    def elapsed(self):
        return self.spent + (monotonic() - self.started if self.stage == "question" else 0)

    def stop_clock(self, stage):
        self.spent = self.elapsed()
        self.stage = stage

    def begin(self, db):
        self.question = make_question(db, db.get(Card, self.current), self.settings)
        self.stage = "question"
        self.feedback = ""
        self.spent = 0
        self.started = monotonic()

    def grade(self, db, value):
        if self.stage not in ("question", "reveal"):
            raise ValueError("This question has already been graded.")
        card = db.get(Card, self.current)
        now = datetime.now(UTC)
        if self.settings.schedule:
            memory = (
                fsrs.Card.from_json(card.memory)
                if card.memory
                else fsrs.Card(card_id=card.id, due=now)
            )
            memory, _ = scheduler.review_card(memory, fsrs.Rating(value), review_datetime=now)
            card.memory = memory.to_json()
            card.due = int(memory.due.timestamp())
        card.last_grade = value
        self.stop_clock("graded")
        seconds = round(self.spent)
        db.add(
            Review(
                card_id=card.id,
                reviewed=int(now.timestamp()),
                grade=value,
                seconds=seconds,
            )
        )
        self.grades.append(value)
        self.seconds += seconds
        if value == 1:
            self.mistakes.append(card.id)
