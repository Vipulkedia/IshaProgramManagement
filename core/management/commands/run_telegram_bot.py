"""Run the Telegram bot by long-polling. The way to use it on a laptop.

Telegram offers two ways to receive messages: it pushes them to a public HTTPS URL
(a webhook), or the app asks for them (polling). A laptop has no public URL, so this
command exists for local testing and as the fallback if the server's webhook is
awkward to set up. In production prefer ``set_telegram_webhook`` — it needs no extra
process running.

Only one of the two may be active at a time; Telegram refuses to poll while a webhook
is registered, so this command clears it first and says so.

    python manage.py run_telegram_bot
"""

import signal
import time

from django.core.management.base import BaseCommand, CommandError

from core import telegram_bot
from core.channels import telegram


class Command(BaseCommand):
    help = "Listen for Telegram messages and reply. Ctrl-C to stop."

    def add_arguments(self, parser):
        parser.add_argument(
            "--once",
            action="store_true",
            help="Handle whatever is waiting and exit, rather than looping.",
        )

    def handle(self, *args, **options):
        if not telegram.is_configured():
            raise CommandError(
                "TELEGRAM_BOT_TOKEN is not set. Create a bot with @BotFather, then put "
                "the token in your .env file."
            )

        try:
            me = telegram.get_me()
        except telegram.TelegramError as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(self.style.SUCCESS(f"Connected as @{me.get('username')}."))

        try:
            telegram.delete_webhook()
        except telegram.TelegramError as exc:
            self.stdout.write(self.style.WARNING(f"Could not clear the webhook: {exc}"))

        try:
            telegram.set_my_commands(telegram_bot.COMMANDS)
        except telegram.TelegramError as exc:
            self.stdout.write(self.style.WARNING(f"Could not publish the menu: {exc}"))

        self.running = True

        def stop(*_):
            self.running = False
            self.stdout.write("\nStopping after this batch...")

        signal.signal(signal.SIGINT, stop)

        offset = None
        handled = 0
        self.stdout.write("Listening. Press Ctrl-C to stop.")

        while self.running:
            try:
                updates = telegram.get_updates(offset=offset)
            except telegram.TelegramError as exc:
                # A dropped connection is normal on a long poll; wait and try again
                # rather than dying and leaving the bot silent.
                self.stdout.write(self.style.WARNING(f"{exc} — retrying in 5s"))
                time.sleep(5)
                continue

            for update in updates:
                # Acknowledge by advancing the offset whatever happens. An update that
                # cannot be handled must not be redelivered for ever.
                offset = update["update_id"] + 1
                if telegram_bot.handle_update(update):
                    handled += 1
                    self.stdout.write(f"  handled update {update['update_id']}")

            if options["once"] and not updates:
                break

        self.stdout.write(self.style.SUCCESS(f"Stopped. Handled {handled} update(s)."))
