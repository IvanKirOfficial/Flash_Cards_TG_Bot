"""Telegram adapter. Only the latest keyboard can dispatch an action."""

import asyncio
import logging
import secrets
from time import monotonic

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import (
    BufferedInputFile,
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    LinkPreviewOptions,
    Message,
)

from .app import App
from .database import Card, Profile
from .transfer import MAX_BYTES, MEDIA
from .views import HOME, Screen


def extract_media(msg):
    for kind in MEDIA:
        value = getattr(msg, kind, None)
        if value:
            return kind, (value[-1] if kind == "photo" else value).file_id
    return None


class Telegram:
    def __init__(self, bot: Bot, session, owner=None):
        self.bot = bot
        self.session = session
        self.app = App()
        self.lock = asyncio.Lock()
        self.timer = None
        self.actions = {}
        self.last_id = None
        with session.begin() as db:
            profile = db.get(Profile, 1)
            if profile and owner and owner != profile.telegram_id:
                raise ValueError(
                    "OWNER_ID conflicts with the paired account. Use the original account or a new database."
                )
            if not profile and owner:
                db.add(Profile(telegram_id=owner))
            self.owner = profile.telegram_id if profile else owner
        self.code = None if self.owner else secrets.token_urlsafe(16)

    def pair(self, user_id, message):
        if (
            self.owner is None
            and self.code
            and secrets.compare_digest(message.encode(), f"/start {self.code}".encode())
        ):
            with self.session.begin() as db:
                db.add(Profile(telegram_id=user_id))
            self.owner = user_id
            self.code = None
        return self.owner == user_id

    async def message(self, msg: Message):
        if msg.chat.type != "private" or not msg.from_user:
            return
        async with self.lock:
            if not self.pair(msg.from_user.id, (msg.text or "").strip()):
                return
            file = None
            if self.app.pending == "upload" and msg.document:
                doc = msg.document
                kind = (doc.file_name or "").split(".")[-1].lower()
                if (
                    kind not in ("csv", "xlsx")
                    or not doc.file_size
                    or doc.file_size > MAX_BYTES
                ):
                    await msg.answer("Please attach a CSV or XLSX file up to 5 MB.")
                    return
                stream = await self.bot.download(doc)
                file = (stream.read(), kind)
            await self.dispatch(message=msg.text or "", media=extract_media(msg), file=file)

    async def callback(self, query: CallbackQuery):
        async with self.lock:
            if (
                query.from_user.id != self.owner
                or not query.message
                or query.message.chat.id != self.owner
            ):
                await query.answer()
                return
            action = self.actions.get(query.data)
            if not action or query.message.message_id != self.last_id:
                await query.answer("That menu expired. Use the latest one or /start.")
                return
            await query.answer()
            if action.startswith("media:"):
                await self.send_media(int(action.split(":")[1]))
                return
            await self.dispatch(edit=True, action=action)

    async def send_media(self, id):
        with self.session() as db:
            card = db.get(Card, id)
            kind = card.media_type
            if kind not in MEDIA:
                return
            fid = card.file_id
        try:
            await getattr(self.bot, f"send_{kind}")(chat_id=self.owner, **{kind: fid})
        except TelegramBadRequest:
            await self.bot.send_message(
                self.owner,
                "This attachment is unavailable. Edit the card to replace it.",
            )

    def remaining(self):
        r = self.app.run
        if r and r.stage == "question" and r.settings.timer:
            return r.settings.timer - r.elapsed()
        return None

    def stop_timer(self):
        if self.timer and self.timer is not asyncio.current_task():
            self.timer.cancel()
        self.timer = None

    async def timeout(self, delay):
        await asyncio.sleep(max(0, delay))
        async with self.lock:
            if self.timer is asyncio.current_task():
                await self.dispatch(edit=True, action="timeout")

    async def dispatch(self, edit=False, **event):
        remaining = self.remaining()
        if (
            remaining is not None
            and remaining <= 0
            and not event.get("message", "").startswith("/")
        ):
            event = {"action": "timeout"}
        previous = self.app.run.question if self.app.run else None
        try:
            with self.session.begin() as db:
                screen = self.app.handle(db, **event)
        except ValueError as exc:
            if self.app.pending:
                await self.bot.send_message(
                    self.owner, str(exc)[:500] + "\nTry again or use /cancel."
                )
                return
            screen = Screen(str(exc)[:500], [[HOME]])
        except Exception as exc:
            logging.error("Update rolled back (%s)", type(exc).__name__)
            self.app = App()
            screen = Screen("Could not save this step. Return home and try again.", [[HOME]])
        self.stop_timer()
        self.actions = {}
        try:
            await self.display(screen, edit)
        finally:
            run = self.app.run
            if (
                run
                and run.stage == "question"
                and (run.question is not previous or event.get("action") == "resume")
            ):
                run.started = monotonic()
            delay = self.remaining()
            if delay is not None:
                self.timer = asyncio.create_task(self.timeout(delay))

    async def display(self, screen, edit):
        token = secrets.token_hex(6)
        keyboard = []
        for row in screen.rows:
            buttons = []
            for label, action in row:
                key = f"{token}-{len(self.actions)}"
                self.actions[key] = action
                buttons.append(InlineKeyboardButton(text=label, callback_data=key))
            keyboard.append(buttons)
        opts = {
            "chat_id": self.owner,
            "text": screen.text,
            "reply_markup": InlineKeyboardMarkup(inline_keyboard=keyboard),
            "link_preview_options": LinkPreviewOptions(is_disabled=True),
        }
        if edit and self.last_id:
            try:
                await self.bot.edit_message_text(message_id=self.last_id, **opts)
            except TelegramBadRequest:
                edit = False
        if not edit or not self.last_id:
            msg = await self.bot.send_message(**opts)
            self.last_id = msg.message_id
        if screen.file:
            name, data = screen.file
            await self.bot.send_document(self.owner, BufferedInputFile(data, filename=name))

    async def error(self, event):
        logging.error(
            "Telegram update failed (%s). Use /start to recover.",
            type(event.exception).__name__,
        )
        return True
