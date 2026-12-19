import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import func, select

from flashcards.database import Card, Review
from flashcards.telegram import Telegram


def message(text, user=101, chat_type="private"):
    return SimpleNamespace(
        chat=SimpleNamespace(type=chat_type, id=user),
        from_user=SimpleNamespace(id=user),
        text=text,
        document=None,
        message_id=7,
    )


def button(adapter, action):
    data = next(key for key, value in adapter.actions.items() if value == action)
    return SimpleNamespace(
        data=data, from_user=SimpleNamespace(id=101), message=message(""), answer=AsyncMock()
    )


@pytest.mark.asyncio
async def test_one_time_pairing(factory):
    bot = AsyncMock()
    adapter = Telegram(bot, factory)
    code = adapter.code
    await adapter.message(message("/start"))
    await adapter.message(message(f"/start {code}", chat_type="group"))
    bot.send_message.assert_not_called()
    await adapter.message(message(f"/start {code}"))
    assert adapter.owner == 101
    assert adapter.code is None
    await adapter.message(message(f"/start {code}", user=102))
    bot.send_message.assert_called_once()
    assert Telegram(bot, factory).owner == 101
    with pytest.raises(ValueError):
        Telegram(bot, factory, 102)


@pytest.mark.asyncio
async def test_callback_replay_and_media(library):
    bot = AsyncMock()
    bot.send_message.return_value = message("")
    t = Telegram(bot, library.factory)
    await t.message(message("/study"))
    q = button(t, "start")
    await t.callback(q)
    await t.callback(q)
    assert "expired" in q.answer.call_args.args[0]
    await t.callback(button(t, "reveal"))
    rating = button(t, "grade:2")
    await asyncio.gather(t.callback(rating), t.callback(rating))
    with t.session.begin() as db:
        assert db.scalar(select(func.count()).select_from(Review)) == 1
        c = db.get(Card, 1)
        c.media_type, c.file_id = "video", "abc"
    await t.message(message("/library"))
    for action in ("domain:1", "deck:1", "card:1", "media:1"):
        await t.callback(button(t, action))
    bot.send_video.assert_awaited_once_with(chat_id=101, video="abc")


@pytest.mark.asyncio
async def test_actual_timeout_and_pause(library):
    bot = AsyncMock()
    bot.send_message.return_value = message("")
    t = Telegram(bot, library.factory)
    await t.message(message("/study"))
    t.app.settings.timer = 30
    await t.callback(button(t, "start"))
    await t.callback(button(t, "pause"))
    assert t.timer is None
    t.app.run.settings.timer = t.app.run.spent + 0.03
    await t.callback(button(t, "resume"))
    await asyncio.wait_for(t.timer, timeout=2)
    assert t.app.run.grades == [1]
    assert "Time’s up" in bot.edit_message_text.call_args.kwargs["text"]
    assert t.timer is None
    await t.callback(button(t, "next"))
    await t.message(message("/cancel"))
    assert t.timer is None


@pytest.mark.asyncio
async def test_invalid_quick_add_and_retry(library):
    bot = AsyncMock()
    bot.send_message.return_value = message("")
    t = Telegram(bot, library.factory)
    await t.message(message("/add a | b | 9"))
    assert "difficulty" in bot.send_message.call_args.kwargs["text"]
    await t.message(message("/add"))
    await t.message(message("x" * 501))
    assert t.app.pending == "phrase"
    await t.message(message("Valid phrase"))
    await t.message(message("Valid definition"))
    await t.callback(button(t, "level:2"))
    assert "Saved" in bot.edit_message_text.call_args.kwargs["text"]


@pytest.mark.asyncio
async def test_real_dispatcher_with_offline_api(factory):
    """Use real aiogram parsing and routing, substituting only the HTTP layer."""
    from aiogram import Bot, Dispatcher
    from aiogram.types import Message, Update

    user = {"id": 101, "first_name": "Student", "is_bot": False}
    payload = {
        "message_id": 7,
        "date": 1700000000,
        "chat": {"type": "private", "id": 101},
        "from": user,
    }
    async with Bot("102:offline_test") as bot:
        request = AsyncMock(return_value=Message.model_validate(payload))
        bot.session.make_request = request
        adapter = Telegram(bot, factory, 101)
        dp = Dispatcher()
        dp.message.register(adapter.message)
        dp.callback_query.register(adapter.callback)
        await dp.feed_update(
            bot,
            Update.model_validate({"update_id": 1, "message": dict(payload, text="/start")}),
        )
        sent = request.call_args.args[1]
        assert "0 active cards" in sent.text
        key = sent.reply_markup.inline_keyboard[0][0].callback_data
        query = {
            "id": "1",
            "from": user,
            "chat_instance": "private",
            "message": payload,
            "data": key,
        }
        await dp.feed_update(
            bot, Update.model_validate({"update_id": 2, "callback_query": query})
        )
        assert "Name your new domain" in request.call_args.args[1].text
        await dp.feed_update(
            bot,
            Update.model_validate(
                {"update_id": 3, "message": dict(payload, text="Arbitrary domain")}
            ),
        )
        assert "Arbitrary domain" in request.call_args.args[1].text
