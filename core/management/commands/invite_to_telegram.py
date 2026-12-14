"""Send teachers their personal Telegram connection link. The rollout command.

A bot cannot start a conversation, so every teacher has to open a link and press Start
once. This queues that link as an email to everyone who has not connected yet.

Teachers with no email address on file cannot be reached this way — they are listed at
the end so a coordinator can send their link over WhatsApp by hand.

    python manage.py invite_to_telegram --dry-run
    python manage.py invite_to_telegram
    python manage.py invite_to_telegram --teacher 42     # just one person
"""

from django.core.management.base import BaseCommand, CommandError

from core import notify
from core.channels import telegram
from core.models import ChatAccount, Teacher


class Command(BaseCommand):
    help = "Queue a Telegram connection link to teachers who have not connected yet."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="Change nothing.")
        parser.add_argument("--teacher", type=int, help="One teacher's id, instead of all.")
        parser.add_argument(
            "--include-inactive",
            action="store_true",
            help="Also write to teachers marked inactive.",
        )

    def handle(self, *args, **options):
        if not telegram.is_configured():
            raise CommandError("TELEGRAM_BOT_TOKEN is not set — no bot to connect them to.")
        from core import channels

        if not channels.telegram_on():
            raise CommandError(
                "Telegram is on hold: the channel-order setting does not include telegram. "
                "Put it back (Settings, channel-order = telegram,email) before inviting people."
            )
        if not telegram.bot_username():
            raise CommandError(
                "TELEGRAM_BOT_USERNAME is not set, so the connection link cannot be "
                "built. It is the name you gave the bot in @BotFather, without the @."
            )

        teachers = Teacher.objects.select_related("person")
        if options["teacher"]:
            teachers = teachers.filter(pk=options["teacher"])
        elif not options["include_inactive"]:
            teachers = teachers.filter(is_active=True, person__is_active=True)

        already, queued, unreachable = 0, 0, []
        for teacher in teachers:
            account = teacher.person.chat_accounts.filter(
                provider=ChatAccount.Provider.TELEGRAM
            ).first()
            if account and account.is_linked:
                already += 1
                continue
            if not teacher.person.email:
                unreachable.append(teacher)
                continue
            if options["dry_run"]:
                queued += 1
                continue
            if notify.queue_chat_link(teacher.person):
                queued += 1

        self.stdout.write(f"Already connected: {already}")
        self.stdout.write(
            f"{'Would queue' if options['dry_run'] else 'Queued'} {queued} invitation "
            f"email{'' if queued == 1 else 's'}."
        )

        if unreachable:
            self.stdout.write(
                self.style.WARNING(
                    f"\n{len(unreachable)} teacher(s) have no email address. Open each "
                    "one in the app and use 'Send a connection link' to get a link you "
                    "can paste into WhatsApp:"
                )
            )
            for teacher in unreachable:
                self.stdout.write(f"  {teacher.person.full_name}")

        if not options["dry_run"] and queued:
            self.stdout.write(
                "\nNothing has been sent yet — run send_due_notifications to send them."
            )
