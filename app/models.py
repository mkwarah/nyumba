"""ORM models: landlords, their listings, and listing photos."""

from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.malawi import display_phone, format_mwk


def _now():
    return datetime.now(timezone.utc)


class Landlord(Base):
    __tablename__ = "landlords"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(200), unique=True, index=True)
    phone: Mapped[str] = mapped_column(String(15))          # bare E.164, e.g. 265991234567
    whatsapp: Mapped[str] = mapped_column(String(15))       # same shape; may equal phone
    password_hash: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)

    listings: Mapped[list["Listing"]] = relationship(
        back_populates="owner", cascade="all, delete-orphan"
    )

    @property
    def phone_display(self) -> str:
        return display_phone(self.phone)


class Listing(Base):
    __tablename__ = "listings"

    id: Mapped[int] = mapped_column(primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("landlords.id"), index=True)

    title: Mapped[str] = mapped_column(String(160))
    description: Mapped[str] = mapped_column(Text, default="")
    property_type: Mapped[str] = mapped_column(String(60), index=True)

    district: Mapped[str] = mapped_column(String(60), index=True)
    area: Mapped[str] = mapped_column(String(120), default="")  # e.g. "Area 47", "Namiwawa"

    bedrooms: Mapped[int] = mapped_column(Integer, default=1, index=True)
    bathrooms: Mapped[int] = mapped_column(Integer, default=1)

    price_mwk: Mapped[int] = mapped_column(Integer, index=True)
    price_period: Mapped[str] = mapped_column(String(20), default="per month")
    deposit_months: Mapped[int] = mapped_column(Integer, default=0)

    amenities: Mapped[str] = mapped_column(Text, default="")  # comma-separated
    is_available: Mapped[bool] = mapped_column(Boolean, default=True, index=True)

    views: Mapped[int] = mapped_column(Integer, default=0)
    contacts: Mapped[int] = mapped_column(Integer, default=0)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now, onupdate=_now)

    owner: Mapped["Landlord"] = relationship(back_populates="listings")
    photos: Mapped[list["Photo"]] = relationship(
        back_populates="listing",
        cascade="all, delete-orphan",
        order_by="Photo.position",
    )

    @property
    def amenity_list(self) -> list[str]:
        return [a for a in (self.amenities or "").split(",") if a]

    @property
    def price_display(self) -> str:
        return format_mwk(self.price_mwk)

    @property
    def location_display(self) -> str:
        return f"{self.area}, {self.district}" if self.area else self.district

    @property
    def cover(self) -> "Photo | None":
        return self.photos[0] if self.photos else None


class Photo(Base):
    __tablename__ = "photos"

    id: Mapped[int] = mapped_column(primary_key=True)
    listing_id: Mapped[int] = mapped_column(ForeignKey("listings.id"), index=True)
    filename: Mapped[str] = mapped_column(String(120))
    position: Mapped[int] = mapped_column(Integer, default=0)

    listing: Mapped["Listing"] = relationship(back_populates="photos")

    @property
    def url(self) -> str:
        return f"/static/uploads/{self.filename}"

    @property
    def thumb_url(self) -> str:
        stem = self.filename.rsplit(".", 1)[0]
        return f"/static/uploads/{stem}_t.jpg"
