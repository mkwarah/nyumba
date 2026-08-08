"""Load sample landlords and listings so the app is not empty on first run.

    python seed.py           # add sample data if the database is empty
    python seed.py --reset   # wipe everything and start again

Placeholder photos are drawn locally with Pillow — no downloads, no stock
photos of houses that do not exist.
"""

import io
import sys

from PIL import Image, ImageDraw, ImageFont
from sqlalchemy import select

from app.database import SessionLocal, engine, init_db
from app.images import delete_photo_files, save_upload
from app.malawi import normalise_phone
from app.models import Landlord, Listing, Photo
from app.security import hash_password

PALETTE = [
    ((214, 226, 214), (20, 102, 63)),
    ((233, 222, 203), (140, 94, 43)),
    ((214, 224, 236), (37, 82, 138)),
    ((238, 219, 214), (162, 66, 48)),
]

LANDLORDS = [
    ("Grace Banda", "grace.banda@example.mw", "0991234567"),
    ("Yamikani Phiri", "yamikani.phiri@example.mw", "0888112233"),
    ("Chikondi Mwale", "chikondi.mwale@example.mw", "0997654321"),
    ("Thoko Nyirenda", "thoko.nyirenda@example.mw", "0881445566"),
]

# (landlord index, title, type, district, area, beds, baths, price, period,
#  deposit, amenities, description)
LISTINGS = [
    (0, "3 bedroom house in Area 47, Sector 3", "House", "Lilongwe", "Area 47", 3, 2,
     650_000, "per month", 2,
     ["ESCOM electricity", "Piped water", "Water tank", "Walled & gated",
      "Parking / garage", "Tiled floors", "Fitted kitchen", "Garden"],
     "Quiet, fully walled property with a large garden and space for two cars. "
     "Master bedroom is self-contained. Borehole backup is being installed. "
     "Available from the beginning of next month."),

    (0, "Self-contained room in Area 25", "Self-contained room", "Lilongwe", "Area 25", 1, 1,
     85_000, "per month", 1,
     ["ESCOM electricity", "Piped water", "Walled & gated", "Tiled floors"],
     "Neat single room with its own bathroom and small kitchen area, in a "
     "compound with three other tenants. Ten minutes' walk to the market. "
     "Water is on the landlord's bill."),

    (1, "2 bedroom flat in Namiwawa, Blantyre", "Apartment / Flat", "Blantyre", "Namiwawa", 2, 1,
     420_000, "per month", 2,
     ["ESCOM electricity", "Piped water", "Water tank", "Security guard",
      "Parking / garage", "Internet ready", "Hot water / geyser"],
     "First floor flat in a block of four, with a shared guard at the gate. "
     "Close to the Blantyre CBD and easy access to a main road. Fibre already "
     "installed in the building."),

    (1, "Boys' quarters to let in Sunnyside", "Boys' quarters", "Blantyre", "Sunnyside", 1, 1,
     120_000, "per month", 1,
     ["ESCOM electricity", "Piped water", "Walled & gated", "Security guard"],
     "Separate two-room unit at the back of a family home, with its own "
     "entrance and bathroom. Suits a working single person or a student. "
     "Prepaid meter is separate from the main house."),

    (2, "4 bedroom family house in Katoto, Mzuzu", "House", "Mzuzu", "Katoto", 4, 3,
     700_000, "per month", 2,
     ["ESCOM electricity", "Solar power", "Borehole", "Water tank",
      "Walled & gated", "Parking / garage", "Fitted kitchen", "Servant quarters",
      "Garden"],
     "Large family house on a half-acre plot, with servant quarters and a "
     "borehole so water is never a problem. Solar backup covers lights and "
     "sockets during load shedding."),

    (2, "Single rooms in Chibavi, Mzuzu", "Single room", "Mzuzu", "Chibavi", 1, 1,
     35_000, "per month", 1,
     ["ESCOM electricity", "Piped water"],
     "Three rooms available in the same compound, sharing an outside bathroom "
     "and a washing area. Prepaid meter per room. Quiet neighbours, close to "
     "the tarmac road."),

    (3, "2 bedroom house near Zomba town", "House", "Zomba", "Sadzi", 2, 1,
     180_000, "per month", 1,
     ["ESCOM electricity", "Piped water", "Walled & gated", "Tiled floors",
      "Garden"],
     "Well-kept house with a small garden, fifteen minutes from Zomba town on "
     "foot. Newly painted inside. Landlord lives in Blantyre; a caretaker on "
     "site can show you around any afternoon."),

    (3, "Shop space on the main road, Ntcheu", "Shop / Office space", "Ntcheu", "Boma", 0, 1,
     150_000, "per month", 3,
     ["ESCOM electricity", "Piped water", "Tiled floors", "Security guard"],
     "Corner shop unit facing the M1 with a roller shutter and a small store "
     "room at the back. Good foot traffic from the bus stage. Suitable for a "
     "grocery, salon or agent booth."),

    (0, "Townhouse in Area 43, Lilongwe", "Townhouse", "Lilongwe", "Area 43", 3, 2,
     900_000, "per month", 2,
     ["ESCOM electricity", "Solar power", "Piped water", "Borehole",
      "Water tank", "Walled & gated", "Security guard", "Parking / garage",
      "Fitted kitchen", "Hot water / geyser", "Internet ready", "Furnished"],
     "Fully furnished townhouse in a gated complex of six, with 24-hour "
     "security, a shared borehole and solar backup. Suited to an expatriate or "
     "an organisation renting for staff. Price is negotiable for a 12-month lease."),

    (1, "Plot for sale in Chirimba, Blantyre", "Plot / Land", "Blantyre", "Chirimba", 0, 0,
     12_000_000, "for sale", 0,
     ["Walled & gated"],
     "Fully serviced 20 x 30 m plot with a perimeter wall already up and ESCOM "
     "on the boundary. Title deed is ready and clean. Serious buyers only — "
     "come and see the plot before we talk price."),
]


def placeholder_image(label: str, sublabel: str, index: int) -> bytes:
    """Draw a simple house placard so listing cards are not blank."""
    bg, ink = PALETTE[index % len(PALETTE)]
    img = Image.new("RGB", (1200, 900), bg)
    d = ImageDraw.Draw(img)

    # Roof and walls, drawn plainly — this is obviously not a photograph.
    d.polygon([(600, 250), (330, 470), (870, 470)], fill=ink)
    d.rectangle([390, 470, 810, 700], fill=ink)
    d.rectangle([555, 590, 645, 700], fill=bg)
    d.rectangle([440, 520, 520, 580], fill=bg)
    d.rectangle([680, 520, 760, 580], fill=bg)

    try:
        big = ImageFont.truetype("arialbd.ttf", 46)
        small = ImageFont.truetype("arial.ttf", 34)
    except OSError:
        big = small = ImageFont.load_default()

    d.text((600, 760), label[:40], fill=ink, font=big, anchor="mm")
    d.text((600, 815), sublabel, fill=ink, font=small, anchor="mm")

    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=88)
    return buf.getvalue()


def reset():
    from app.database import Base

    with SessionLocal() as db:
        for photo in db.scalars(select(Photo)).all():
            delete_photo_files(photo.filename)
    Base.metadata.drop_all(engine)
    print("Database cleared.")


def seed():
    init_db()
    with SessionLocal() as db:
        if db.scalar(select(Listing).limit(1)):
            print("Database already has listings — nothing to do. Use --reset first.")
            return

        landlords = []
        for name, email, phone in LANDLORDS:
            landlord = Landlord(
                name=name,
                email=email,
                phone=normalise_phone(phone),
                whatsapp=normalise_phone(phone),
                password_hash=hash_password("password123"),
            )
            db.add(landlord)
            landlords.append(landlord)
        db.flush()

        for i, (owner_i, title, ptype, district, area, beds, baths, price,
                period, deposit, amenities, description) in enumerate(LISTINGS):
            listing = Listing(
                owner_id=landlords[owner_i].id,
                title=title,
                description=description,
                property_type=ptype,
                district=district,
                area=area,
                bedrooms=beds,
                bathrooms=baths,
                price_mwk=price,
                price_period=period,
                deposit_months=deposit,
                amenities=",".join(amenities),
                views=(i * 37) % 190 + 12,
                contacts=(i * 7) % 23 + 1,
            )
            db.add(listing)
            db.flush()

            sub = f"{area}, {district}" if area else district
            for position in range(2):
                filename = save_upload(
                    placeholder_image(ptype, sub, i + position)
                )
                db.add(Photo(listing_id=listing.id, filename=filename, position=position))

        db.commit()
        print(f"Seeded {len(LANDLORDS)} landlords and {len(LISTINGS)} listings.")
        print("Sample login:  grace.banda@example.mw  /  password123")


if __name__ == "__main__":
    if "--reset" in sys.argv:
        reset()
    seed()
