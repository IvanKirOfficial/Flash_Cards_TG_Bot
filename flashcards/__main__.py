import asyncio
import os
from pathlib import Path

from aiogram import Bot, Dispatcher
from aiogram.exceptions import TelegramNetworkError, TelegramUnauthorizedError
from aiogram.types import BotCommand
from aiogram.utils.token import TokenValidationError, validate_token
from dotenv import load_dotenv

from .database import connect
from .telegram import Telegram

ROOT = Path(__file__).resolve().parents[1]


async def main():
    load_dotenv(ROOT / ".env")
    token = os.getenv("BOT_TOKEN", "").strip()
    if not token:
        raise SystemExit("Set BOT_TOKEN in .env or run Start.cmd for guided setup.")
    try:
        validate_token(token)
    except TokenValidationError:
        raise SystemExit("Invalid BOT_TOKEN. Check .env.") from None
    owner = os.getenv("OWNER_ID", "").strip()
    if owner and (not owner.isdecimal() or int(owner) <= 0):
        raise SystemExit(
            "OWNER_ID must be your numeric Telegram user ID, or blank for pairing."
        )
    session = connect(ROOT / "data" / "cards.sqlite3")
    async with Bot(token) as bot:
        try:
            me = await bot.get_me()
            app = Telegram(bot, session, int(owner) if owner else None)
            await bot.set_my_commands(
                [
                    BotCommand(command=c, description=d)
                    for c, d in [
                        ("start", "Open your library dashboard"),
                        ("add", "Create a flashcard"),
                        ("study", "Configure a session"),
                        ("library", "Manage domains and decks"),
                        ("stats", "Review progress"),
                        ("search", "Find cards"),
                        ("import", "Import CSV or Excel"),
                        ("export", "Export your library"),
                        ("cancel", "Return home"),
                        ("help", "Quick guide"),
                    ]
                ]
            )
        except TelegramUnauthorizedError:
            raise SystemExit("Telegram rejected the token. Check .env.") from None
        except TelegramNetworkError:
            raise SystemExit(
                "Cannot reach Telegram. Check your internet connection and retry."
            ) from None
        print(
            f"Running @{me.username}. Keep this window open. Press Ctrl+C to stop.",
            flush=True,
        )
        if app.code:
            print(
                f"Pair privately by sending the following message to @{me.username}:\n/start {app.code}",
                flush=True,
            )
        dp = Dispatcher()
        dp.message.register(app.message)
        dp.callback_query.register(app.callback)
        dp.errors.register(app.error)
        try:
            await dp.start_polling(
                bot,
                close_bot_session=False,
                allowed_updates=["message", "callback_query"],
            )
        finally:
            app.stop_timer()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
