"""Windows first-run helper. Keeps the bot token out of command history."""

import os
from getpass import getpass
from pathlib import Path

from aiogram.utils.token import TokenValidationError, validate_token
from dotenv import dotenv_values, set_key

path = Path(__file__).resolve().with_name(".env")
if not os.environ.get("BOT_TOKEN") and not dotenv_values(path).get("BOT_TOKEN"):
    print("Create a bot in Telegram using @BotFather and /newbot.")
    token = getpass("Paste your bot token here (input hidden) and press Enter: ").strip()
    try:
        validate_token(token)
    except TokenValidationError:
        raise SystemExit("Invalid token format. Try again.") from None
    set_key(path, "BOT_TOKEN", token)
