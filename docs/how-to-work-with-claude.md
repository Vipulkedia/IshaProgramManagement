# How to work with Claude on this project

A short guide for Praful. Plain words. Read it once. Keep it handy.

---

## 1. What Claude remembers, and what it forgets

Each new session starts with a blank head. Claude does **not** remember your last chat.

But three things carry over on their own:

- **Memory notes.** Claude keeps short notes about you and this project. It reads them at the start of every session. You do not need to do anything.
- **The project files.** The code, the database, and the docs in the `docs` folder. These are the real record of what was built.
- **The roadmap.** [roadmap.md](roadmap.md) says what is done and what is left.

So you do **not** need to re-explain the whole project. You also do **not** need to say "absorb everything first." That wastes time. Claude will read what it needs for the task.

---

## 2. How to start a new session

Go straight to the task. Give it one or two lines of context.

**Good start:**

> "Next task: remove the test logins before go-live. Check the roadmap and memory first."

> "I've put the updated program Excel in the project folder. It's called X. Use it to fix the data gaps."

> "The centre rep at Noida says the reminder email came twice. Find out why."

**What makes a good start:**

1. **Say the task in one sentence.** What you want done, not how.
2. **Name any new file.** If you added a file, say its name and where it is.
3. **Say who it's for.** For example, "this is for the regional coordinator."
4. **Say what "done" looks like.** For example, "I want to see it working on my screen."

**When to ask Claude to read first:** only for big jumps. For example, after a long break, or before starting a whole new part (like Part-time Ishanga scheduling). Then say:

> "Before we start, read the roadmap and the part-time Ishanga docs. Tell me in 5 lines where we stand. Then wait."

That gives you a quick check that Claude has the right picture.

---

## 3. One topic per session

- Keep each session to **one topic**. A topic can have many small steps.
- When you switch to an unrelated topic, start a **new session** (or type `/clear`). Long, mixed sessions get muddled.
- If a session runs very long, Claude squeezes the old part into a summary. That is fine. But details can get lost. A fresh session is cleaner.

---

## 4. How to end a session

Before you close, say this:

> "Wrap up. Save anything important to memory. Update the roadmap. Commit and push."

This does three things:

- Claude writes down what changed, so the next session knows.
- The roadmap stays true.
- Your work is saved to GitHub. If your laptop breaks, nothing is lost.

If Claude started a program that must keep running (like the Telegram bot), it stops when the session ends. Next time, ask Claude to start it again.

---

## 5. Giving instructions

- **Plain English is perfect.** Keep doing what you are doing.
- **Describe the problem, not the fix.** "Teachers get too many reminders" is better than "change the reminder to 3 days."
- **One change at a time is safer** for big things. Small things can go in a batch.
- **Ask for a picture.** Say "show me on screen" or "give me a sample message." Seeing beats reading.
- **If Claude asks a question, it's because the choice is yours.** Pick one. If you don't know, say "you pick and tell me why."
- **Correct Claude freely.** If it got something wrong, say so. Add "remember this" if it should never happen again.

---

## 6. Safety rules (these protect your real data)

Claude already follows these. Know them so you can spot a slip.

1. **Backups before big changes.** Before changing the real database, Claude makes a copy. You will see files named `db.sqlite3.backup-before-...`. Don't delete them yet.
2. **Real vs practice.** `db.sqlite3` is the real data. `db.sqlite3.TEST-SANDBOX` is for demos. Only one runs at a time. If you want a demo, say "switch to the sandbox."
3. **No real messages until email is set up.** The sender must not run on real data while email is not connected. Otherwise messages get marked "sent" but never go out.
4. **Never paste passwords or tokens in chat.** Put them in the `.env` file yourself. Claude will tell you exactly where.
5. **Ask before anything that reaches real people.** Sending invites, emails, or Telegram messages to real teachers should always be your call.

---

## 7. Data files (your Excel sheets)

- `Final mappings.xlsx` is the **source of truth** for the program catalog. If you change it, tell Claude, and it will apply the changes.
- When you send an updated program Excel, give it a **clear new name** (with a date). Don't overwrite the old one.
- Claude does not edit your Excel files in place. It makes a new copy, so your original stays safe.

---

## 8. Road to go-live

Ask Claude for these one session at a time. The roadmap has the full list.

1. **Load the updated program data** (from your new Excel). This fixes the empty teacher slots and the old programs to close.
2. **Close past programs** using `data/archive/Past programs to close.xlsx` once you've marked each one Ran or Never happened.
3. **Connect real email** (needs a Gmail app password from you, put into `.env`).
4. **Remove the test logins** (`praful.cr` and `praful.teacher`).
5. **Put it on a server** so it runs all the time, not just on your laptop.
6. **Switch the Telegram bot** to server mode, so it never needs restarting.
7. **Invite real teachers** to the bot and the site. Start with a small group.
8. **Watch the first two weeks** closely. Report anything odd straight away.

A good opener for that stretch:

> "We're heading to go-live. Look at the roadmap and list the go-live steps in order. Tell me which one we should do today."

---

## 9. Handy phrases

| You want to... | Say |
|---|---|
| Check where things stand | "Where do we stand? 5 lines." |
| See it working | "Run it and show me." |
| Try something safely | "Do this in the sandbox first." |
| Undo a mistake | "Undo that last change." |
| Save your work | "Commit and push." |
| Make Claude remember | "Remember this for next time." |
| Get a simple answer | "Give me one recommendation, not options." |
| Share with someone | "Write this up for the regional coordinator." |
| Stress-test an idea | "Grill me on this plan." |

---

## 10. If something goes wrong

- **The site won't open:** say "start the site." It may just not be running.
- **The bot doesn't reply:** say "restart the Telegram bot." Two copies running at once is a common cause.
- **Data looks wrong:** say what you see and where. Don't try to fix it by hand in the admin screen first.
- **Claude seems confused:** start a fresh session with a clear one-line task.
