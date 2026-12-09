---
name: laptop-market-bot
description: Project context, agreed rules, environment facts, current progress and working protocol for Fatemeh's Telegram group-moderation bot (Python + aiogram + PostgreSQL) for a laptop-market group. Make sure to use this skill whenever the user mentions the laptop market bot, telegram-group-bot, Laptop-Market-Test-Bot, @fr_laptop_market_test_bot, the ITook / آیتوک proposal, offer validation, one-offer-per-day, offer time window, warnings/violations, group_settings, alembic migrations for this project, or asks to continue this Telegram bot work, even if she does not name the project.
---

# Laptop Market Telegram Bot

## What this project is

A practice build, done as if it were a real project, of a Telegram group-management bot. It mirrors a real freelance proposal from ITook Atlas Middle East: a specialist Telegram group of about 1200 active members in the laptop market, to be managed by a custom bot, with room to grow into a trading platform (link to "ITook Trade" later).

Client's first-version wishes: group time scheduling, daily offer hours, one offer per user per day, blocking unauthorized and duplicate messages, offer format validation, warning and violation system, daily and weekly reports, an admin web panel, a durable database, extensibility. Suggested stack: Python, aiogram, PostgreSQL, web panel. They also want full source, documentation, and support.

Purpose for Fatemeh: (1) a demo she can show the client, (2) learning material, because she is learning Python, aiogram, SQLAlchemy and Alembic while building. Honest framing for the proposal: no prior Telegram moderation-bot portfolio; related experience is n8n automations with a Telegram notification bot, PostgreSQL/Express/React projects and admin panels. Do not overpromise: phase the work (analysis, MVP bot, panel, ITook integration) and quote no fixed price for ITook integration without their API docs.

## Environment (verified)

- Windows, Git Bash (always bash commands, never PowerShell), VS Code. Project folder `D:\telegram-group-bot` (Git Bash: `/d/telegram-group-bot`). Activate venv: `source venv/Scripts/activate`.
- Python 3.14, aiogram 3.34, SQLAlchemy 2.1 (async), asyncpg, Alembic, tzdata, python-dotenv, pytest, aiosqlite (tests only). Install SQLAlchemy as `sqlalchemy[asyncio]`, otherwise `greenlet` is missing (this broke `alembic` once).
- PostgreSQL 18 runs locally (Docker is NOT installed; install it only at the deployment step). Database `laptop_market_bot`, user `laptopbot`. Her server also holds databases of other projects (coachhub, dental3d, dental_db, ezone, fitness_coach, kimia_hypermarket): never touch them.
- `.env` (project root, never in git) holds `BOT_TOKEN` and `DATABASE_URL=postgresql+asyncpg://laptopbot:<password>@localhost:5432/laptop_market_bot`.
- psql from Git Bash: use `-h 127.0.0.1`, not `localhost` (localhost tries IPv6 first and fails with Permission denied). To avoid retyping the password in a terminal session: `read -s -p "DB password: " PGPASSWORD; echo; export PGPASSWORD`.
- Bot `@fr_laptop_market_test_bot` ("Laptop Market Test Bot"): privacy mode DISABLED, admin (delete messages, ban users; add-new-admins stays off) in the private test group "تست ربات بازار لپتاپ" (chat id -5506481659, only Fatemeh and the bot). Fatemeh is the group owner, so she counts as admin.
- GitHub: `fatemerostami2021-hash/Laptop-Market-Test-Bot`, branch `main`, public for now (make it Private once real client logic is in). Commits so far: skeleton, step 1, step 2, step 3 (a189019).
- Run bot: `python -m app.main` (stop with Ctrl+C). Tests: `python -m pytest -q` (27 pass). Migrations: `alembic revision --autogenerate -m "..."` then `alembic upgrade head`; always read the generated file first.

## Code layout

```text
app/main.py                      dispatcher, /ping, includes the offers router
app/config.py                    loads BOT_TOKEN and DATABASE_URL from .env
app/bot/handlers/offers.py       Telegram side: logs every text message, asks if sender is admin, calls process_offer, replies
app/services/offer_parser.py     pure logic: detects an offer (>= 2 known labels) and validates fields
app/services/offer_flow.py       pure logic + DB: applies the rules, returns ACCEPTED / INVALID / LIMIT
app/services/offer_store.py      DB helpers: users, group settings, counting, saving offers
app/db/base.py, models.py, session.py   SQLAlchemy base, tables users / offers / group_settings, async session
alembic/                         versioned schema changes (env.py reads DATABASE_URL from app.config)
tests/                           test_offer_parser.py (8), test_offer_flow.py (7, daily limit), test_offer_window.py (12, allowed hours); helpers.py has fake messages, `tehran(hour, minute)` and an in-memory SQLite scenario runner
README.md, docs/LEARNING.md      Persian project description (client demo) and learning notes; update after every step
```

Principle: rule logic stays separate from Telegram (easier to test, reusable by the future web panel). If the database fails, the bot still answers using the format check alone.

## Agreed rules (the hypothetical client spec)

- Offer template fields: برند (brand), مدل (model), رم (RAM), حافظه (storage), قیمت (price), وضعیت (condition: نو / استوک), تماس (contact: Iranian mobile or @telegram_id).
- One offer per user per day. A "day" is the calendar day in the group's timezone (Asia/Tehran, UTC+3:30, no DST), not UTC. Only accepted offers use up the quota; invalid-format offers do not.
- Offers allowed only 10:00 to 21:59 Iran time, i.e. start hour inclusive, end hour exclusive (columns `offer_start_hour` = 10, `offer_end_hour` = 22 in group_settings; start > end means a window across midnight, start == end means always open). The hour is taken from `message.date` converted to the group's timezone. An offer outside the window is rejected with a reply and does not use up the daily quota. Rule order: format, hours, daily limit.
- Violating messages are deleted with a reason told to the user; three warnings lead to a temporary restriction; admins are exempt.
- Everything configurable lives in `group_settings` (per group, row created on first offer): timezone, offer_start_hour, offer_end_hour, max_offers_per_day (1), max_warnings (3), exempt_admins (true). Never hard-code the group id (it changes if the group becomes a supergroup).
- `offers.is_valid` means ACCEPTED (format ok AND all rules passed); `reject_reason` holds the Persian reason.

## Progress

Done and verified on her machine: bot skeleton, `/ping`, step 1 (offer detection and validation), step 2 (PostgreSQL tables through Alembic, offers and users saved with Persian reject reasons), step 3 (one offer per user per day, verified live in the group: first offer accepted, second from the same user rejected with the daily-limit message, incomplete offers do not use the quota).

Step 4 (allowed hours): code, 12 tests (27 in total) and updated README, LEARNING.md were delivered as `telegram-group-bot-step4.zip` and tested only on SQLite so far. No migration is needed (the hour columns already existed). Live test still open: run the bot once, `delete from offers;`, `update group_settings set exempt_admins = false, offer_start_hour = 0, offer_end_hour = 1;`, send a valid offer (expect the "⏰ ارسال آفر فقط از ساعت ..." reply), then `update group_settings set offer_end_hour = 24;`, send the same offer (accepted, because the rejected one did not use the quota) and again (⛔ daily limit); finally restore `offer_start_hour = 10, offer_end_hour = 22, exempt_admins = true`. Messages sent while the bot was off are delivered when it starts, so wait for each reply before sending the next message, and compare `offer_date` in the table (it follows the message time, not the processing time).

## Roadmap (one step at a time, test each before the next, commit after each)

4. DONE in code (see Progress): allowed hours from group_settings; live test pending.
5. Duplicate offer detection (next): decide what counts as a duplicate (same normalized text? same brand + model + price?), probably per user and per day or last N days; store a normalized fingerprint column (needs a new Alembic migration, autogenerate on her machine); a duplicate does not use up the daily quota; place it in the rule order after hours and before the daily limit, or decide with her.
6. Violations and warnings tables, message deletion, temporary restriction after the max warnings (first real destructive step: test only in the private test group, ideally with a second account).
7. Daily and weekly reports.
8. Admin commands inside Telegram (view and change group_settings without psql).
9. Web admin panel (React or Next.js frontend, possibly on Vercel; the bot and database stay on a server).
10. Docker, VPS deployment (the bot must run 24/7, not on Vercel), README and handover docs; ITook Trade integration only when their API docs exist; make the repo Private.

## Working protocol

- Reply in Persian (she dictates, so expect typos and mixed languages); commands in Git Bash code blocks.
- She gets confused easily with many commands at once: explain what will happen and why first, then give numbered steps, and ask her to paste the terminal output back.
- Deliver code updates as a zip with ALL changed folders and the apply command. She saves the zip inside the project folder, so use: `python -m zipfile -e <file>.zip .` then `rm <file>.zip`. Do not ship `alembic/versions` or `.env`; she generates migrations herself so the file matches her PostgreSQL.
- Test code in the container before handing it over, but say clearly when something was only tested on SQLite and not yet on her PostgreSQL.
- Rules first, then code. Fixed deterministic rules, no AI for offer validation in v1.
- Before a real new project: remind which skills from her skills reference list and which MCP servers (frontend, backend, database) fit, explaining what each is and why first. For this project: Addy Osmani Agent Skills (spec and planning), PostgreSQL MCP (test database only), GitHub MCP, later Playwright CLI/MCP and Claude Security for the panel phase.
- Never ask her to paste a token or password. Warn before screenshots that show tokens. Never run destructive moderation (delete or ban) in a group with real people.

## Pitfalls already hit (do not repeat)

- Each new terminal window loses `PGPASSWORD` and the activated venv: re-run both. Give psql commands one at a time (two commands in one paste ask for the password twice and the second can fail silently).
- A test offer that shows an old date or a late reply was usually sent while the bot was off; the table's `offer_date` shows the message day, not the day it was processed.

- Pasting into Git Bash can add `[200~` / `~` markers: run `bind 'set enable-bracketed-paste off'`, or use right-click Paste. Ctrl+V once added an invisible 0x16 character to the token (symptom: aiogram `TelegramNotFound: Not Found`); check length and format without printing the token.
- `pip freeze` output once ended up in `app/config.py`; a stray file `requirements.txtcat` came from a mistyped command: check `head` of generated files and `git status --short` before every commit.
- BotFather privacy must be Disabled and the bot must be admin, otherwise it only sees commands. A bot also used by n8n (webhook) conflicts with polling: use a separate bot.
- In psql, `\password` takes only the user name (`\password laptopbot`) and asks for the password itself; text typed after the prompt `postgres=#` is treated as SQL. Commands need a trailing `;`. `\r` clears a stuck query, `q` leaves a `-- More --` list, `\q` exits psql. Passwords typed into the chat must be changed.
- `psql ... -h localhost` can fail with IPv6 `Permission denied`; use 127.0.0.1. `fe_sendauth: no password supplied` means the password was left empty.
- `alembic` failing with "requires greenlet": `pip install greenlet` (or install `sqlalchemy[asyncio]`).
- `update group_settings` returning `UPDATE 0` means the row does not exist yet: it is created when the bot processes its first offer in that group.
- Telegram messages sent while the bot is off are delivered on the next start.
- Autogenerated migrations differ per database (SQLite `sa.text('1')`, PostgreSQL `sa.text('true')`): never copy a migration file from the chat; autogenerate on her machine.

## Keeping this skill current

After every finished step: update "Progress" and "Roadmap" here, the status table in README.md and the notes in docs/LEARNING.md, and add any new pitfall.
