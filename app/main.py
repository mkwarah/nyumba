"""Nyumba Direct — Malawi landlords list houses, tenants contact them directly.

No agents, no viewing fees, no middlemen: every listing shows the landlord's own
WhatsApp and phone number.
"""

import os
import secrets
from math import ceil
from urllib.parse import quote

from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload
from starlette.middleware.sessions import SessionMiddleware

from app import malawi
from app.database import BASE_DIR, STATIC_DIR, get_db, init_db
from app.images import ImageError, delete_photo_files, save_upload
from app.malawi import PhoneError, normalise_phone
from app.models import Landlord, Listing, Photo
from app.security import hash_password, verify_password

PER_PAGE = 12
MAX_PHOTOS = 6


def _secret_key() -> str:
    if key := os.environ.get("NYUMBA_SECRET"):
        return key
    path = BASE_DIR / ".secret_key"
    if not path.exists():
        path.write_text(secrets.token_hex(32), encoding="utf-8")
    return path.read_text(encoding="utf-8").strip()


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    yield


app = FastAPI(title="Nyumba Direct", lifespan=lifespan)
app.add_middleware(SessionMiddleware, secret_key=_secret_key(), same_site="lax")
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

templates = Jinja2Templates(directory=BASE_DIR / "app" / "templates")
templates.env.globals.update(
    DISTRICTS=malawi.DISTRICTS,
    REGIONS=malawi.REGIONS,
    MAIN_CITIES=malawi.MAIN_CITIES,
    PROPERTY_TYPES=malawi.PROPERTY_TYPES,
    PRICE_PERIODS=malawi.PRICE_PERIODS,
    AMENITIES=malawi.AMENITIES,
    display_phone=malawi.display_phone,
    format_mwk=malawi.format_mwk,
)


# --------------------------------------------------------------------------- #
# Session helpers
# --------------------------------------------------------------------------- #

def current_user(request: Request, db: Session) -> Landlord | None:
    uid = request.session.get("uid")
    return db.get(Landlord, uid) if uid else None


def require_user(request: Request, db: Session = Depends(get_db)) -> Landlord:
    user = current_user(request, db)
    if user is None:
        raise HTTPException(status_code=303, headers={"Location": "/login"})
    return user


@app.exception_handler(303)
async def _redirect_handler(request: Request, exc: HTTPException):
    return RedirectResponse(exc.headers["Location"], status_code=303)


def flash(request: Request, message: str, category: str = "ok") -> None:
    request.session.setdefault("flash", []).append([category, message])


def render(request: Request, template: str, db: Session | None = None, **ctx) -> HTMLResponse:
    messages = request.session.pop("flash", [])
    user = ctx.pop("user", None)
    if user is None and db is not None:
        user = current_user(request, db)
    return templates.TemplateResponse(
        request, template, {"user": user, "messages": messages, **ctx}
    )


# --------------------------------------------------------------------------- #
# Browsing (public)
# --------------------------------------------------------------------------- #

@app.get("/", response_class=HTMLResponse)
def browse(
    request: Request,
    db: Session = Depends(get_db),
    q: str = "",
    district: str = "",
    property_type: str = "",
    bedrooms: str = "",
    min_price: str = "",
    max_price: str = "",
    sort: str = "newest",
    page: int = 1,
):
    stmt = select(Listing).where(Listing.is_available.is_(True))

    if q:
        needle = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                Listing.title.ilike(needle),
                Listing.description.ilike(needle),
                Listing.area.ilike(needle),
                Listing.district.ilike(needle),
            )
        )
    if district in malawi.DISTRICTS:
        stmt = stmt.where(Listing.district == district)
    if property_type in malawi.PROPERTY_TYPES:
        stmt = stmt.where(Listing.property_type == property_type)
    if bedrooms.isdigit():
        stmt = stmt.where(Listing.bedrooms >= int(bedrooms))
    if min_price.isdigit():
        stmt = stmt.where(Listing.price_mwk >= int(min_price))
    if max_price.isdigit():
        stmt = stmt.where(Listing.price_mwk <= int(max_price))

    order = {
        "price_low": Listing.price_mwk.asc(),
        "price_high": Listing.price_mwk.desc(),
    }.get(sort, Listing.created_at.desc())
    stmt = stmt.order_by(order)

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    pages = max(1, ceil(total / PER_PAGE))
    page = min(max(page, 1), pages)

    listings = db.scalars(
        stmt.options(selectinload(Listing.photos), selectinload(Listing.owner))
        .offset((page - 1) * PER_PAGE)
        .limit(PER_PAGE)
    ).all()

    filters = {
        "q": q,
        "district": district,
        "property_type": property_type,
        "bedrooms": bedrooms,
        "min_price": min_price,
        "max_price": max_price,
        "sort": sort,
    }
    querystring = "&".join(f"{k}={quote(str(v))}" for k, v in filters.items() if v)

    return render(
        request,
        "browse.html",
        db,
        listings=listings,
        filters=filters,
        querystring=querystring,
        total=total,
        page=page,
        pages=pages,
        active_filters=any(v for k, v in filters.items() if k != "sort"),
    )


@app.get("/listing/{listing_id}", response_class=HTMLResponse)
def listing_detail(listing_id: int, request: Request, db: Session = Depends(get_db)):
    listing = db.get(Listing, listing_id)
    if listing is None:
        raise HTTPException(status_code=404, detail="Listing not found")

    user = current_user(request, db)
    if not user or user.id != listing.owner_id:
        listing.views += 1
        db.commit()

    return render(request, "listing_detail.html", db, listing=listing, user=user)


@app.get("/listing/{listing_id}/contact")
def contact_landlord(
    listing_id: int, request: Request, via: str = "whatsapp", db: Session = Depends(get_db)
):
    """Count the tap, then hand the tenant straight to the landlord."""
    listing = db.get(Listing, listing_id)
    if listing is None:
        raise HTTPException(status_code=404, detail="Listing not found")

    listing.contacts += 1
    db.commit()

    url = str(request.url_for("listing_detail", listing_id=listing.id))
    message = (
        f"Hello {listing.owner.name}, I saw your listing on Nyumba Direct — "
        f"\"{listing.title}\" in {listing.location_display} at "
        f"{listing.price_display} {listing.price_period}. Is it still available?\n{url}"
    )

    if via == "call":
        target = f"tel:+{listing.owner.phone}"
    elif via == "sms":
        target = f"sms:+{listing.owner.phone}?body={quote(message)}"
    else:
        target = f"https://wa.me/{listing.owner.whatsapp}?text={quote(message)}"

    return RedirectResponse(target, status_code=303)


@app.get("/safety", response_class=HTMLResponse)
def safety(request: Request, db: Session = Depends(get_db)):
    return render(request, "safety.html", db)


# --------------------------------------------------------------------------- #
# Accounts
# --------------------------------------------------------------------------- #

@app.get("/register", response_class=HTMLResponse)
def register_form(request: Request, db: Session = Depends(get_db)):
    if current_user(request, db):
        return RedirectResponse("/dashboard", status_code=303)
    return render(request, "register.html", db, errors={}, values={})


@app.post("/register", response_class=HTMLResponse)
def register(
    request: Request,
    db: Session = Depends(get_db),
    name: str = Form(""),
    email: str = Form(""),
    phone: str = Form(""),
    whatsapp: str = Form(""),
    password: str = Form(""),
    password2: str = Form(""),
):
    values = {"name": name, "email": email, "phone": phone, "whatsapp": whatsapp}
    errors: dict[str, str] = {}

    if len(name.strip()) < 2:
        errors["name"] = "Please give your full name — tenants see this."
    email = email.strip().lower()
    if "@" not in email or "." not in email:
        errors["email"] = "Enter a valid email address."
    elif db.scalar(select(Landlord).where(Landlord.email == email)):
        errors["email"] = "That email is already registered. Try logging in."

    try:
        phone_e164 = normalise_phone(phone)
    except PhoneError as exc:
        phone_e164 = ""
        errors["phone"] = str(exc)

    if whatsapp.strip():
        try:
            whatsapp_e164 = normalise_phone(whatsapp)
        except PhoneError as exc:
            whatsapp_e164 = ""
            errors["whatsapp"] = str(exc)
    else:
        whatsapp_e164 = phone_e164

    if len(password) < 8:
        errors["password"] = "Use at least 8 characters."
    elif password != password2:
        errors["password2"] = "The two passwords do not match."

    if errors:
        return render(request, "register.html", db, errors=errors, values=values)

    landlord = Landlord(
        name=name.strip(),
        email=email,
        phone=phone_e164,
        whatsapp=whatsapp_e164,
        password_hash=hash_password(password),
    )
    db.add(landlord)
    db.commit()

    request.session["uid"] = landlord.id
    flash(request, f"Welcome, {landlord.name}. Post your first house below.")
    return RedirectResponse("/dashboard/new", status_code=303)


@app.get("/login", response_class=HTMLResponse)
def login_form(request: Request, db: Session = Depends(get_db)):
    if current_user(request, db):
        return RedirectResponse("/dashboard", status_code=303)
    return render(request, "login.html", db, error=None, email="")


@app.post("/login", response_class=HTMLResponse)
def login(
    request: Request,
    db: Session = Depends(get_db),
    email: str = Form(""),
    password: str = Form(""),
):
    landlord = db.scalar(select(Landlord).where(Landlord.email == email.strip().lower()))
    if landlord is None or not verify_password(password, landlord.password_hash):
        return render(
            request,
            "login.html",
            db,
            error="Email or password is not correct.",
            email=email,
        )
    request.session["uid"] = landlord.id
    return RedirectResponse("/dashboard", status_code=303)


@app.post("/logout")
def logout(request: Request):
    request.session.clear()
    return RedirectResponse("/", status_code=303)


# --------------------------------------------------------------------------- #
# Landlord dashboard
# --------------------------------------------------------------------------- #

@app.get("/dashboard", response_class=HTMLResponse)
def dashboard(
    request: Request, db: Session = Depends(get_db), user: Landlord = Depends(require_user)
):
    listings = db.scalars(
        select(Listing)
        .where(Listing.owner_id == user.id)
        .options(selectinload(Listing.photos))
        .order_by(Listing.created_at.desc())
    ).all()
    return render(
        request,
        "dashboard.html",
        db,
        user=user,
        listings=listings,
        total_views=sum(l.views for l in listings),
        total_contacts=sum(l.contacts for l in listings),
    )


def _blank_listing_values() -> dict:
    return {
        "title": "",
        "description": "",
        "property_type": malawi.PROPERTY_TYPES[0],
        "district": "Lilongwe",
        "area": "",
        "bedrooms": "2",
        "bathrooms": "1",
        "price_mwk": "",
        "price_period": "per month",
        "deposit_months": "1",
        "amenities": [],
    }


def _listing_values(listing: Listing) -> dict:
    return {
        "title": listing.title,
        "description": listing.description,
        "property_type": listing.property_type,
        "district": listing.district,
        "area": listing.area,
        "bedrooms": str(listing.bedrooms),
        "bathrooms": str(listing.bathrooms),
        "price_mwk": str(listing.price_mwk),
        "price_period": listing.price_period,
        "deposit_months": str(listing.deposit_months),
        "amenities": listing.amenity_list,
    }


def _validate_listing(values: dict) -> dict[str, str]:
    errors: dict[str, str] = {}
    if len(values["title"].strip()) < 6:
        errors["title"] = "Give a short descriptive title, e.g. '3 bedroom house in Area 47'."
    if values["property_type"] not in malawi.PROPERTY_TYPES:
        errors["property_type"] = "Choose a property type."
    if values["district"] not in malawi.DISTRICTS:
        errors["district"] = "Choose a district."
    if not values["price_mwk"].isdigit() or int(values["price_mwk"]) <= 0:
        errors["price_mwk"] = "Enter the price in kwacha, digits only."
    if values["price_period"] not in malawi.PRICE_PERIODS:
        errors["price_period"] = "Choose how the price is charged."
    for field in ("bedrooms", "bathrooms", "deposit_months"):
        if not values[field].isdigit():
            errors[field] = "Enter a whole number."
    return errors


async def _attach_photos(listing: Listing, photos: list[UploadFile], db: Session) -> list[str]:
    """Save uploads onto a listing; returns a list of human-readable problems."""
    problems: list[str] = []
    slots = MAX_PHOTOS - len(listing.photos)
    for upload in photos:
        if not upload or not upload.filename:
            continue
        if slots <= 0:
            problems.append(f"Only {MAX_PHOTOS} photos per listing — some were skipped.")
            break
        try:
            filename = save_upload(await upload.read())
        except ImageError as exc:
            problems.append(f"{upload.filename}: {exc}")
            continue
        db.add(Photo(listing=listing, filename=filename, position=len(listing.photos)))
        slots -= 1
    return problems


@app.get("/dashboard/new", response_class=HTMLResponse)
def new_listing_form(
    request: Request, db: Session = Depends(get_db), user: Landlord = Depends(require_user)
):
    return render(
        request,
        "listing_form.html",
        db,
        user=user,
        values=_blank_listing_values(),
        errors={},
        listing=None,
    )


@app.post("/dashboard/new", response_class=HTMLResponse)
async def create_listing(
    request: Request,
    db: Session = Depends(get_db),
    user: Landlord = Depends(require_user),
    title: str = Form(""),
    description: str = Form(""),
    property_type: str = Form(""),
    district: str = Form(""),
    area: str = Form(""),
    bedrooms: str = Form("0"),
    bathrooms: str = Form("0"),
    price_mwk: str = Form(""),
    price_period: str = Form(""),
    deposit_months: str = Form("0"),
    amenities: list[str] = Form([]),
    photos: list[UploadFile] = File([]),
):
    values = {
        "title": title, "description": description, "property_type": property_type,
        "district": district, "area": area, "bedrooms": bedrooms, "bathrooms": bathrooms,
        "price_mwk": price_mwk.replace(",", "").strip(), "price_period": price_period,
        "deposit_months": deposit_months, "amenities": amenities,
    }
    errors = _validate_listing(values)
    if errors:
        return render(
            request, "listing_form.html", db,
            user=user, values=values, errors=errors, listing=None,
        )

    listing = Listing(
        owner_id=user.id,
        title=title.strip(),
        description=description.strip(),
        property_type=property_type,
        district=district,
        area=area.strip(),
        bedrooms=int(values["bedrooms"]),
        bathrooms=int(values["bathrooms"]),
        price_mwk=int(values["price_mwk"]),
        price_period=price_period,
        deposit_months=int(values["deposit_months"]),
        amenities=",".join(a for a in amenities if a in malawi.AMENITIES),
    )
    db.add(listing)
    db.flush()

    for problem in await _attach_photos(listing, photos, db):
        flash(request, problem, "warn")
    db.commit()

    flash(request, "Your house is live. Tenants can now WhatsApp you directly.")
    return RedirectResponse(f"/listing/{listing.id}", status_code=303)


def _own_listing(listing_id: int, user: Landlord, db: Session) -> Listing:
    listing = db.get(Listing, listing_id)
    if listing is None or listing.owner_id != user.id:
        raise HTTPException(status_code=404, detail="Listing not found")
    return listing


@app.get("/dashboard/{listing_id}/edit", response_class=HTMLResponse)
def edit_listing_form(
    listing_id: int,
    request: Request,
    db: Session = Depends(get_db),
    user: Landlord = Depends(require_user),
):
    listing = _own_listing(listing_id, user, db)
    return render(
        request, "listing_form.html", db,
        user=user, values=_listing_values(listing), errors={}, listing=listing,
    )


@app.post("/dashboard/{listing_id}/edit", response_class=HTMLResponse)
async def edit_listing(
    listing_id: int,
    request: Request,
    db: Session = Depends(get_db),
    user: Landlord = Depends(require_user),
    title: str = Form(""),
    description: str = Form(""),
    property_type: str = Form(""),
    district: str = Form(""),
    area: str = Form(""),
    bedrooms: str = Form("0"),
    bathrooms: str = Form("0"),
    price_mwk: str = Form(""),
    price_period: str = Form(""),
    deposit_months: str = Form("0"),
    amenities: list[str] = Form([]),
    photos: list[UploadFile] = File([]),
):
    listing = _own_listing(listing_id, user, db)
    values = {
        "title": title, "description": description, "property_type": property_type,
        "district": district, "area": area, "bedrooms": bedrooms, "bathrooms": bathrooms,
        "price_mwk": price_mwk.replace(",", "").strip(), "price_period": price_period,
        "deposit_months": deposit_months, "amenities": amenities,
    }
    errors = _validate_listing(values)
    if errors:
        return render(
            request, "listing_form.html", db,
            user=user, values=values, errors=errors, listing=listing,
        )

    listing.title = title.strip()
    listing.description = description.strip()
    listing.property_type = property_type
    listing.district = district
    listing.area = area.strip()
    listing.bedrooms = int(values["bedrooms"])
    listing.bathrooms = int(values["bathrooms"])
    listing.price_mwk = int(values["price_mwk"])
    listing.price_period = price_period
    listing.deposit_months = int(values["deposit_months"])
    listing.amenities = ",".join(a for a in amenities if a in malawi.AMENITIES)

    for problem in await _attach_photos(listing, photos, db):
        flash(request, problem, "warn")
    db.commit()

    flash(request, "Listing updated.")
    return RedirectResponse(f"/listing/{listing.id}", status_code=303)


@app.post("/dashboard/{listing_id}/status")
def toggle_status(
    listing_id: int,
    request: Request,
    db: Session = Depends(get_db),
    user: Landlord = Depends(require_user),
):
    listing = _own_listing(listing_id, user, db)
    listing.is_available = not listing.is_available
    db.commit()
    flash(
        request,
        "Marked as taken — it is hidden from search."
        if not listing.is_available
        else "Back on the market.",
    )
    return RedirectResponse("/dashboard", status_code=303)


@app.post("/dashboard/{listing_id}/delete")
def delete_listing(
    listing_id: int,
    request: Request,
    db: Session = Depends(get_db),
    user: Landlord = Depends(require_user),
):
    listing = _own_listing(listing_id, user, db)
    for photo in listing.photos:
        delete_photo_files(photo.filename)
    db.delete(listing)
    db.commit()
    flash(request, "Listing deleted.")
    return RedirectResponse("/dashboard", status_code=303)


@app.post("/dashboard/photo/{photo_id}/delete")
def delete_photo(
    photo_id: int,
    request: Request,
    db: Session = Depends(get_db),
    user: Landlord = Depends(require_user),
):
    photo = db.get(Photo, photo_id)
    if photo is None or photo.listing.owner_id != user.id:
        raise HTTPException(status_code=404, detail="Photo not found")
    listing_id = photo.listing_id
    delete_photo_files(photo.filename)
    db.delete(photo)
    db.commit()
    return RedirectResponse(f"/dashboard/{listing_id}/edit", status_code=303)


@app.exception_handler(404)
async def not_found(request: Request, exc):
    return templates.TemplateResponse(
        request, "404.html", {"user": None, "messages": []}, status_code=404
    )
