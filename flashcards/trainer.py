from dataclasses import asdict
from math import ceil
from time import monotonic

from sqlalchemy import func, select

from .database import Card, Deck, Domain, Preset
from .study import (
    DIRECTIONS,
    FILTERS,
    GRADES,
    MODES,
    Run,
    Settings,
    canonical,
    eligible,
    select_ids,
)
from .views import HOME, STUDY, Screen, attachment, date_label, extras, short


def on(flag):
    return "On" if flag else "Off"


class Trainer:
    def setup(self):
        opts = self.settings
        if opts.decks:
            chosen = self.db.scalars(select(Deck).where(Deck.id.in_(opts.decks))).unique().all()
            scope = ", ".join(d.path for d in chosen)
            if len(chosen) != len(opts.decks):
                scope += " · Missing deck, reselect scope"
        elif opts.domain:
            domain = self.db.get(Domain, opts.domain)
            scope = domain.name if domain else "Missing domain, reselect scope"
        else:
            scope = "Entire library"
        count = self.db.scalar(select(func.count()).select_from(eligible(opts).subquery()))
        return Screen(
            f"⚙ Study session\n\n{short(scope, 220)}\n{count} matching cards · {min(count, opts.count or count)} to study",
            [
                [("📚 Change decks or domain", "scopepicker")],
                [
                    (f"Cards · {opts.count or 'All'}", "count"),
                    (f"Shuffle · {on(opts.shuffle)}", "flip:shuffle"),
                ],
                [
                    (
                        f"Timer · {str(opts.timer) + ' s' if opts.timer else 'Off'}",
                        "timer",
                    ),
                    ("Level · " + ", ".join(map(str, opts.levels)), "levels"),
                ],
                [
                    (f"Mode · {opts.mode}", "options:mode"),
                    (opts.selection + " cards", "options:selection"),
                ],
                [(opts.direction, "options:direction")],
                [
                    (f"FSRS · {on(opts.schedule)}", "flip:schedule"),
                    (f"Archived · {on(opts.archived)}", "flip:archived"),
                ],
                [("☆ Save preset", "savepreset"), ("Reset", "reset")],
                [("▶ Start session", "start")],
                [HOME],
            ],
        )

    def training_action(self, action, args):
        opts = self.settings
        num = int(args[0]) if args and args[0].isdigit() else 0
        match action:
            case "study" | "reset" | "daily":
                if action == "daily":
                    self.settings = Settings(selection="Due", shuffle=False, count=0)
                    return self.start_run()
                if action == "reset" or self.settings is None:
                    self.settings = Settings(decks=[self.current.id] if self.current else [])
                return self.setup()
            case "scopepicker":
                s = Screen("Choose a whole domain, combine decks, or practice everything.")
                s.add(("Entire library", "scope:0"), ("Pick decks", "pick"))
                domains = self.db.scalars(select(Domain).order_by(Domain.name))
                return s.page(
                    [(d.name, f"scope:{d.id}") for d in domains], num, "scopepicker"
                ).add(STUDY)
            case "scope" | "only":
                self.settings = Settings() if opts is None else opts
                self.settings.domain = num if action == "scope" and num else None
                self.settings.decks = [num] if action == "only" else []
            case "pick" | "choose":
                if action == "pick" and opts.domain:
                    opts.decks = list(
                        self.db.scalars(select(Deck.id).where(Deck.domain_id == opts.domain))
                    )
                    opts.domain = None
                if action == "choose":
                    opts.domain = None
                    if num in opts.decks:
                        opts.decks.remove(num)
                    else:
                        opts.decks.append(num)
                    num = int(args[1])
                decks = self.db.scalars(select(Deck).order_by(Deck.domain_id, Deck.name))
                s = Screen("Select decks · Empty selection means all decks.")
                return s.page(
                    [
                        (
                            ("✓ " if d.id in opts.decks else "○ ") + d.path,
                            f"choose:{d.id}:{num}",
                        )
                        for d in decks
                    ],
                    num,
                    "pick",
                ).add(("Done", "study"))
            case "levels" | "setlevel":
                if num:
                    if num in opts.levels:
                        if len(opts.levels) > 1:
                            opts.levels.remove(num)
                    else:
                        opts.levels = sorted([*opts.levels, num])
                return (
                    Screen("Include difficulty levels · Choose one or more")
                    .add(
                        *[
                            (
                                ("✓ " if i in opts.levels else "") + str(i),
                                f"setlevel:{i}",
                            )
                            for i in range(1, 6)
                        ]
                    )
                    .add(("Done", "study"))
                )
            case "flip":
                key = args[0]
                setattr(opts, key, not getattr(opts, key))
            case "options":
                key = args[0]
                values = {"mode": MODES, "selection": FILTERS, "direction": DIRECTIONS}[key]
                s = Screen(f"Choose {key}")
                for value in values:
                    s.add((value, f"set:{key}:{value}"))
                return s.add(STUDY)
            case "set":
                setattr(opts, args[0], args[1])
            case "count" | "timer":
                return self.ask(
                    action,
                    "Send a card count (1–10,000) or 0 for all."
                    if action == "count"
                    else "Send seconds per question (5–3600) or 0 to turn off the timer.",
                    "study",
                )
            case "savepreset":
                return self.ask("preset", "Name this session preset.", "study")
            case "presets":
                presets = self.db.scalars(select(Preset).order_by(Preset.name)).all()
                s = Screen(
                    "☆ Study presets\nChoose a preset to start instantly."
                    if presets
                    else "Save your first preset from session setup."
                )
                s.page([(p.name, f"launch:{p.id}") for p in presets], num, "presets")
                if presets:
                    s.add(("Manage presets", "manage"))
                return s.add(STUDY, HOME)
            case "manage":
                presets = self.db.scalars(select(Preset).order_by(Preset.name))
                return (
                    Screen("Manage presets")
                    .page([(p.name, f"preset:{p.id}") for p in presets], num, "manage")
                    .add(HOME)
                )
            case "preset":
                p = self.db.get(Preset, num)
                return (
                    Screen(p.name)
                    .add(
                        ("Load settings", f"load:{num}"),
                        ("Delete", f"remove:preset:{num}"),
                    )
                    .add(HOME)
                )
            case "launch" | "load":
                self.settings = Settings(**self.db.get(Preset, num).settings)
                if action == "launch":
                    return self.start_run()
            case "start":
                return self.start_run()
            case "repeat":
                self.settings = Settings(**asdict(self.run.settings))
                return self.start_run(self.run.mistakes)
            case _:
                return self.review_action(action, num)
        return self.setup()

    def start_run(self, ids=None):
        opts = self.settings
        if opts.decks and any(not self.db.get(Deck, id) for id in opts.decks):
            return self.setup()
        if ids is None:
            ids = select_ids(self.db, opts)
        if not ids:
            return Screen(
                "No matching cards right now. Change the filters or add cards to your library."
            ).add(STUDY, HOME)
        self.run = Run(Settings(**asdict(opts)), ids)
        self.run.begin(self.db)
        return self.question_view()

    def question_view(self):
        run = self.run
        q = run.question
        c = self.db.get(Card, run.current)
        label = "Phrase" if q.reverse else "Definition"
        header = (
            f"{run.index + 1}/{len(run.ids)}  ·  {q.mode}  ·  {c.difficulty}/5\n{c.deck.path}"
        )
        if run.stage == "paused":
            return Screen("⏸ Paused\n" + header).add(("Resume", "resume"), ("Finish", "finish"))
        if run.stage == "question":
            if run.settings.timer:
                remaining = max(1, ceil(run.settings.timer - run.elapsed()))
                header += f"\n⏱ {remaining} seconds"
            if q.fallback:
                header += "\nUsing classic mode · not enough distinct options that fit."
            s = Screen(f"{header}\n\n{q.prompt}\n\nRecall the {label.lower()}.")
            if q.mode == "Multiple choice":
                s.text += "\n" + "\n".join(
                    f"\n{letter}. {value}"
                    for letter, value in zip("ABCD", q.choices, strict=False)
                )
                s.add(
                    *[
                        (letter, f"choice:{i}")
                        for i, letter in enumerate("ABCD"[: len(q.choices)])
                    ]
                )
            elif q.mode == "Written":
                s.text += " Send your answer as a message."
                s.add(("Show answer", "reveal"))
            else:
                s.add(("Show answer", "reveal"))
            return s.add(("Skip", "skip"), ("Pause", "pause"), ("Finish", "finish"))
        s = Screen(f"{header}\n\n{q.prompt}\n\n{label}\n{q.answer}\n{run.feedback}{extras(c)}")
        if c.file_id:
            s.add(*attachment(c))
        if run.stage == "reveal":
            s.add(*[(name, f"grade:{i}") for i, name in enumerate(GRADES, 1)])
        else:
            if run.settings.schedule:
                s.text += f"\n\nNext review · {date_label(c.due)}"
            s.add(("Next ›" if run.index + 1 < len(run.ids) else "See results", "next"))
        return s.add(("Finish", "finish"))

    def review_action(self, action, num=0, answer=""):
        run = self.run
        if action == "finish":
            return self.summary()
        if action == "pause":
            run.stop_clock("paused")
        elif action == "resume":
            run.started = monotonic()
            run.stage = "question"
        elif action == "reveal":
            run.stop_clock("reveal")
        elif action in ("choice", "written", "timeout"):
            if action == "choice":
                answer = run.question.choices[num]
            if action == "timeout":
                run.feedback = "⏱ Time’s up · Forgot"
                grade = 1
            else:
                correct = canonical(answer) == canonical(run.question.answer)
                grade = 3 if correct else 1
                run.feedback = (
                    "✓ Correct · Good"
                    if correct
                    else f"✗ Forgot · You answered “{short(answer, 120)}”"
                )
            run.grade(self.db, grade)
        elif action in ("grade", "skip", "next"):
            if action == "grade":
                run.grade(self.db, num)
            elif action == "skip":
                run.skipped += 1
            run.index += 1
            if run.index == len(run.ids):
                return self.summary()
            run.begin(self.db)
        else:
            raise ValueError("This screen expired. Use /start.")
        return self.question_view()

    def summary(self):
        r = self.run
        r.stage = "done"
        count = len(r.grades)
        recall = round(100 * (count - len(r.mistakes)) / count) if count else 0
        results = "\n".join(
            f"{grade}   {r.grades.count(i)}" for i, grade in enumerate(GRADES, 1)
        )
        s = Screen(
            f"✓ Session complete\n\n{count}/{len(r.ids)} reviewed · {r.skipped} skipped\n{recall}% recalled · {r.seconds} seconds\n\n{results}"
        )
        if r.mistakes:
            s.add(("Repeat mistakes", "repeat"))
        return s.add(("New session", "study"), ("Statistics", "stats")).add(HOME)
