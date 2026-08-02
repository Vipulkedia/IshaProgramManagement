"""Point Telegram at this server. Run once after deploying.

The webhook is how the bot works in production: Telegram posts each message to the app
as it happens, so nothing extra has to be kept running. It needs a public HTTPS address,
which is why the laptop uses ``run_telegram_bot`` instead.

    python manage.py set_telegram_webhook
    python manage.py set_telegram_webhook --show     # what is registered right now
    python manage.py set_telegram_webhook --remove   # unregister, to go back to polling
"""

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from core import telegram_bot
from core.channels import telegram


class Command(BaseCommand):
    help = "Register (or remove) this server's Telegram webhook."

    def add_arguments(self, parser):
        parser.add_argument("--show", action="store_true", help="Print the current webhook.")
        parser.add_argument("--remove", action="store_true", help="Unregister the webhook.")

    def handle(self, *args, **options):
        if not telegram.is_configured():
            raise CommandError("TELEGRAM_BOT_TOKEN is not set.")

        if options["show"]:
            info = telegram.call("getWebhookInfo")
            self.stdout.write(f"URL: {info.get('url') or 'none registered'}")
            self.stdout.write(f"Pending updates: {info.get('pending_update_count', 0)}")
            if info.get("last_error_message"):
                self.stdout.write(
                    self.style.WARNING(f"Last error: {info['last_error_message']}")
                )
            return

        if options["remove"]:
            telegram.delete_webhook()
            self.stdout.write(self.style.SUCCESS("Webhook removed."))
            return

        secret = getattr(settings, "TELEGRAM_WEBHOOK_SECRET", "")
        base = getattr(settings, "SITE_BASE_URL", "")
        if not secret:
            raise CommandError(
                "TELEGRAM_WEBHOOK_SECRET is not set. Generate one with:\n"
                '  python -c "import secrets; print(secrets.token_urlsafe(24))"'
            )
        if not base.startswith("https://"):
            raise CommandError(
                f"SITE_BASE_URL is {base or 'empty'}. Telegram only delivers to https, "
                "so this has to be the server's real address."
            )

        url = f"{base.rstrip('/')}/telegram/{secret}/"
        telegram.set_webhook(url, secret_token=secret)
        telegram.set_my_commands(telegram_bot.COMMANDS)
        self.stdout.write(self.style.SUCCESS(f"Telegram will now post to {url}"))
