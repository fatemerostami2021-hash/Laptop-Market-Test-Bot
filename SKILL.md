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
- Run bot: `python -m app.main` (stop with Ctrl+C). Tests: `python -m pytest -q` (173 pass; `tests/conftest.py` forces dummy BOT_TOKEN and DATABASE_URL so tests never touch the real bot or database). Migrations: `alembic revision --autogenerate -m "..."` then `alembic upgrade head`; always read the generated file first.

## Code layout

```text
app/main.py                      dispatcher, /ping, includes the offers router
app/config.py                    loads BOT_TOKEN and DATABASE_URL from .env
app/bot/handlers/offers.py       Telegram side: logs every text message, asks if sender is admin, calls process_offer, replies
app/services/offer_parser.py     pure logic: detects an offer (>= 2 known labels) and validates fields
app/services/offer_flow.py       pure logic + DB: applies the rules, returns ACCEPTED / INVALID / LIMIT
app/services/offer_store.py      DB helpers: users, group settings, counting, finding duplicates, saving offers
app/services/enforcement.py      warnings and temporary mutes (DB only): apply_penalty
app/services/reports.py          report numbers (build_report) and Persian text with Jalali dates (format_report)
app/services/report_schedule.py  due_kinds, run_due_reports (exactly once via the report_log table), send_report_to_admins, report_loop
app/services/admin_settings.py   EDITABLE whitelist with ranges, parse_value, apply_change (+ audit row), confirmation tokens (in memory, 5 min, bound to the admin), history
app/services/admin_moderation.py find_user (reply, @username, id), warning_summary, record_unmute
app/services/profiles.py         validate_name / validate_business / normalize_phone (+ international format), get/save/delete_profile (delete keeps the user row and moderation history), format_profile
app/services/listings.py         statuses, BRANDS/RAM/STORAGE options, validators (parse_price, validate_contact...), fields_to_text, precheck and check_submission (format, hours, limit counted over offers AND listings, duplicates), create_listing (photo file_ids, max 4), cancel_listing
app/bot/handlers/listing.py      the guided form: FSM states choosing/typed/photos/confirm, callback_data `lb:<field>:<value>`, `ml:cancel:<id>`; unfinished forms live in memory, a listing is saved only after the summary is confirmed
app/bot/keyboards.py             persistent main menu (admins get an extra row), cancel/phone/business keyboards (all persistent so they do not fold away), button labels, main_menu_for
app/bot/handlers/menu.py         /start by role (new seller, registered seller, admin), unified /help, menu buttons (each clears any FSM state); registered BEFORE the profile router
app/bot/handlers/profile.py      private-chat registration FSM (consent -> name -> phone via Telegram contact button, own number only -> business), /register /profile /deleteprofile /cancel, /start invitation; handlers restricted to private chats
app/bot/commands.py              ADMIN_COMMANDS and the "/" menu: set_my_commands with AllChatAdministrators scope plus a per-admin private chat scope (at start-up and on /start); members get no menu
app/bot/admin.py                 is_chat_admin, is_admin_of_any_known_group, is_admin_of, find_group_for_private_chat, resolve_admin_chat, send_to_admin (answers privately, removes the command in the group, gives a Start link if the DM fails)
app/bot/handlers/admin_commands.py /help /settings /set /history /warnings /unmute and the confirm/cancel buttons
app/bot/handlers/reports.py      /start, /report, /weekly (router registered BEFORE the offers router in main.py)
app/db/base.py, models.py, session.py   SQLAlchemy base, tables users / offers / group_settings, async session
alembic/                         versioned schema changes (env.py reads DATABASE_URL from app.config)
tests/                           test_offer_parser.py (8), test_offer_flow.py (7, daily limit), test_offer_window.py (12, allowed hours), test_offer_duplicate.py (13, duplicates), test_enforcement.py (5, warnings and mutes in the DB), test_moderation_handler.py (9, Telegram side with fake messages), test_reports.py (8), test_report_schedule.py (9), test_report_commands.py (8), test_admin_settings.py (15, settings and moderation lookups), test_admin_commands.py (15, handlers with fake Telegram objects), test_commands_menu.py (4, command menu), test_profiles.py (7, profile validation and storage), test_profile_flow.py (14, registration FSM and /user), test_menu.py (11, /start by role, /help, main menu buttons), test_listings.py (17, listing validation, rules, storage), test_listing_flow.py (13, the guided form); helpers.py has fake messages, `tehran(hour, minute)` and an in-memory SQLite scenario runner
README.md, docs/LEARNING.md      Persian project description (client demo) and learning notes; update after every step
```

Principle: rule logic stays separate from Telegram (easier to test, reusable by the future web panel). If the database fails, the bot still answers using the format check alone.

## Agreed rules (the hypothetical client spec)

- Offer template fields: برند (brand), مدل (model), رم (RAM), حافظه (storage), قیمت (price), وضعیت (condition: نو / استوک), تماس (contact: Iranian mobile or @telegram_id).
- One offer per user per day. A "day" is the calendar day in the group's timezone (Asia/Tehran, UTC+3:30, no DST), not UTC. Only accepted offers use up the quota; invalid-format offers do not.
- Offers allowed only 10:00 to 21:59 Iran time, i.e. start hour inclusive, end hour exclusive (columns `offer_start_hour` = 10, `offer_end_hour` = 22 in group_settings; start > end means a window across midnight, start == end means always open). The hour is taken from `message.date` converted to the group's timezone. An offer outside the window is rejected with a reply and does not use up the daily quota. Rule order: format, hours, daily limit, duplicate.
- Duplicate offer: same user, same group, same fingerprint (sha256 of normalized brand, model, RAM, storage, price digits, condition; contact is NOT included) among ACCEPTED offers in the last `duplicate_window_days` days (default 7, counting today; 0 turns the check off). Another seller with the same model and price is not a duplicate. A rejected duplicate does not use the daily quota. The limit check comes first, so a same-day repeat with limit 1 says "limit"; with limit 2 it says "duplicate". Admins are exempt. Known limits: "45 million" in words is not equal to 45000000, and offers saved before step 5 have no fingerprint.
- Violating messages are deleted with a reason told to the user; three warnings lead to a temporary restriction; admins are exempt.
- Everything configurable lives in `group_settings` (per group, row created on first offer): timezone, offer_start_hour, offer_end_hour, max_offers_per_day (1), max_warnings (3), exempt_admins (true), duplicate_window_days (7), reports_enabled (true), report_hour (23), enforce_rules (false = observation mode), mute_hours (24).
- Enforcement (step 6): a rejected offer in a GROUP, from a non-exempt user, that was saved in the DB, in enforce mode: record a warning first, then delete the message, send a mention notice (not a reply, the original is gone) that deletes itself after 120 s; at max_warnings the user is muted for mute_hours through Telegram's `until_date` (no own timers), the active warnings are switched to `active = false` (history kept) and the counter restarts. Observation mode (default) only says what it would do and writes nothing. Admins, private chats and offers that could not be saved are never punished. Failures of delete or mute are logged and the notice says honestly what could not be done. Tables `warnings` and `restrictions`.
- Admin commands (step 8): admin-only (members get NO answer), answers are private, group command message is deleted. /settings, /set name value (only names in EDITABLE, each validated: max_offers_per_day 1-20, offer_start_hour and offer_end_hour 0-24, duplicate_window_days 0-60, max_warnings 1-10, mute_hours 1-720, report_hour 0-23, booleans on/off/روشن/خاموش; timezone is deliberately NOT editable), /history (table `admin_actions`: who, when, `name: old -> new`), /warnings @name or reply, /unmute @name or reply (Telegram first, DB only if Telegram succeeded; restores the group's default permissions; clears active warnings). `/set enforce_rules on` needs a button confirmation (valid 5 minutes, only for that admin, admin status re-checked when pressed); off needs none. In a private chat the commands work when exactly one group is known.
- Reports (step 7): numbers per group for the day or the last 7 days in Iran time (accepted, rejected by `offers.reject_code` = invalid / outside_hours / limit / duplicate, active users, warnings, mutes, top 3 users by rejected offers), Jalali dates. They are PRIVATE: sent as DMs to the group's human admins who pressed Start in the private chat. Automatic: every minute a loop checks whether the Iran-time hour is >= `report_hour` (23); daily every day, weekly (Saturday to Friday) also on Fridays; written to `report_log` first (unique chat, kind, day) so each is sent at most once, even after a restart or with two bot copies. On demand: admins send /report or /weekly in the group (answer arrives privately, or a Start link if they never started the bot) or in the private chat when exactly one group is known. Never hard-code the group id (it changes if the group becomes a supergroup).
- `offers.is_valid` means ACCEPTED (format ok AND all rules passed); `reject_reason` holds the Persian reason.

## Progress

Done and verified on her machine: bot skeleton, `/ping`, step 1 (offer detection and validation), step 2 (PostgreSQL tables through Alembic, offers and users saved with Persian reject reasons), step 3 (one offer per user per day, verified live in the group: first offer accepted, second from the same user rejected with the daily-limit message, incomplete offers do not use the quota).

Step 4 (allowed hours): pushed (commit 3ccafe1). Live check done in part: an offer outside the window was rejected with the Persian reason stored; the rest is covered by tests. No migration was needed.

Step 5 (duplicate offers): verified live and pushed (commit 2c6700f, includes the third Alembic migration).

Step 6 (warnings, deletion, mutes): pushed (commit 257713f) and verified live in the test group with her own owner account (exempt_admins off, enforce_rules on): offers deleted, notices "اخطار n از 3" sent, warnings table filled, after the third warning the 3 warnings became inactive and a restrictions row was written. NOT verified live: a real mute (an owner cannot be muted, the test group is still a normal group and no second account was available; the migration `563f2cdaf3ce` is applied). Her family member's account was removed from the test group.

Step 7 (reports): delivered as `telegram-group-bot-step7.zip`, migration applied. Verified live: `/start` in the private chat and `/report` in the group (report in Persian with Jalali date; old offers show as "نامشخص" because they have no reject_code). NOT yet verified live: the automatic report (set `report_hour = 0`, expect a daily and, on a Friday, a weekly report within a minute, `delivered = 1` in `report_log`, nothing new after a restart) and the commit of step 7.

Step 8 (admin commands) and the command menu patch: applied on her machine (migration `85c5c8763b15` for `admin_actions`, tests passed, the automatic daily report arrived on its own at 09:42 Iran time with `report_hour = 0`). Live test of the commands themselves (/help, /settings, /set, /history, /warnings, the enforce_rules confirmation button) and the menu, and resetting `report_hour` to 23, were still to confirm; the commit of steps 8 and the menu is also pending (step 7 was already pushed, commit c2d7eaf).

Step 10 (listing with photos): code, 31 new tests (173 in total) and updated README, LEARNING.md and PRODUCT-SPEC.md were delivered as `telegram-group-bot-step10.zip`. It needs a NEW migration (expect 5 "Detected" lines: tables `listings` and `listing_photos` plus three indexes). A listing is saved as `pending_payment` (payment is step 11); the main menu now has "➕ ثبت آگهی" and "📋 آگهی‌های من", and commands newlisting and mylistings. Pitfall: in callback handlers `callback.message.from_user` is the bot, use `callback.from_user`. UX rebuild after her feedback (she did not see the phone button, wanted Start and Profile visible next to the Menu button): `telegram-group-bot-step9-ux.zip` adds the persistent main menu, role-aware /start, unified /help, progress and cancel buttons in the registration, inline edit/delete buttons on the profile, a command menu for everyone in private chats and a combined one for admins (142 tests, no migration). Router order in main.py: reports, admin_commands, menu, profile, offers. Step 9 (seller profile): code, 21 new tests (134 in total) and `docs/PRODUCT-SPEC.md` were delivered as `telegram-group-bot-step9.zip`. It needs a NEW Alembic migration (expect 1 "Detected" line: table `profiles`). Live test plan: in the PRIVATE chat with the bot `/start` (a registration button appears), consent, name, the "share my number" button (a typed number must be refused), business name or "بدون نام فروشگاه", `/profile`, `/register` again to overwrite, `/cancel` in the middle, `/deleteprofile` with the confirmation; in the group `/register` must do nothing; then `/user @name` as an admin and `select * from admin_actions;` shows `view_profile`. Her owner account is an admin and can also register as a seller.

Security to-do she has not done yet: revoke and replace the bot token in BotFather (a screenshot of `.env` showed most of it) and change the `laptopbot` database password (`\password laptopbot` as the postgres user, then edit `.env` in the VS Code editor, not with Ctrl+V in the terminal). The password also appeared in the chat in the past.

## Roadmap (one step at a time, test each before the next, commit after each)

Phase 1, group management (the client's explicit v1 list):

1. to 5. DONE and verified live: format validation, database, one offer per day, allowed hours, duplicate offers.
6. DONE and verified live (except a real mute): warnings, deletion, temporary mutes, observation mode.
7. DONE in code (see Progress): daily and weekly reports; live test pending.
8. DONE in code (see Progress): admin commands; live test pending. Phase 1 is complete once steps 7 and 8 are verified live.

Phase 2, marketplace. She asked me to act as the product owner (no contact with the client), so the decisions are made and written in `docs/PRODUCT-SPEC.md` (read it before working on phase 2): destination is a NEW channel where the bot is the only publisher (group stays for chat with the phase 1 rules); fee per listing with amount and instructions in group_settings (0 skips payment); manual card-to-card with a receipt photo and admin approval (no gateway yet); 1 to 4 Telegram photos, only `file_id`s stored; any group admin approves in one review step (payment and content) with buttons, rejection with a reason, all audited in `admin_actions`; phase 1 rules (format, hours, daily limit, duplicates) apply at submission time in the private chat, without warnings or deletion there; profile required before the first listing; seller's phone and name are never published (the listing's own contact field is); sellers close a listing with "sold" which edits the channel post. Listing statuses: draft, pending_payment, pending_review, published, rejected, cancelled, sold, expired (drafts expire after 24 h, max 3 open drafts per user). Keep personal data minimal, never store card numbers, never print phone numbers in logs.

9. DONE in code (see Progress): seller profile, `/user` for admins with an access log; live test pending.
10. DONE in code (see Progress): guided form, photos, rules before starting and again at confirmation, /mylistings; live test pending. Original plan was: offer submission in the private chat: same text template (reuse the parser), then 1 to 4 photos (albums arrive as several messages with the same `media_group_id`, collect them), summary and confirmation, rules at submission, draft stored in the DB (new tables, e.g. listings and listing_photos), 24 h expiry, max 3 open drafts.
11. Payment and review: fee and instructions from group_settings, receipt photo (+ optional tracking text), review message to admins with the listing album, receipt and approve or reject buttons, rejection reasons, reminders after 24 h; never store card numbers.
12. Publishing: the bot posts an album with a caption in the channel (the channel id goes in group_settings; the bot must be a channel admin with the post-messages right), stores the message ids, retries failures without losing the listing, /mylistings with a "sold" button that edits the post.
13. Web admin panel (React or Next.js frontend, possibly on Vercel; the bot, API and database stay on a server): secure admin login, listings, users, approve and reject, same audit trail.
14. Docker, VPS deployment (the bot must run 24/7, not on Vercel), database backups, README and handover docs; make the repo Private; ITook Trade only when their API docs exist.

## Working protocol

- Reply in Persian (she dictates, so expect typos and mixed languages); commands in Git Bash code blocks.
- She gets confused easily with many commands at once: explain what will happen and why first, then give numbered steps, and ask her to paste the terminal output back.
- Deliver code updates as a zip with ALL changed folders and the apply command. She saves the zip inside the project folder, so use: `python -m zipfile -e <file>.zip .` then `rm <file>.zip`. Do not ship `alembic/versions` or `.env`; she generates migrations herself so the file matches her PostgreSQL.
- Test code in the container before handing it over, but say clearly when something was only tested on SQLite and not yet on her PostgreSQL.
- Rules first, then code. Fixed deterministic rules, no AI for offer validation in v1.
- Before a real new project: remind which skills from her skills reference list and which MCP servers (frontend, backend, database) fit, explaining what each is and why first. For this project: Addy Osmani Agent Skills (spec and planning), PostgreSQL MCP (test database only), GitHub MCP, later Playwright CLI/MCP and Claude Security for the panel phase.
- Never ask her to paste a token or password. Privacy: store as little personal data as possible; no card numbers. Warn before screenshots that show tokens. Never run destructive moderation (delete or ban) in a group with real people.

## Pitfalls already hit (do not repeat)

- `TelegramConflictError: terminated by other getUpdates request` means two copies of the bot run at the same time (an old terminal still running): stop the others with Ctrl+C or close the terminals. Test messages sent from her OWNER account are never moderated (admins are exempt, and an owner cannot be muted by anyone); for moderation tests set `exempt_admins = false` for that group.
- In aiogram the first matching handler wins and the offers handler matches every text message: command routers must be included before it.
- Never show `.env` in screenshots or paste tokens and passwords in the chat; if it happens, rotate them.

- VS Code opens PowerShell by default and `psql` is not on its PATH: switch the terminal to Git Bash (Terminal: Select Default Profile). Pasting two commands into one line glued them together once (`pytest -qalembic ...`): give commands one at a time.
- Moderation facts: a bot cannot mute members of a normal group (only supergroups), cannot mute admins or the owner, and cannot reply to a message it just deleted; converting a group to a supergroup changes its chat id (the old group_settings row stays behind).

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
