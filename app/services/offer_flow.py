"""Applies the group rules to one offer message and stores the result."""
from dataclasses import dataclass
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Offer
from app.services.offer_parser import OfferCheck, offer_fingerprint
from app.services.offer_store import (
    build_reject_reason,
    count_accepted_offers,
    find_duplicate,
    get_or_create_settings,
    get_or_create_user,
    save_offer,
)

ACCEPTED = "accepted"
INVALID = "invalid"  # failed the format check
OUTSIDE = "outside_hours"  # format is fine but it was sent outside the allowed hours
LIMIT = "limit"      # format and hours are fine but the daily limit is used up
DUPLICATE = "duplicate"  # same offer from the same user was already accepted recently


@dataclass
class OfferOutcome:
    status: str
    max_per_day: int = 1
    start_hour: int = 10
    end_hour: int = 22
    duplicate_days: int = 7
    # --- used by the moderation step (warnings, deleting) ---
    offer_id: int | None = None   # None means "nothing was saved": never punish in that case
    user_id: int | None = None    # our own users.id
    chat_id: int | None = None
    exempt: bool = False          # admin with the exemption turned on
    enforce_rules: bool = False   # False = observation mode
    max_warnings: int = 3
    mute_hours: int = 24
    reason: str | None = None


def is_within_window(hour: int, start: int, end: int) -> bool:
    """Is this hour (0-23) inside the allowed window [start, end)?

    - start < end: normal window, e.g. 10 to 22 means 10:00 up to 21:59.
    - start > end: window across midnight, e.g. 22 to 6.
    - start == end: no restriction (always open).
    """
    if start == end:
        return True
    if start < end:
        return start <= hour < end
    return hour >= start or hour < end


async def process_offer(
    session: AsyncSession, message, result: OfferCheck, is_admin: bool
) -> OfferOutcome:
    settings = await get_or_create_settings(session, message.chat.id)
    user = await get_or_create_user(session, message.from_user)
    # days and hours are counted in the group's timezone (Iran), not UTC
    local = message.date.astimezone(ZoneInfo(settings.timezone))
    day = local.date()
    exempt = is_admin and settings.exempt_admins

    def outcome(status: str, offer: Offer) -> OfferOutcome:
        return OfferOutcome(
            status,
            settings.max_offers_per_day,
            settings.offer_start_hour,
            settings.offer_end_hour,
            settings.duplicate_window_days,
            offer_id=offer.id,
            user_id=user.id,
            chat_id=message.chat.id,
            exempt=exempt,
            enforce_rules=settings.enforce_rules,
            max_warnings=settings.max_warnings,
            mute_hours=settings.mute_hours,
            reason=offer.reject_reason,
        )

    if not result.is_valid:
        offer = await save_offer(
            session, user, message, result,
            accepted=False, reject_reason=build_reject_reason(result), day=day,
            reject_code=INVALID,
        )
        return outcome(INVALID, offer)

    fingerprint = offer_fingerprint(result.fields)

    # rule order: 1) format  2) allowed hours  3) daily limit  4) duplicate
    if not exempt and not is_within_window(
        local.hour, settings.offer_start_hour, settings.offer_end_hour
    ):
        offer = await save_offer(
            session, user, message, result,
            accepted=False,
            reject_reason=(
                f"خارج از ساعت مجاز ({settings.offer_start_hour:02d}:00 تا "
                f"{settings.offer_end_hour:02d}:00)"
            ),
            day=day,
            fingerprint=fingerprint,
            reject_code=OUTSIDE,
        )
        return outcome(OUTSIDE, offer)

    if not exempt:
        used = await count_accepted_offers(session, user.id, message.chat.id, day)
        if used >= settings.max_offers_per_day:
            offer = await save_offer(
                session, user, message, result,
                accepted=False,
                reject_reason=f"سقف آفر روزانه ({settings.max_offers_per_day}) پر شده",
                day=day,
                fingerprint=fingerprint,
                reject_code=LIMIT,
            )
            return outcome(LIMIT, offer)

        # same user, same laptop, same price and condition in the last N days
        duplicate = await find_duplicate(
            session, user.id, message.chat.id, fingerprint, day,
            settings.duplicate_window_days,
        )
        if duplicate is not None:
            offer = await save_offer(
                session, user, message, result,
                accepted=False,
                reject_reason=f"آفر تکراری (مشابه آفر پذیرفته‌شده در {duplicate.offer_date})",
                day=day,
                fingerprint=fingerprint,
                reject_code=DUPLICATE,
            )
            return outcome(DUPLICATE, offer)

    offer = await save_offer(
        session, user, message, result,
        accepted=True, reject_reason=None, day=day, fingerprint=fingerprint,
    )
    return outcome(ACCEPTED, offer)
