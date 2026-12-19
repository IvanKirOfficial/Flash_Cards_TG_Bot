from time import time

import pytest
from sqlalchemy import func, select

from flashcards.database import Card, Deck, Domain, Profile, Review, connect
from flashcards.study import Settings, select_ids
from flashcards.transfer import clean, export_data, import_records, parse


def test_empty_and_crud(chat, tmp_path):
    assert "0 active" in chat.view.text
    with chat.factory() as db:
        assert not db.scalar(select(Domain))
    chat.deck("東京", "表現")
    chat.tap("add")
    chat.send("始める")
    chat.send("To begin\nTo start")
    chat.tap("level:5")
    for key, value in [
        ("phrase", "始めます"),
        ("definition", "Begin"),
        ("tags", "#basic"),
        ("notes", "Plain text"),
        ("example", "A sentence"),
        ("link", "https://example.org/a"),
        ("difficulty", "4"),
    ]:
        chat.tap("edit:1")
        chat.tap("field:1:" + key)
        chat.send(value)
    chat.tap("edit:1")
    chat.tap("field:1:media")
    chat.send(media=("video", "video-id"))
    assert "Archived" in chat.tap("toggle:1")
    assert "0 active" in chat.tap("home")
    chat.tap("library")
    chat.tap("archive")
    chat.tap("card:1")
    chat.tap("toggle:1")
    other = connect(tmp_path / "data" / "cards.sqlite3")
    with other() as db:
        c = db.get(Card, 1)
        assert (c.deck.path, c.difficulty, c.file_id, c.archived) == (
            "東京  ›  表現",
            4,
            "video-id",
            False,
        )
    other.kw["bind"].dispose()
    chat.tap("home")
    chat.tap("search")
    chat.send("#BASIC")
    chat.tap("card:1")
    chat.tap("remove:card:1")
    chat.tap("card:1")
    chat.tap("remove:card:1")
    chat.tap("delete:card:1")
    with chat.factory() as db:
        assert db.get(Card, 1) is None


def test_move_rename_and_empty_cleanup(library):
    c = library
    c.deck("Another", "Two")
    c.tap("rename:deck:2")
    c.send("New name")
    c.send("/search")
    c.send("word 2")
    c.tap("card:2")
    c.tap("edit:2")
    c.tap("move:2")
    assert "New name" in c.tap("to:2:2")
    c.tap("remove:card:2")
    c.tap("delete:card:2")
    c.tap("remove:deck:2")
    c.tap("delete:deck:2")
    c.tap("domain:2")
    c.tap("remove:domain:2")
    c.tap("delete:domain:2")
    with c.factory() as db:
        assert db.get(Profile, 1).current_deck is None
        assert db.get(Domain, 2) is None


def test_selection_and_presets(library):
    c = library
    c.deck("Second", "Science")
    c.send("/add New | Item | 4")
    c.send("/study")
    c.tap("scopepicker")
    c.tap("pick")
    c.tap("choose:1:0")
    c.tap("study")
    c.tap("flip:shuffle")
    c.tap("levels")
    for n in (1, 2, 3, 5):
        c.tap(f"setlevel:{n}")
    assert "2 matching" in c.tap("study")
    c.tap("count")
    c.send("2")
    c.tap("timer")
    with pytest.raises(ValueError):
        c.send("-1")
    c.send("25")
    c.tap("savepreset")
    c.send("Morning")
    c.tap("presets")
    assert "word 4" in c.tap("launch:1")
    c.tap("pause")
    assert "25 seconds" in c.tap("resume")
    assert "New" in c.tap("skip")
    c.tap("finish")
    c.send("/library")
    c.tap("domain:1")
    assert "5 matching" in c.tap("scope:1")


def test_review_and_repeat(library):
    c = library
    c.send("/study")
    c.tap("flip:shuffle")
    c.tap("start")
    assert "meaning 1" in c.tap("reveal")
    c.tap("grade:1")
    c.tap("reveal")
    c.tap("grade:4")
    assert "50%" in c.tap("finish")
    assert "word 1" in c.tap("repeat")
    c.tap("reveal")
    c.tap("grade:3")
    assert "3 reviews" in c.tap("stats")
    c.tap("stats:domain:1")
    assert "3 reviews" in c.tap("stats:deck:1")
    with c.factory() as db:
        assert db.get(Card, 1).due > time()
        assert db.get(Card, 1).difficulty == 1
        assert db.get(Card, 1).memory
        assert select_ids(db, Settings(selection="Due", shuffle=False)) == [3, 4, 5]
        assert select_ids(db, Settings(selection="Mistakes")) == []


def test_written_reverse_free_practice(library):
    c = library
    c.send("/study")
    c.tap("options:mode")
    c.tap("set:mode:Written")
    c.tap("options:direction")
    c.tap("set:direction:Definition → Phrase")
    c.tap("flip:shuffle")
    c.tap("flip:schedule")
    assert "meaning 1" in c.tap("start")
    assert "Correct" in c.send(" WORD   1 ")
    c.tap("next")
    assert "Forgot" in c.send("no")
    c.tap("finish")
    with c.factory() as db:
        assert db.get(Card, 1).memory is None
        assert select_ids(db, Settings(selection="Mistakes")) == [2]
        assert db.scalar(select(func.count()).select_from(Review)) == 2


def test_choice_and_mixed(library, monkeypatch):
    c = library
    for mode in ("Multiple choice", "Mixed"):
        monkeypatch.setattr("flashcards.study.random.choice", lambda seq: seq[1])
        c.send("/study")
        c.tap("options:mode")
        c.tap("set:mode:" + mode)
        c.tap("start")
        q = c.app.run.question
        assert len(set(q.choices)) == 4
        assert "Correct" in c.tap(f"choice:{q.choices.index(q.answer)}")
        c.tap("finish")


def test_tiny_deck_fallback(chat):
    chat.deck()
    chat.send("/add one | two")
    chat.send("/study")
    chat.tap("options:mode")
    chat.tap("set:mode:Multiple choice")
    assert "classic mode" in chat.tap("start")


@pytest.mark.parametrize("kind", ["csv", "xlsx"])
def test_round_trip(library, kind):
    with library.factory.begin() as db:
        c = db.get(Card, 1)
        c.notes = "=2+2"
        c.phrase = "Слово\nword, or phrase"
        c.archived = True
        c.media_type, c.file_id = "photo", "file123"
        rows = parse(export_data(db, kind), kind)
        assert len(rows) == 5
        assert rows[0]["notes"] == "=2+2"
        assert rows[0]["phrase"] == c.phrase
        assert rows[0]["file_id"] == "file123"
        assert rows[0]["archived"]
        assert import_records(db, rows, None) == (0, 1)


def test_import_preview_and_rollback(chat):
    chat.tap("import")
    chat.send(file=(b"domain,deck,phrase,definition\nX,Y,A,B\n,,C,D", "csv"))
    with pytest.raises(ValueError):
        chat.tap("confirmimport")
    with chat.factory() as db:
        assert not db.scalar(select(Deck))
    chat.send("/import")
    chat.send(file=(b"domain,deck,phrase,definition\nX,Y,A,B\nX,Y,A,B", "csv"))
    assert "Imported 1" in chat.tap("confirmimport")
    with chat.factory() as db:
        assert db.get(Profile, 1).current_deck == 1


@pytest.mark.parametrize(
    "key,value",
    [
        ("difficulty", 6),
        ("link", "javascript:x"),
        ("name", ""),
        ("phrase", "a" * 501),
        ("definition", " "),
    ],
)
def test_validation(key, value):
    with pytest.raises(ValueError):
        clean(key, value)
