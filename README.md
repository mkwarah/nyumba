# Nyumba Direct

A housing marketplace for Malawi where landlords post their own properties and
tenants contact them directly — no agents, no viewing fees, no commission.

Every listing carries the landlord's own WhatsApp and phone number. Tapping
"WhatsApp the landlord" opens WhatsApp with a message already written, quoting
the house and the price. The platform never sits in the middle of the
conversation and never touches anyone's money.

## Running it

```bash
python -m pip install -r requirements.txt
```

```bash
python seed.py
```

```bash
python -m uvicorn app.main:app --reload --port 8010
```

Then open <http://localhost:8010>.

`seed.py` loads four sample landlords and ten listings across Lilongwe,
Blantyre, Mzuzu, Zomba and Ntcheu. Sample login:
`grace.banda@example.mw` / `password123`. Run `python seed.py --reset` to wipe
and start again.

## What is here

| Area | Detail |
| --- | --- |
| Browse | Search by keyword, district/city, property type, minimum bedrooms and price range; sort by newest or price; 12 per page |
| Listing page | Photo gallery, facts, description, amenities, and the landlord's contact card |
| Contact | WhatsApp deep link (`wa.me`), `tel:` and `sms:` links — each tap counted so landlords see demand |
| Landlord accounts | Email + password, PBKDF2-hashed; Malawian mobile numbers normalised from `0991…`, `+265 991…` or `265991…` |
| Posting | Title, type, district, area, bedrooms, bathrooms, price + period, deposit, description, 15 amenities, up to 6 photos |
| Managing | Edit, delete, remove individual photos, mark taken/available (taken listings drop out of search) |
| Dashboard | Per-listing and total views and contact taps |
| Safety | A checklist page, because disintermediating also removes the person who would have vetted the listing |

## Built for the conditions

- **Mobile-first.** Every screen is designed at 375 px first. A sticky
  WhatsApp/Call bar follows you down the listing page on a phone.
- **Cheap on data.** The full browse page with ten photo listings is about
  **106 KB** across 11 requests, with **zero external requests** — no CDN, no web
  fonts, no analytics, no JavaScript framework. Uploads are re-encoded to a
  1400 px JPEG plus a 640 px thumbnail (~2 KB each), so a 6 MB phone photo never
  reaches a tenant's bundle.
- **WhatsApp as the channel**, since that is where Malawians already negotiate.
- **Districts plus Mzuzu**, because people search for the city they live in.
- **Kwacha only**, formatted `MK 650,000`.

## Layout

```
nyumba/
├── app/
│   ├── main.py        routes: browse, listing, contact, auth, dashboard
│   ├── models.py      Landlord, Listing, Photo
│   ├── malawi.py      districts, property types, amenities, phone + kwacha helpers
│   ├── images.py      upload re-encoding and thumbnails
│   ├── security.py    PBKDF2 password hashing (standard library only)
│   ├── database.py    SQLite engine and session
│   ├── templates/     Jinja2
│   └── static/        one stylesheet, uploaded photos
├── seed.py            sample data with locally drawn placeholder images
└── nyumba.db          created on first run
```

## Before real users touch it

The app is complete and tested for the flows above, but three things are
deliberately not in this version and matter for a public launch:

1. **Phone verification.** Anyone can register with a number they do not own.
   An SMS one-time code (Africa's Talking and Twilio both cover Malawi) would
   stop the most common fake-listing pattern, and a "verified number" badge
   gives honest landlords an advantage.
2. **Abuse handling.** There is no "report this listing" button and no admin
   view. Both are needed the week you launch, not later.
3. **Production hosting.** SQLite and local disk are right for one server and
   fine to start with; move photos to object storage before you scale out, and
   put the app behind HTTPS (session cookies should be `secure` in production).
   Set `NYUMBA_SECRET` to a fixed random value on the server so sessions survive
   a restart.

Worth considering next: saved searches with a WhatsApp or SMS alert when a
matching house is posted, since most tenants look for weeks; and a listing
expiry so the board does not fill with houses rented six months ago.
