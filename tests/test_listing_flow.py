"""The guided listing form (step 10), with fake Telegram objects."""
import asyncio
import datetime as dt
from types import SimpleNamespace as NS

from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.base import StorageKey
from aiogram.fsm.storage.memory import MemoryStorage
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.bot import keyboards as kb
from app.bot.handlers import listing, menu, payments as payment_handlers
from app.db.base import Base
from app.db.models import GroupSettings, Listing
from app.services import listings as ls
from app.services import profiles
from tests.helpers import CHAT, NOON, tehran

SELLER, ADMIN = 100, 7


class FakeBot:
    def __init__(self, admins=(ADMIN,)):
        self.admins = set(admins)

    async def get_chat_member(self, chat_id, user_id):
        return NS(status="administrator" if user_id in self.admins else "member")


class Chat:
    """One seller's private conversation: fake messages and callbacks plus everything the bot said."""

    def __init__(self, user_id=SELLER):
        self.user_id = user_id
        self.bot = FakeBot()
        self.state = FSMContext(
            storage=MemoryStorage(), key=StorageKey(bot_id=1, chat_id=user_id, user_id=user_id)
        )
        self.sent = []    # (text, reply_markup)
        self.albums = []  # lists of InputMediaPhoto

    def _msg(self, **kwargs):
        talk = self
        base = dict(
            text=None, photo=None, media_group_id=None, document=None, date=NOON, bot=self.bot,
            chat=NS(type="private", id=self.user_id),
            from_user=NS(id=self.user_id, username=f"u{self.user_id}", full_name="Seller"),
        )
        base.update(kwargs)
        msg = NS(**base)

        async def answer(text, reply_markup=None, **kw):
            talk.sent.append((text, reply_markup))

        async def answer_media_group(media, **kw):
            talk.albums.append(media)

        msg.answer, msg.answer_media_group = answer, answer_media_group
        return msg

    def text(self, text):
        return self._msg(text=text)

    def photo(self, file_id, group=None):
        return self._msg(photo=[NS(file_id="thumb-" + file_id), NS(file_id=file_id)], media_group_id=group)

    def document(self):
        return self._msg(document=NS(file_id="doc"))

    def callback(self, data):
        talk = self
        outer = NS(data=data, from_user=self._msg().from_user, message=self._msg(), bot=self.bot, alerts=[])

        async def answer(text=None, show_alert=False):
            outer.alerts.append(text)

        outer.answer = answer
        return outer

    @property
    def last(self):
        return self.sent[-1][0]

    @property
    def last_markup(self):
        return self.sent[-1][1]


def run(body, monkeypatch, when=NOON, profile=True, group=True, **settings):
    async def go():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        factory = async_sessionmaker(engine, expire_on_commit=False)
        async with factory() as s:
            if group:
                settings.setdefault("listing_fee_toman", 250_000)
                s.add(GroupSettings(chat_id=CHAT, **settings))
            if profile:
                await profiles.save_profile(
                    s, NS(id=SELLER, username="u100", full_name="Seller"), "فاطمه", "+989121234567", None,
                    dt.datetime(2026, 12, 14, tzinfo=dt.timezone.utc),
                )
            await s.commit()
        for module in (listing, menu):
            monkeypatch.setattr(module, "SessionLocal", factory)
        clock = {"now": when}
        monkeypatch.setattr(listing, "utcnow", lambda: clock["now"])
        try:
            return await body(factory, clock)
        finally:
            await engine.dispose()

    return asyncio.run(go())


def buttons_of(markup):
    return [b.callback_data for row in markup.inline_keyboard for b in row]


async def fill_form(chat, brand_index=2, model="ZenBook 14"):
    """Walks through every step with the normal answers and stops at the photo step."""
    await listing.start_listing(chat.text("/newlisting"), chat.state)
    await listing.on_choice(chat.callback("lb:category:laptop"), chat.state)
    await listing.on_choice(chat.callback(f"lb:brand:{brand_index}"), chat.state)
    await listing.on_typed(chat.text(model), chat.state)
    await listing.on_choice(chat.callback("lb:ram:2"), chat.state)
    await listing.on_choice(chat.callback("lb:storage:2"), chat.state)
    await listing.on_typed(chat.text("۴۱٬۰۰۰٬۰۰۰"), chat.state)
    await listing.on_choice(chat.callback("lb:condition:new"), chat.state)
    await listing.on_choice(chat.callback("lb:contact:profile"), chat.state)


async def count_listings(factory):
    async with factory() as s:
        return await s.scalar(select(func.count()).select_from(Listing))


# ---- the whole journey ------------------------------------------------------------------------------------
def test_a_seller_can_submit_a_listing_with_photos(monkeypatch):
    async def body(factory, clock):
        chat = Chat()
        await listing.start_listing(chat.text("/newlisting"), chat.state)
        await listing.on_choice(chat.callback("lb:category:laptop"), chat.state)
        assert "مرحله 1 از 8" in chat.sent[-1][0] and "lb:brand:other" in buttons_of(chat.last_markup)
        await fill_form(chat)
        assert "مرحله 8 از 8" in chat.last and chat.last_markup.keyboard[0][0].text == kb.BTN_PHOTOS_DONE

        await listing.on_photo(chat.photo("A"), chat.state)
        assert "عکس 1 از 4" in chat.last
        await listing.on_photo(chat.photo("B"), chat.state)
        await listing.on_photos_done(chat.text(kb.BTN_PHOTOS_DONE), chat.state)

        (album,) = chat.albums
        assert [m.media for m in album] == ["A", "B"]
        assert album[0].caption and "Dell ZenBook 14" in album[0].caption and "41,000,000" in album[0].caption
        assert album[1].caption is None  # only the first picture of an album carries the text
        assert buttons_of(chat.last_markup) == ["lb:ok", "lb:restart", "lb:cancel"]

        await listing.on_confirm(chat.callback("lb:ok"), chat.state)
        assert "آگهی #1 ثبت شد" in chat.sent[-2][0]
        assert "ارسال رسید" in chat.last and "pay:receipt:1" in buttons_of(chat.last_markup)
        assert kb.BTN_NEW_LISTING in [b.text for row in chat.sent[-2][1].keyboard for b in row]
        async with factory() as s:
            row = await s.scalar(select(Listing))
            await s.refresh(row, ["photos"])
        assert row.status == ls.PENDING_PAYMENT and row.fields["contact"] == "09121234567"
        assert row.fields["brand"] == "Dell" and row.fields["price"] == 41_000_000
        assert [p.file_id for p in row.photos] == ["A", "B"]
        assert await chat.state.get_state() is None

    run(body, monkeypatch)


def test_zero_fee_moves_listing_directly_to_private_review_queue(monkeypatch):
    notified = []

    async def fake_notify(bot, listing_id, session_factory):
        notified.append(listing_id)
        return 1

    monkeypatch.setattr(payment_handlers, "notify_reviewers", fake_notify)

    async def body(factory, clock):
        chat = Chat()
        await fill_form(chat)
        await listing.on_photo(chat.photo("A"), chat.state)
        await listing.on_photos_done(chat.text(kb.BTN_PHOTOS_DONE), chat.state)
        await listing.on_confirm(chat.callback("lb:ok"), chat.state)
        async with factory() as session:
            row = await session.scalar(select(Listing))
            assert row.status == "pending_review"
        assert "هزینه درج صفر است" in chat.last
        assert notified == [1]

    run(body, monkeypatch, listing_fee_toman=0)


# ---- refusing before the form ------------------------------------------------------------------------------
def test_a_seller_without_a_profile_is_sent_to_register(monkeypatch):
    async def body(factory, clock):
        chat = Chat()
        await listing.start_listing(chat.text("/newlisting"), chat.state)
        assert buttons_of(chat.last_markup) == ["reg:start"] and await chat.state.get_state() is None

    run(body, monkeypatch, profile=False)


def test_no_group_means_no_form(monkeypatch):
    async def body(factory, clock):
        chat = Chat()
        await listing.start_listing(chat.text("/newlisting"), chat.state)
        assert "گروهی وصل نشده" in chat.last

    run(body, monkeypatch, group=False)


def test_outside_hours_the_form_does_not_even_start(monkeypatch):
    async def body(factory, clock):
        chat = Chat()
        await listing.start_listing(chat.text("/newlisting"), chat.state)
        assert "10:00" in chat.last and await chat.state.get_state() is None

    run(body, monkeypatch, when=tehran(3, 0))


def test_a_full_day_or_too_many_unpaid_listings_stop_the_form(monkeypatch):
    async def body(factory, clock):
        chat = Chat()
        await fill_form(chat)
        await listing.on_photo(chat.photo("A"), chat.state)
        await listing.on_photos_done(chat.text(kb.BTN_PHOTOS_DONE), chat.state)
        await listing.on_confirm(chat.callback("lb:ok"), chat.state)  # the first listing of the day
        await listing.start_listing(chat.text("/newlisting"), chat.state)
        assert "سقف آگهی روزانه" in chat.last and await chat.state.get_state() is None

    run(body, monkeypatch)


# ---- answers ----------------------------------------------------------------------------------------------------
def test_other_lets_the_seller_type_a_brand_ram_and_contact(monkeypatch):
    async def body(factory, clock):
        chat = Chat()
        await listing.start_listing(chat.text("/newlisting"), chat.state)
        await listing.on_choice(chat.callback("lb:category:laptop"), chat.state)
        await listing.on_choice(chat.callback("lb:brand:other"), chat.state)
        assert "نام برند" in chat.last
        await listing.on_typed(chat.text("x"), chat.state)
        assert chat.last.startswith("❌")  # too short, same step
        await listing.on_typed(chat.text("Toshiba"), chat.state)
        await listing.on_typed(chat.text("Satellite"), chat.state)
        await listing.on_choice(chat.callback("lb:ram:other"), chat.state)
        await listing.on_typed(chat.text("big"), chat.state)
        assert chat.last.startswith("❌")
        await listing.on_typed(chat.text("24GB"), chat.state)
        data = (await chat.state.get_data())["fields"]
        assert data["brand"] == "Toshiba" and data["ram"] == "24GB"

    run(body, monkeypatch)


def test_bad_typed_answers_keep_the_seller_on_the_same_step(monkeypatch):
    async def body(factory, clock):
        chat = Chat()
        await listing.start_listing(chat.text("/newlisting"), chat.state)
        await listing.on_choice(chat.callback("lb:category:laptop"), chat.state)
        await listing.on_choice(chat.callback("lb:brand:0"), chat.state)
        for bad in ("buy at www.x.ir", "m"):
            await listing.on_typed(chat.text(bad), chat.state)
            assert chat.last.startswith("❌") and (await chat.state.get_data())["field"] == "model"
        await listing.on_typed(chat.text("ThinkPad"), chat.state)
        await listing.on_choice(chat.callback("lb:ram:0"), chat.state)
        await listing.on_choice(chat.callback("lb:storage:0"), chat.state)
        for bad in ("abc", "12", "99999999999"):
            await listing.on_typed(chat.text(bad), chat.state)
            assert chat.last.startswith("❌")
        await listing.on_typed(chat.text("45000000"), chat.state)
        await listing.on_choice(chat.callback("lb:condition:used"), chat.state)
        await listing.on_choice(chat.callback("lb:contact:other"), chat.state)
        await listing.on_typed(chat.text("123"), chat.state)
        assert chat.last.startswith("❌")
        await listing.on_typed(chat.text("@laptop_shop"), chat.state)
        fields = (await chat.state.get_data())["fields"]
        assert fields["condition"] == "استوک" and fields["contact"] == "@laptop_shop"
        assert await chat.state.get_state() == listing.NewListing.photos.state

    run(body, monkeypatch)


def test_an_old_button_is_ignored(monkeypatch):
    async def body(factory, clock):
        chat = Chat()
        await listing.start_listing(chat.text("/newlisting"), chat.state)
        await listing.on_choice(chat.callback("lb:category:laptop"), chat.state)
        await listing.on_choice(chat.callback("lb:brand:0"), chat.state)  # now asking for the model
        old = chat.callback("lb:brand:3")
        await listing.on_choice(old, chat.state)
        assert "قدیمی" in old.alerts[0]
        assert (await chat.state.get_data())["fields"]["brand"] == "Lenovo"
        done = chat.callback("lb:ram:1")
        await listing.on_stale_button(done)
        assert "تمام شده" in done.alerts[0]

    run(body, monkeypatch)


# ---- photos -----------------------------------------------------------------------------------------------------
def test_an_album_gets_one_answer_and_all_photos_are_kept(monkeypatch):
    async def body(factory, clock):
        chat = Chat()
        await fill_form(chat)
        before = len(chat.sent)
        for fid in ("A", "B", "C"):
            await listing.on_photo(chat.photo(fid, group="album1"), chat.state)
        assert len(chat.sent) == before + 1  # not one answer per picture
        assert (await chat.state.get_data())["photos"] == ["A", "B", "C"]

    run(body, monkeypatch)


def test_only_four_photos_and_no_duplicates(monkeypatch):
    async def body(factory, clock):
        chat = Chat()
        await fill_form(chat)
        for fid in ("A", "A", "B", "C", "D", "E"):
            await listing.on_photo(chat.photo(fid), chat.state)
        assert (await chat.state.get_data())["photos"] == ["A", "B", "C", "D"]
        assert "حداکثر 4" in chat.last

    run(body, monkeypatch)


def test_continuing_needs_a_photo_and_files_are_refused(monkeypatch):
    async def body(factory, clock):
        chat = Chat()
        await fill_form(chat)
        await listing.on_photos_done(chat.text(kb.BTN_PHOTOS_DONE), chat.state)
        assert "حداقل یک عکس" in chat.last
        await listing.on_photos_other(chat.document())
        assert "به‌صورت «عکس»" in chat.last
        await listing.on_photo(chat.photo("A"), chat.state)
        await listing.on_photos_reset(chat.text(kb.BTN_PHOTOS_RESET), chat.state)
        assert (await chat.state.get_data())["photos"] == []

    run(body, monkeypatch)


# ---- the summary --------------------------------------------------------------------------------------------------
def test_the_rules_are_checked_again_when_the_seller_confirms(monkeypatch):
    async def body(factory, clock):
        chat = Chat()
        await fill_form(chat)
        await listing.on_photo(chat.photo("A"), chat.state)
        await listing.on_photos_done(chat.text(kb.BTN_PHOTOS_DONE), chat.state)
        clock["now"] = tehran(23, 30)  # the seller was slow: the allowed hours are over
        await listing.on_confirm(chat.callback("lb:ok"), chat.state)
        assert "10:00" in chat.last and await count_listings(factory) == 0

    run(body, monkeypatch)


def test_restart_and_cancel_on_the_summary(monkeypatch):
    async def body(factory, clock):
        chat = Chat()
        await fill_form(chat)
        await listing.on_photo(chat.photo("A"), chat.state)
        await listing.on_photos_done(chat.text(kb.BTN_PHOTOS_DONE), chat.state)
        await listing.on_restart(chat.callback("lb:restart"), chat.state)
        await listing.on_choice(chat.callback("lb:category:laptop"), chat.state)
        assert "مرحله 1 از 8" in chat.last
        assert (await chat.state.get_data())["fields"] == {"category": "laptop"} and (await chat.state.get_data())["photos"] == []
        await listing.on_choice(chat.callback("lb:brand:0"), chat.state)
        await listing.on_typed(chat.text("T14"), chat.state)
        await listing.on_listing_cancel(chat.callback("lb:cancel"), chat.state)  # wrong state: ignored
        assert await count_listings(factory) == 0

    run(body, monkeypatch)


# ---- my listings -------------------------------------------------------------------------------------------------------
def test_my_listings_shows_status_and_lets_the_seller_cancel_unpaid_ones(monkeypatch):
    async def body(factory, clock):
        chat = Chat()
        await listing.show_my_listings(chat.text("/mylistings"))
        assert "هنوز آگهی ثبت نکرده‌اید" in chat.last

        await fill_form(chat)
        await listing.on_photo(chat.photo("A"), chat.state)
        await listing.on_photos_done(chat.text(kb.BTN_PHOTOS_DONE), chat.state)
        await listing.on_confirm(chat.callback("lb:ok"), chat.state)

        await listing.show_my_listings(chat.text("/mylistings"))
        assert "#1" in chat.last and "در انتظار پرداخت" in chat.last
        assert buttons_of(chat.last_markup) == ["pay:receipt:1", "ml:cancel:1"]

        stranger = Chat(user_id=555)
        other = stranger.callback("ml:cancel:1")
        await listing.on_cancel_listing(other)
        assert "نمی‌شود لغو کرد" in stranger.sent[-1][0]

        mine = chat.callback("ml:cancel:1")
        await listing.on_cancel_listing(mine)
        assert "لغو شد" in chat.last
        await listing.show_my_listings(chat.text("/mylistings"))
        assert "لغو شده" in chat.last and chat.last_markup is None

    run(body, monkeypatch)


# ---- the menu --------------------------------------------------------------------------------------------------------------
def test_the_menu_buttons_open_the_form_and_the_list(monkeypatch):
    async def body(factory, clock):
        chat = Chat()
        await menu.on_new_listing_button(chat.text(kb.BTN_NEW_LISTING), chat.state)
        await listing.on_choice(chat.callback("lb:category:laptop"), chat.state)
        assert "مرحله 1 از 8" in chat.last
        await chat.state.set_state(listing.NewListing.typed)
        await menu.on_my_listings_button(chat.text(kb.BTN_MY_LISTINGS), chat.state)
        assert await chat.state.get_state() is None  # leaving the form
        assert "هنوز آگهی ثبت نکرده‌اید" in chat.last

    run(body, monkeypatch)
