"""Authenticated JSON API for the admin panel. Run with `python -m app.admin_web.run`."""
import asyncio
import logging
import secrets
import time
from contextlib import asynccontextmanager
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo
from typing import Annotated

import aiohttp
from aiogram import Bot
from fastapi import Response, Depends, FastAPI, HTTPException, Query, Request
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, or_, select
from sqlalchemy.orm import selectinload
from starlette.middleware.sessions import SessionMiddleware

from app.admin_web.passwords import verify_password
from app.bot.admin import is_admin_of
from app.config import (
    BOT_TOKEN,
    PANEL_ADMIN_TELEGRAM_ID,
    PANEL_COOKIE_SECURE,
    PANEL_PASSWORD_HASH,
    PANEL_ALLOWED_HOSTS,
    PANEL_SESSION_SECRET,
    PANEL_USERNAME,
)
from app.db.models import Listing, ListingPayment, ListingPhoto, User
from app.db.session import SessionLocal
from app.services import payments, publishing
from app.services.stats import build_stats
from app.services.seller import read_token, seller_view
from app.services.public import PUBLIC_PHOTOS, public_view
from app.services import activity, admin_settings
from app.db.models import GroupSettings

log = logging.getLogger(__name__)
_login_attempts: dict[str, tuple[float, int]] = {}
_WINDOW_SECONDS = 600
_MAX_ATTEMPTS = 8


class LoginBody(BaseModel):
    username: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=256)


class RejectBody(BaseModel):
    reason: str = Field(min_length=3, max_length=1000)

    @field_validator("reason")
    @classmethod
    def clean_reason(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 3:
            raise ValueError("دلیل رد باید دست‌کم ۳ نویسه باشد.")
        return value



class SettingChange(BaseModel):
    name: str = Field(max_length=64)
    value: str = Field(max_length=32)

def _admin_id() -> int:
    try:
        return int(PANEL_ADMIN_TELEGRAM_ID or "")
    except ValueError:
        raise RuntimeError("PANEL_ADMIN_TELEGRAM_ID must be a Telegram numeric ID") from None


def _require_panel_config() -> None:
    missing = [name for name, value in (
        ("PANEL_USERNAME", PANEL_USERNAME),
        ("PANEL_PASSWORD_HASH", PANEL_PASSWORD_HASH),
        ("PANEL_SESSION_SECRET", PANEL_SESSION_SECRET),
        ("PANEL_ADMIN_TELEGRAM_ID", PANEL_ADMIN_TELEGRAM_ID),
        ("BOT_TOKEN", BOT_TOKEN),
    ) if not value]
    if missing:
        raise RuntimeError("Missing panel configuration: " + ", ".join(missing))
    if len(PANEL_SESSION_SECRET or "") < 32:
        raise RuntimeError("PANEL_SESSION_SECRET must contain at least 32 characters")
    _admin_id()


@asynccontextmanager
async def lifespan(app: FastAPI):
    _require_panel_config()
    app.state.bot = Bot(token=BOT_TOKEN)
    try:
        yield
    finally:
        await app.state.bot.session.close()


def create_app() -> FastAPI:
    app = FastAPI(title="Laptop Market Admin API", docs_url=None, redoc_url=None, lifespan=lifespan)
    app.add_middleware(
        SessionMiddleware,
        secret_key=PANEL_SESSION_SECRET or "panel-not-configured",
        session_cookie="laptop_panel_session",
        max_age=60 * 60 * 8,
        same_site="lax",
        https_only=PANEL_COOKIE_SECURE,
    )
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=PANEL_ALLOWED_HOSTS)

    def require_user(request: Request) -> dict:
        user = request.session.get("panel_user")
        if not user:
            raise HTTPException(status_code=401, detail="برای ادامه وارد پنل شوید.")
        return user

    def verify_csrf(request: Request) -> None:
        supplied = request.headers.get("x-csrf-token", "")
        expected = request.session.get("csrf_token", "")
        if not supplied or not secrets.compare_digest(supplied, expected):
            raise HTTPException(status_code=403, detail="درخواست معتبر نیست؛ صفحه را تازه‌سازی کنید.")

    def require_csrf(request: Request, user: dict = Depends(require_user)) -> dict:
        verify_csrf(request)
        return user

    def login_limited(request: Request) -> None:
        key = request.client.host if request.client else "unknown"
        now = time.monotonic()
        since, attempts = _login_attempts.get(key, (now, 0))
        if now - since > _WINDOW_SECONDS:
            since, attempts = now, 0
        if attempts >= _MAX_ATTEMPTS:
            raise HTTPException(status_code=429, detail="چند دقیقه دیگر دوباره تلاش کنید.")
        _login_attempts[key] = (since, attempts + 1)

    async def get_listing_or_404(session, listing_id: int) -> Listing:
        listing = await session.scalar(
            select(Listing).where(Listing.id == listing_id)
            .options(selectinload(Listing.photos), selectinload(Listing.payments))
        )
        if listing is None:
            raise HTTPException(status_code=404, detail="آگهی پیدا نشد.")
        return listing

    async def telegram_file(file_id: str, bot: Bot):
        file = await bot.get_file(file_id)
        if not file.file_path:
            raise HTTPException(status_code=404, detail="عکس در تلگرام پیدا نشد.")
        url = f"https://api.telegram.org/file/bot{BOT_TOKEN}/{file.file_path}"
        timeout = aiohttp.ClientTimeout(total=30)
        async with aiohttp.ClientSession(timeout=timeout) as client:
            async with client.get(url) as upstream:
                if upstream.status != 200:
                    raise HTTPException(status_code=502, detail="دریافت عکس از تلگرام ناموفق بود.")
                data = await upstream.read()
                content_type = upstream.headers.get("content-type", "application/octet-stream")
        return StreamingResponse(iter([data]), media_type=content_type,
                                 headers={"Cache-Control": "private, no-store"})

    @app.get("/api/session")
    async def session_status(request: Request):
        token = request.session.setdefault("csrf_token", secrets.token_urlsafe(24))
        return {"authenticated": bool(request.session.get("panel_user")), "csrf_token": token}

    @app.post("/api/login")
    async def login(body: LoginBody, request: Request):
        verify_csrf(request)
        login_limited(request)
        username_ok = secrets.compare_digest(body.username, PANEL_USERNAME or "")
        password_ok = await asyncio.to_thread(
            verify_password, body.password, PANEL_PASSWORD_HASH or ""
        )
        if not username_ok or not password_ok:
            raise HTTPException(status_code=401, detail="نام کاربری یا گذرواژه درست نیست.")
        request.session.clear()
        request.session["panel_user"] = {"name": PANEL_USERNAME}
        request.session["csrf_token"] = secrets.token_urlsafe(24)
        _login_attempts.pop(request.client.host if request.client else "unknown", None)
        return {"ok": True, "csrf_token": request.session["csrf_token"]}

    @app.post("/api/logout")
    async def logout(request: Request, user: dict = Depends(require_csrf)):
        request.session.clear()
        return {"ok": True}

    async def group_id(session) -> int:
        chat_id = await session.scalar(select(Listing.chat_id).order_by(Listing.id.desc()).limit(1))
        chat_id = chat_id or await session.scalar(select(GroupSettings.chat_id).limit(1))
        if chat_id is None:
            raise HTTPException(status_code=404, detail="هنوز گروهی ثبت نشده است.")
        return chat_id

    @app.get("/api/overview")
    async def overview(user: dict = Depends(require_user)):
        async with SessionLocal() as session:
            result = await activity.overview(session)
            row = await session.get(GroupSettings, await group_id(session))
            result["settings"] = {name: {"label": spec.label, "value": getattr(row, name)}
                                  for name, spec in admin_settings.EDITABLE.items()
                                  if row is not None and spec.kind != "text" and name != "listing_channel_id"}
            return result

    @app.post("/api/settings")
    async def change_setting(body: SettingChange, request: Request, user: dict = Depends(require_csrf)):
        spec = admin_settings.EDITABLE.get(body.name)
        if spec is None or spec.kind == "text" or body.name == "listing_channel_id":
            raise HTTPException(status_code=422, detail="این تنظیم از پنل قابل تغییر نیست.")
        try:
            value = admin_settings.parse_value(body.name, body.value)
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from None
        async with SessionLocal() as session:
            chat_id = await group_id(session)
            if not await is_admin_of(request.app.state.bot, chat_id, _admin_id()):
                raise HTTPException(status_code=403, detail="دسترسی مدیر گروه لازم است.")
            await admin_settings.apply_change(session, chat_id, _admin_id(), "panel", body.name, value)
        return {"ok": True}

    @app.get("/api/public")
    async def public(response: Response, days: Annotated[int, Query(ge=1, le=90)] = 7):
        # No sign-in: public_view returns only masked, read-only data. Vercel caches it for 15 s.
        response.headers["Vercel-CDN-Cache-Control"] = "max-age=15"
        async with SessionLocal() as session:
            return await public_view(session, datetime.now(ZoneInfo("Asia/Tehran")).date(), days)

    @app.get("/api/public/photos/{listing_id}/{position}")
    async def public_photo(listing_id: int, position: int, request: Request):
        async with SessionLocal() as session:
            file_id = await session.scalar(
                select(ListingPhoto.file_id).join(Listing, Listing.id == ListingPhoto.listing_id).where(
                    Listing.id == listing_id, Listing.status.in_(PUBLIC_PHOTOS),
                    ListingPhoto.position == position))
        if file_id is None:
            raise HTTPException(status_code=404, detail="عکس پیدا نشد.")
        return await telegram_file(file_id, request.app.state.bot)

    @app.get("/api/seller")
    async def seller_page(request: Request):
        telegram_id = read_token(request.headers.get("x-seller-token", ""))
        async with SessionLocal() as session:
            view = await seller_view(session, telegram_id) if telegram_id else None
        if view is None:
            raise HTTPException(status_code=401, detail="لینک نامعتبر است.")
        return view

    @app.get("/api/stats")
    async def stats(days: Annotated[int, Query(ge=1, le=90)] = 7, user: dict = Depends(require_user)):
        async with SessionLocal() as session:
            return await build_stats(session, datetime.now(ZoneInfo("Asia/Tehran")).date(), days)

    @app.get("/api/dashboard")
    async def dashboard(user: dict = Depends(require_user)):
        async with SessionLocal() as session:
            counts = {}
            for status in ("pending_payment", "pending_review", "approved", "published", "sold", "rejected"):
                counts[status] = await session.scalar(
                    select(func.count()).select_from(Listing).where(Listing.status == status)
                ) or 0
            latest = list((await session.scalars(
                select(Listing).options(selectinload(Listing.photos))
                .order_by(Listing.updated_at.desc(), Listing.id.desc()).limit(8)
            )).all())
        return {"counts": counts, "latest": [
            {"id": row.id, "status": row.status, "brand": row.fields.get("brand", ""),
             "model": row.fields.get("model", ""), "price": row.fields.get("price", 0),
             "photo_count": len(row.photos)} for row in latest
        ]}

    @app.get("/api/listings")
    async def list_listings(
        status: str | None = None,
        q: str = "",
        offset: Annotated[int, Query(ge=0)] = 0,
        limit: Annotated[int, Query(ge=1, le=50)] = 25,
        user: dict = Depends(require_user),
    ):
        async with SessionLocal() as session:
            query = select(Listing).options(selectinload(Listing.photos), selectinload(Listing.payments))
            if status:
                query = query.where(Listing.status == status)
            if q.strip():
                term = f"%{q.strip()}%"
                query = query.where(or_(Listing.fields["model"].as_string().ilike(term),
                                        Listing.fields["brand"].as_string().ilike(term)))
            total_query = select(func.count()).select_from(query.subquery())
            total = await session.scalar(total_query) or 0
            rows = list((await session.scalars(
                query.order_by(Listing.updated_at.desc(), Listing.id.desc()).offset(offset).limit(limit)
            )).all())
            result = []
            for row in rows:
                seller = await session.get(User, row.user_id)
                pending = next((p for p in reversed(row.payments) if p.status == "pending"), None)
                result.append({
                    "id": row.id, "status": row.status, "fields": row.fields,
                    "reject_reason": row.reject_reason, "created_at": row.created_at,
                    "updated_at": row.updated_at, "photo_count": len(row.photos),
                    "payment_status": pending.status if pending else None,
                    "has_receipt": bool(pending and pending.receipt_file_id),
                    "pending_payment_id": pending.id if pending else None,
                    "seller_id": seller.id if seller else None,
                    "seller_username": seller.username if seller else None,
                })
        return {"total": total, "items": result}

    @app.get("/api/listings/{listing_id}/photos/{position}")
    async def listing_photo(listing_id: int, position: int, request: Request,
                            user: dict = Depends(require_user)):
        async with SessionLocal() as session:
            photo = await session.scalar(select(ListingPhoto).where(
                ListingPhoto.listing_id == listing_id,
                ListingPhoto.position == position,
            ))
            if photo is None:
                raise HTTPException(status_code=404, detail="عکس پیدا نشد.")
            file_id = photo.file_id
        return await telegram_file(file_id, request.app.state.bot)

    @app.get("/api/listings/{listing_id}/receipts/{payment_id}")
    async def payment_receipt(listing_id: int, payment_id: int, request: Request,
                              user: dict = Depends(require_user)):
        async with SessionLocal() as session:
            payment = await session.scalar(select(ListingPayment).where(
                ListingPayment.id == payment_id, ListingPayment.listing_id == listing_id
            ))
            if payment is None:
                raise HTTPException(status_code=404, detail="رسید پیدا نشد.")
            file_id = payment.receipt_file_id
        return await telegram_file(file_id, request.app.state.bot)

    @app.post("/api/listings/{listing_id}/approve")
    async def approve_listing(listing_id: int, request: Request,
                              user: dict = Depends(require_csrf)):
        async with SessionLocal() as session:
            listing = await get_listing_or_404(session, listing_id)
            if not await is_admin_of(request.app.state.bot, listing.chat_id, _admin_id()):
                raise HTTPException(status_code=403, detail="حساب مدیر تلگرام دیگر دسترسی این گروه را ندارد.")
            result = await payments.review_payment(
                session, listing_id, _admin_id(), PANEL_USERNAME,
                approve=True,
            )
            if result is None:
                raise HTTPException(status_code=409, detail="این آگهی در صف بررسی نیست.")
            seller = await session.get(User, listing.user_id)
            seller_tg_id = seller.telegram_id if seller else None
        state, detail = await publishing.publish_listing(request.app.state.bot, SessionLocal, listing_id)
        if seller_tg_id:
            try:
                message = (f"✅ آگهی #{listing_id} تأیید و منتشر شد." if state == "published"
                           else f"✅ آگهی #{listing_id} تأیید شد و در صف انتشار است.")
                await request.app.state.bot.send_message(seller_tg_id, message)
            except Exception:
                log.info("could not notify seller after panel approval")
        return {"ok": True, "publication": state, "message": detail}

    @app.post("/api/listings/{listing_id}/reject")
    async def reject_listing(listing_id: int, body: RejectBody, request: Request,
                             user: dict = Depends(require_csrf)):
        async with SessionLocal() as session:
            listing = await get_listing_or_404(session, listing_id)
            if not await is_admin_of(request.app.state.bot, listing.chat_id, _admin_id()):
                raise HTTPException(status_code=403, detail="حساب مدیر تلگرام دیگر دسترسی این گروه را ندارد.")
            result = await payments.review_payment(
                session, listing_id, _admin_id(), PANEL_USERNAME,
                approve=False, reason=body.reason,
            )
            if result is None:
                raise HTTPException(status_code=409, detail="این آگهی در صف بررسی نیست.")
            seller = await session.get(User, listing.user_id)
            seller_tg_id = seller.telegram_id if seller else None
        if seller_tg_id:
            try:
                await request.app.state.bot.send_message(
                    seller_tg_id, f"❌ آگهی #{listing_id} رد شد.\nدلیل: {body.reason}"
                )
            except Exception:
                log.info("could not notify seller after panel rejection")
        return {"ok": True}

    @app.get("/api/sellers")
    async def sellers(
        q: str = "",
        offset: Annotated[int, Query(ge=0)] = 0,
        limit: Annotated[int, Query(ge=1, le=50)] = 25,
        user: dict = Depends(require_user),
    ):
        async with SessionLocal() as session:
            query = select(User)
            if q.strip():
                term = f"%{q.strip()}%"
                query = query.where(or_(User.username.ilike(term), User.full_name.ilike(term)))
            total = await session.scalar(select(func.count()).select_from(query.subquery())) or 0
            rows = list((await session.scalars(
                query.order_by(User.created_at.desc(), User.id.desc()).offset(offset).limit(limit)
            )).all())
        return {"total": total, "items": [
            {"id": row.id, "telegram_id": row.telegram_id, "username": row.username,
             "joined_at": row.created_at} for row in rows
        ]}

    web = Path(__file__).resolve().parents[2] / "web" / "dist"
    if web.is_dir():  # in the Docker image; in development Vite serves the pages
        app.mount("/", StaticFiles(directory=web, html=True), name="web")

    return app


app = create_app()
