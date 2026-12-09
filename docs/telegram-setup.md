# Setting up the Telegram bot

Everything on this page is done once. After it, teachers get their invitations and
reminders in Telegram, answer with a button, and can ask the bot what they have coming
up. Nobody signs into anything.

If none of this is done, nothing breaks — every message simply goes by email, which is
how the system behaves today.

## 1. Create the bot (5 minutes, on your phone or desktop Telegram)

1. Open Telegram and search for **@BotFather** — the one with the blue tick.
2. Send `/newbot`.
3. It asks for a **name**. This is what teachers see at the top of the chat. Suggested:
   `Isha Delhi/UP Programs`
4. It asks for a **username**. It must end in `bot` and be unique across all of Telegram.
   Try `isha_delhi_up_bot`, and if it is taken add something — `isha_delhiup_prog_bot`.
5. BotFather replies with a **token** that looks like
   `8123456789:AAF1a2B3c4D5e6F7g8H9i0J1k2L3m4N5o6P`.

**That token is a password.** Anyone holding it can send messages as the bot and read
everything sent to it. Do not paste it into a chat, an email, or a document. It goes in
the `.env` file and nowhere else. If it ever leaks, send `/revoke` to BotFather and put
the new token in `.env`.

Two more messages to BotFather, both optional but worth it:

- `/setdescription` — what teachers see before they press Start. Suggested:
  *"Program invitations, reminders and your schedule for the Isha Delhi/UP region."*
- `/setuserpic` — the Isha logo, so the chat is recognisable.

## 2. Tell the app about it

Open `.env` in the project folder (copy `.env.example` if there is no `.env` yet) and
fill in three lines:

```
TELEGRAM_BOT_TOKEN=8123456789:AAF1a2B3c4D5e6F7g8H9i0J1k2L3m4N5o6P
TELEGRAM_BOT_USERNAME=isha_delhi_up_bot
TELEGRAM_WEBHOOK_SECRET=
```

For the third, generate a random value and paste it in:

```bash
python -c "import secrets; print(secrets.token_urlsafe(24))"
```

Also check `SITE_BASE_URL`. It is what accept and decline links are built from, so on the
server it must be the real `https://...` address. Wrong here means links nobody can open.

## 3. Try it on your own machine

```bash
python manage.py run_telegram_bot
```

It prints `Connected as @your_bot` and waits. Now, in Telegram, find your bot and send it
`/start`. It should reply that this chat is not connected to anybody — which is right,
because nobody has been connected yet.

Leave it running while you do step 4.

## 4. Connect yourself, then everybody else

Connecting is deliberately per-person: **a Telegram bot cannot message someone who has
never messaged it first**. That is Telegram's rule, not ours, and it is the reason for the
link-and-press-Start dance. It is a one-off per teacher.

To connect one person, open their page in the app (Teachers → their name) and press
**Send a connection link**. The link appears on screen and is emailed to them. Open your
own link, press Start, and the bot greets you by name.

To connect everybody at once:

```bash
python manage.py invite_to_telegram --dry-run   # see who would be written to
python manage.py invite_to_telegram
python manage.py send_due_notifications         # actually sends the emails
```

Teachers with no email address on file are listed at the end. For those, open each one in
the app, press **Send a connection link**, and paste the link into WhatsApp by hand.

Expect this to take a few weeks to reach everybody. It does not need to be complete —
anyone not connected keeps getting email, and the system does not care which.

## 5. On the server

The laptop uses `run_telegram_bot`, which asks Telegram for messages. The server should
use a **webhook** instead, where Telegram posts each message to the app as it arrives —
nothing extra has to be kept running, and it is instant.

After deploying, once:

```bash
python manage.py set_telegram_webhook
python manage.py set_telegram_webhook --show    # check it took
```

It refuses unless `SITE_BASE_URL` is an `https://` address, because Telegram will not
deliver to anything else.

Only one of the two may be active at a time. `run_telegram_bot` clears the webhook when it
starts, so if you run it on your laptop against the production bot, the server stops
receiving messages until you run `set_telegram_webhook` again. **Use a second bot for
testing** if you plan to experiment once the region is live — BotFather will happily give
you `isha_delhiup_test_bot`.

## 6. Keep the cron running

Nothing is sent until this runs, so it is the one thing that must be scheduled:

```bash
python manage.py send_due_notifications
```

Every five minutes is plenty. It is safe to run as often as you like and safe to miss —
it catches up on the next run. On Railway or Render this is a scheduled job; on a plain
server it is a `cron` line.

## What teachers can do

| They send | They get |
|---|---|
| `/start` | Connects them, the first time, using the link they were sent |
| `/schedule` | The programs they are confirmed for, soonest first |
| `/invitations` | Anything still waiting on their answer, with the buttons |
| `/away 12 Aug 2026 to 20 Aug 2026` | Records dates they cannot teach, so they stop being shortlisted |
| `/stop` | No more Telegram messages. Email continues |

Invitations arrive with **Accept** and **Decline** buttons. One tap answers; the message
is then rewritten with the outcome so it cannot be pressed twice.

## What to check when something looks wrong

| Symptom | Almost always |
|---|---|
| Nothing sends at all | The cron is not running. Try `send_due_notifications` by hand |
| One teacher gets email, others get Telegram | Correct — they have not connected yet |
| A message says "nobody to send to" | That person has neither an email address nor a chat account |
| The bot ignores everyone on the server | The webhook got cleared. `set_telegram_webhook --show` |
| "Connection link is not valid" | Links are single use. Send a fresh one |

**Settings → Message log** in the app shows every message: queued, sent, failed, and with
what error. That is the first place to look, not the terminal.

## Moving to WhatsApp later

Nothing above is specific to Telegram except this file and `core/channels/telegram.py`.
When Meta approves the region's WhatsApp Business account, the work is to fill in
`core/channels/whatsapp.py` and add `whatsapp` to the `channel-order` setting in the
admin. Every invitation, nudge, reminder and the accept/decline flow then work there too,
with no change to any of the scheduling logic — that was the point of
[ADR-0002](adr/0002-whatsapp-first-pluggable-chat.md).
