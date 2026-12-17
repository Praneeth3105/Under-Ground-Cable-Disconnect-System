"""Send exactly one test message with your configured bot."""
import os
from dotenv import load_dotenv
from core import BASE, telegram_send, utc_now

if __name__ == "__main__":
    load_dotenv(BASE/".env")
    try:
        telegram_send(os.getenv("TELEGRAM_BOT_TOKEN","").strip(),
                      os.getenv("TELEGRAM_CHAT_ID","").strip(),
                      f"CableGuard test notification\nTelegram connection works.\nUTC: {utc_now()}")
        print("Telegram accepted the test message. Verify it on your phone.")
    except Exception as e:
        print("Test failed:", type(e).__name__, "- verify internet, token, chat ID and /start.")
        raise SystemExit(1)
