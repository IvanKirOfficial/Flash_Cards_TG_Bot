from pathlib import Path
from time import time

from alembic import command
from alembic.config import Config
from sqlalchemy import JSON, ForeignKey, create_engine, event
from sqlalchemy.engine import URL
from sqlalchemy.orm import (
    DeclarativeBase,
    Mapped,
    mapped_column,
    relationship,
    sessionmaker,
)


class Base(DeclarativeBase):
    pass


class Profile(Base):
    __tablename__ = "profile"
    id: Mapped[int] = mapped_column(primary_key=True, default=1)
    telegram_id: Mapped[int]
    current_deck: Mapped[int | None] = mapped_column(ForeignKey("deck.id"))


class Domain(Base):
    __tablename__ = "domain"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str]


class Deck(Base):
    __tablename__ = "deck"
    id: Mapped[int] = mapped_column(primary_key=True)
    domain_id: Mapped[int] = mapped_column(ForeignKey("domain.id"))
    domain: Mapped[Domain] = relationship(lazy="joined")
    name: Mapped[str]

    @property
    def path(self):
        return f"{self.domain.name}  ›  {self.name}"


class Card(Base):
    __tablename__ = "card"
    id: Mapped[int] = mapped_column(primary_key=True)
    deck_id: Mapped[int] = mapped_column(ForeignKey("deck.id"))
    deck: Mapped[Deck] = relationship(lazy="joined")
    phrase: Mapped[str]
    definition: Mapped[str]
    difficulty: Mapped[int] = mapped_column(default=3)
    example: Mapped[str] = mapped_column(default="")
    tags: Mapped[str] = mapped_column(default="")
    notes: Mapped[str] = mapped_column(default="")
    link: Mapped[str] = mapped_column(default="")
    media_type: Mapped[str] = mapped_column(default="")
    file_id: Mapped[str] = mapped_column(default="")
    archived: Mapped[bool] = mapped_column(default=False)
    created: Mapped[int] = mapped_column(default=lambda: int(time()))
    memory: Mapped[str | None]
    due: Mapped[int] = mapped_column(default=0)
    last_grade: Mapped[int | None]


class Review(Base):
    __tablename__ = "review"
    id: Mapped[int] = mapped_column(primary_key=True)
    card_id: Mapped[int | None] = mapped_column(ForeignKey("card.id"))
    grade: Mapped[int]
    reviewed: Mapped[int]
    seconds: Mapped[int]


class Preset(Base):
    __tablename__ = "preset"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str]
    settings: Mapped[dict] = mapped_column(JSON)


def connect(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(URL.create("sqlite", database=str(path)))

    @event.listens_for(engine, "connect")
    def enable_constraints(connection, _):
        connection.execute("PRAGMA foreign_keys=ON")

    cfg = Config()
    cfg.set_main_option(
        "script_location",
        str(Path(__file__).resolve().parents[1] / "migrations").replace("%", "%%"),
    )
    with engine.begin() as conn:
        cfg.attributes["connection"] = conn
        command.upgrade(cfg, "head")
    return sessionmaker(engine, expire_on_commit=False)
