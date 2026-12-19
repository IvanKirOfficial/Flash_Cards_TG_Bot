"""Single-owner conversation. The transport serializes updates and validates buttons."""

from dataclasses import asdict
from time import time

from sqlalchemy import func, select

from .database import Card, Deck, Domain, Preset, Profile
from .library import Library
from .trainer import Trainer
from .transfer import clean, export_data, import_records, parse
from .views import HOME, LEVELS, LIBRARY, STUDY, Screen


class App(Library, Trainer):
    def __init__(self):
        self.settings = None
        self.run = None
        self.pending = ""
        self.records = []
        self.origin = "library"
        self.query = ""
        self.draft = {}

    @property
    def current(self):
        return (
            self.db.get(Deck, self.profile.current_deck) if self.profile.current_deck else None
        )

    def home(self):
        self.pending = ""
        self.run = None
        self.records = []
        self.draft = {}
        self.settings = None
        total, due = self.db.execute(
            select(func.count(), func.count().filter(Card.due <= int(time()))).where(
                ~Card.archived
            )
        ).one()
        path = self.current.path if self.current else "Open Library to create or choose a deck."
        s = Screen(f"🧠 Flashcards\n{total} active cards · {due} due now\n\n{path}")
        if not self.db.scalar(select(Domain.id)):
            s.add(("＋ Create your first domain", "newdomain"))
        return (
            s.add(("▶ Study", "study"), ("📅 Due now", "daily"))
            .add(("＋ Add card", "add"), LIBRARY)
            .add(("Search", "search"), ("Statistics", "stats"))
            .add(("☆ Presets", "presets"), ("Help", "help"))
            .add(("Import", "import"), ("Export", "export"))
        )

    def ask(self, key, text, cancel="home"):
        self.pending = key
        return Screen(text).add(("Cancel", cancel))

    def handle(self, db, action="", message="", media=None, file=None):
        self.db = db
        self.profile = db.get(Profile, 1)
        if action:
            self.pending = ""
            return self.button(action)
        command, _, tail = message.partition(" ")
        cmd = command.split("@")[0].lower()
        if cmd in (
            "/start",
            "/cancel",
            "/help",
            "/add",
            "/library",
            "/study",
            "/stats",
            "/export",
            "/import",
            "/search",
        ):
            self.home()
            if cmd == "/add":
                return self.add_card(tail.strip())
            return self.button("home" if cmd in ("/start", "/cancel") else cmd[1:])
        if self.pending:
            return self.receive(message, media, file)
        if (
            self.run
            and self.run.stage == "question"
            and self.run.question.mode == "Written"
            and message.strip()
        ):
            return self.review_action("written", answer=message)
        if self.run and self.run.stage != "done":
            return self.question_view()
        return self.home()

    def button(self, target):
        action, *args = target.split(":")
        n = int(args[0]) if args and args[0].isdigit() else 0
        page = int(args[1]) if len(args) > 1 and args[1].isdigit() else 0
        match action:
            case "home":
                return self.home()
            case "help":
                return Screen(
                    "Getting started\n\n1. Open Library. Create a domain and a deck.\n2. Open a deck to make it current. Add a card, then Edit to attach media or a link.\n3. Choose Study to filter cards or select Due now for the whole library.\n\nQuick entry\n/add phrase | definition | 3\n\nUse /cancel to leave a prompt or stop a session. Graded answers are saved immediately."
                ).add(LIBRARY, HOME)
            case "library":
                return self.library(n)
            case "domain":
                return self.domain_view(n, page)
            case "deck":
                return self.deck_view(n, page)
            case "newdomain":
                return self.ask(
                    "newdomain",
                    "Name your new domain (up to 48 characters).",
                    "library",
                )
            case "newdeck":
                return self.ask(target, "Name your new deck.", f"domain:{n}")
            case "rename":
                return self.ask(target, "Send the new name.", f"{args[0]}:{page}")
            case "search":
                return self.ask(
                    "search",
                    "Search all decks by phrase, definition, notes, tags or example.",
                )
            case "archive" | "results":
                return self.find_cards(action == "archive", n)
            case "add":
                return self.add_card()
            case "level":
                self.draft["difficulty"] = n
                return self.save_card()
            case "card":
                return self.show_card(n)
            case "edit":
                return self.edit_card(n)
            case "field":
                key = args[1]
                instruction = (
                    "Send a photo, video, audio, voice note, animation or document."
                    if key == "media"
                    else f"Send a new {key}."
                )
                if key == "difficulty":
                    instruction += " Choose 1 (easiest) to 5 (hardest)."
                s = self.ask(target, instruction, f"edit:{n}")
                if key not in ("phrase", "definition", "difficulty"):
                    s.add(("Clear field", f"clear:{n}:{key}"))
                return s
            case "clear":
                c = self.db.get(Card, n)
                if args[1] == "media":
                    c.media_type = c.file_id = ""
                else:
                    setattr(c, args[1], "")
                return self.show_card(n)
            case "toggle":
                c = self.db.get(Card, n)
                c.archived = not c.archived
                return self.show_card(n)
            case "move":
                decks = self.db.scalars(select(Deck).order_by(Deck.domain_id, Deck.name))
                return (
                    Screen("Move this card to…")
                    .page([(d.path, f"to:{n}:{d.id}") for d in decks], page, f"move:{n}")
                    .add(("Cancel", f"card:{n}"))
                )
            case "to":
                c = self.db.get(Card, n)
                c.deck = self.db.get(Deck, page)
                self.origin = f"deck:{page}"
                return self.show_card(n)
            case "remove" | "delete":
                kind = args[0]
                obj = self.db.get(
                    {"domain": Domain, "deck": Deck, "card": Card, "preset": Preset}[kind],
                    page,
                )
                if action == "remove":
                    label = obj.phrase if kind == "card" else obj.name
                    return Screen(f"Permanently delete this {kind}?\n\n{label}").add(
                        ("Delete permanently", f"delete:{kind}:{page}"),
                        ("Cancel", f"{kind}:{page}"),
                    )
                self.db.delete(obj)
                self.db.flush()
                self.db.expire(self.profile)
                self.settings = None
                if kind == "card":
                    return self.button(self.origin)
                if kind == "preset":
                    return self.button("presets")
                return self.library()
            case "stats":
                if args and args[0] in ("domain", "deck"):
                    return self.statistics(args[0], page, int(args[2]) if len(args) > 2 else 0)
                return self.statistics(page=n)
            case "export":
                return (
                    Screen(
                        "Export your entire library, including archived cards and media references."
                    )
                    .add(("CSV", "download:csv"), ("Excel", "download:xlsx"))
                    .add(HOME)
                )
            case "download":
                kind = args[0]
                return Screen(
                    "Your card export is ready.",
                    [[HOME]],
                    file=(f"cards.{kind}", export_data(self.db, kind)),
                )
            case "import":
                return self.ask(
                    "upload",
                    "Send a UTF-8 CSV or XLSX file (up to 5 MB).\nRequired headers · phrase, definition\nInclude domain and deck or use your current deck. Export for a complete template.",
                )
            case "confirmimport":
                added, first = import_records(self.db, self.records, self.current)
                self.profile.current_deck = self.profile.current_deck or first
                skipped = len(self.records) - added
                self.records = []
                return Screen(f"✓ Imported {added} cards · {skipped} duplicates skipped.").add(
                    LIBRARY, HOME
                )
            case _:
                return self.training_action(action, args)

    def receive(self, text, media, file):
        key, *args = self.pending.split(":")
        if not text.strip() and key != "upload" and not (key == "field" and args[1] == "media"):
            raise ValueError("Send a text message.")
        match key:
            case "newdomain":
                view = self.named("domain", text)
            case "newdeck":
                view = self.named("deck", text, int(args[0]))
            case "rename":
                view = self.named(args[0], text, id=int(args[1]))
            case "phrase":
                self.draft["phrase"] = clean(key, text)
                return self.ask(
                    "definition",
                    "Send the definition or answer. Multiple lines are welcome.",
                )
            case "definition":
                self.draft["definition"] = clean(key, text)
                view = (
                    Screen("Choose difficulty · 1 easiest, 5 hardest")
                    .add(*LEVELS)
                    .add(("Use default (3)", "level:3"), ("Cancel", "home"))
                )
            case "field":
                c = self.db.get(Card, int(args[0]))
                field = args[1]
                if field == "media":
                    if not media:
                        raise ValueError("Send a supported attachment.")
                    c.media_type, c.file_id = media
                else:
                    setattr(c, field, clean(field, text))
                view = self.show_card(c.id)
            case "search":
                self.query = text.strip()
                view = self.find_cards(False, 0)
            case "timer" | "count":
                if not text.strip().isdecimal() or len(text.strip()) > 5:
                    raise ValueError("Enter a whole number.")
                value = int(text)
                if key == "timer" and value and not 5 <= value <= 3600:
                    raise ValueError("Enter 5–3600 seconds or 0.")
                if key == "count" and value > 10000:
                    raise ValueError("Enter up to 10,000 or 0 for all.")
                setattr(self.settings, key, value)
                view = self.setup()
            case "preset":
                name = clean("name", text)
                if any(
                    p.casefold() == name.casefold()
                    for p in self.db.scalars(select(Preset.name))
                ):
                    raise ValueError("That name is taken. Choose another.")
                self.db.add(Preset(name=name, settings=asdict(self.settings)))
                view = Screen(f"✓ Saved “{name}”").add(STUDY, ("Presets", "presets"))
            case "upload":
                if not file:
                    raise ValueError("Please attach a CSV or XLSX document.")
                self.records = parse(*file)
                view = Screen(
                    f"Import {len(self.records)} rows?\nNew domains and decks may be created. Exact duplicates will be skipped."
                ).add(("Import", "confirmimport"), ("Cancel", "home"))
            case _:
                view = self.home()
        self.pending = ""
        return view
