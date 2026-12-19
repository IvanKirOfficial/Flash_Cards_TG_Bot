from dataclasses import dataclass, field
from datetime import datetime

Button = tuple[str, str]
HOME = ("⌂ Home", "home")
LIBRARY = ("📚 Library", "library")
STUDY = ("⚙ Session setup", "study")
LEVELS = [(str(n), f"level:{n}") for n in range(1, 6)]


def short(label, n=43):
    line = " ".join(label.split())
    return line if len(line) <= n else line[: n - 1] + "…"


def date_label(stamp):
    return datetime.fromtimestamp(stamp).strftime("%d %b %Y · %H:%M") if stamp else "New"


@dataclass
class Screen:
    text: str
    rows: list[list[Button]] = field(default_factory=list)
    file: tuple[str, bytes] | None = None

    def add(self, *buttons):
        self.rows.append(list(buttons))
        return self

    def page(self, buttons, page, action, size=7):
        pages = max(1, (len(buttons) + size - 1) // size)
        page = min(page, pages - 1)
        for label, target in buttons[page * size : (page + 1) * size]:
            self.add((short(label), target))
        nav = []
        if page > 0:
            nav.append(("‹ Previous", f"{action}:{page - 1}"))
        if page + 1 < pages:
            nav.append(("More ›", f"{action}:{page + 1}"))
        if nav:
            self.text += f"\nPage {page + 1} of {pages}"
            self.add(*nav)
        return self


def extras(card):
    return "".join(
        f"\n\n{key.title()}\n{getattr(card, key)}"
        for key in ("example", "notes", "tags", "link")
        if getattr(card, key)
    )


def attachment(card):
    return [("📎 Open media", f"media:{card.id}")] if card.file_id else []
