import pytest

from flashcards.app import App
from flashcards.database import Profile, connect


@pytest.fixture
def factory(tmp_path):
    factory = connect(tmp_path / "data" / "cards.sqlite3")
    yield factory
    factory.kw["bind"].dispose()


class Chat:
    def __init__(self, factory):
        self.factory = factory
        self.app = App()
        with factory.begin() as db:
            db.add(Profile(telegram_id=101))
        self.send("/start")

    def send(self, message="", **kwargs):
        with self.factory.begin() as db:
            self.view = self.app.handle(db, message=message, **kwargs)
        assert len(self.view.text) <= 4096
        return self.view.text

    def tap(self, target):
        assert target in [action for row in self.view.rows for _, action in row], self.view
        return self.send(action=target)

    def deck(self, domain="My topic", deck="My deck"):
        self.send("/library")
        self.tap("newdomain")
        self.send(domain)
        self.tap(
            next(
                action
                for row in self.view.rows
                for _, action in row
                if action.startswith("newdeck:")
            )
        )
        self.send(deck)


@pytest.fixture
def chat(factory):
    return Chat(factory)


@pytest.fixture
def library(chat):
    chat.deck()
    for i in range(1, 6):
        chat.send(f"/add word {i} | meaning {i} | {i}")
    return chat
