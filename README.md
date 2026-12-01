# InnKeeper

**Hotel, restaurant, bar and services management — in one web app.**
Albanian and English. Runs on any device with a browser. Free.

**Website:** https://unclekraken.github.io/InnKeeper/ · **Download:** [latest Windows installer](https://github.com/UncleKraken/InnKeeper/releases/latest)

InnKeeper covers the whole property: the front desk, housekeeping, maintenance, and every place that sells something — restaurant, bar, café, spa, room service, minibar, laundry, transfers, events. Each sale is either paid on the spot or charged to the guest's room, and lands on one bill at check-out.

It adapts to the business: a setup wizard asks whether you run a **hotel**, a **guesthouse** or a **restaurant/bar/café**, and switches on only the parts you need.

> Version 2 is a complete rewrite. The original university project (CustomTkinter desktop app) is preserved on the [`uni-project`](https://github.com/UncleKraken/InnKeeper/tree/uni-project) branch.

---

## What it does

| Area | Highlights |
|---|---|
| **Front desk** | Room rack (calendar timeline), reservations with double-booking protection and room capacity checks, check-in / check-out, online check-in before arrival (ID details of everyone in the room), guest profiles with ID documents, booking sources (walk-in, phone, Booking.com, Airbnb…), daily breakfast list (included or charged to the room) |
| **Guest bill (folio)** | Room nights, extras and outlet charges in one place; cash / card / bank transfer payments; refunds; printable invoice; check-out blocked until the bill is settled (manager override for company invoices) |
| **Outlets (POS)** | Any number of outlets of any kind. Guests order from a QR code on their table (staff accept before it reaches the bill and kitchen) and can pay the bill by card from their phone. Touch-friendly ordering that works on phones, item options (sizes, extras), happy hour / time-based prices, table bookings shown on the floor plan, club tables with a minimum spend, one-tap entrance / ticket sales, customer accounts (tabs) with credit limits, staff shifts with cash-up, tips, discounts with staff limits, split and mixed payments, cash change calculator, cash in a second currency (euros on a lek bill, with both drawers counted at day close), move/merge tables, charge to room, sold-out items |
| **Kitchen & bar** | Send orders to stations (Kitchen, Bar…); live kitchen display with sound, waiting time and Start → Ready; ready tables flagged on the waiter's floor plan; items removed after sending shown crossed out |
| **Printing** | ESC/POS thermal printers over the network (IP:9100) or installed in Windows; bills, receipts and kitchen tickets print directly; cash drawer kick; print log with retry |
| **Floor plans** | Drag-and-drop editor: move, resize, rename and renumber tables, square/round/long shapes, areas such as Inside and Terrace. The POS shows the real layout |
| **Receipts & menus** | Numbered receipts with logo, VAT breakdown and change, 58/80 mm thermal printing, receipt history with reprint and manager void. Guest menu on phones via QR code (Albanian/English), printable A4 menu and QR table cards |
| **Prices & online booking** | Seasons (percentage or fixed price per room type, minimum stay) priced night by night; public booking page (Albanian/English) with room photos, deposit by bank transfer, request → confirm/decline by reception, guest and staff emails over your own SMTP |
| **Groups & channels** | Group bookings (many rooms at once, one shared bill, bulk check-in/out); full channel manager connection through Channex (availability, nightly prices and minimum stays out; bookings, changes and cancellations in, every minute) for Booking.com, Airbnb, Expedia and 50+ channels; simple iCal calendar sync as an alternative; guest register for the authorities (print / Excel) |
| **Card payments** | Deposits and bills paid by card through POK or Paysera (both accept Albanian businesses): pay button on the booking page, payment links from reception (email / copy), confirmations verified with the provider and posted to the guest bill |
| **Fiscalization** | Direct connection to the Albanian tax authority (DPT/CIS): every paid bill and guest bill is signed with the business's certificate and registered, with NSLF, NIVF and verification QR code on the receipt and invoice. Accommodation and main VAT rates, corrective invoices for voids, daily cash deposit, offline mode with automatic resend within 48 hours, test system |
| **Regulars** | Customer tabs (pay later), loyalty stamp cards (every Nth item free), gift vouchers sold at the till and spent over several visits |
| **Stock** | Stock items and suppliers, recipes per menu item (sales and room charges take stock automatically, voids put it back), orders to suppliers from the low-stock list (WhatsApp, email or print, received as a delivery), deliveries with average cost and optional expense, waste, stock counts with variance, low-stock alerts, cost of sales report |
| **Staff** | Clock-in/out (menu button or shared-till PIN pad), weekly schedule with positions, attendance report (late, no-shows, forgotten clock-outs, Excel), employee details for managers, leave requests and shift swaps, monthly payroll (gross pay with overtime, night and holiday extras, approve, Excel) |
| **Housekeeping** | Room status board by floor, tasks created automatically at check-out, assign to staff, start → done, minibar check charged to the room |
| **Maintenance** | Tickets with priority and assignee; a ticket can take a room out of order until resolved |
| **Contacts & marketing** | One contact list from guests, loyalty cards, accounts and table bookings; consent recorded (booking form, sign-up QR page, reception); email campaigns with one-click unsubscribe; WhatsApp numbers export |
| **Group** | Several businesses, one owner: each keeps its own data and shares a read-only summary; the owner sees all of them on one page, with a month report; goods can be moved between businesses with a transfer code |
| **Finance** | Revenue, expenses and profit; tourist tax per guest or room with the monthly list for the municipality; end-of-day cash count with printable Z report; best sellers, sales by staff and busiest hours; occupancy, ADR, RevPAR; unpaid bills; ledger, sales, stock and guest register as real Excel files (.xlsx) or CSV; the owner's daily summary by email |
| **Settings** | Setup wizard for hotels, guesthouses, restaurants and night bars/clubs, business day that can end after midnight, import of menu, stock and guests from Excel (.xlsx or CSV) with preview, a sample business to try everything first, business details, receipt design with preview, modules on/off, staff and roles, two-step sign-in with an authenticator app (can be required for managers), activity log |
| **Backups** | Full backup (move to a new computer) and settings-only export (second location), restore with preview and automatic safety copy, daily automatic backups |
| **Help** | Built-in user guide in Albanian and English, getting-started checklist for new businesses |

### Security and data integrity
- Passwords and till PINs hashed (Django PBKDF2); never shown, only replaced. Shared tills switch staff by name and PIN and lock themselves when idle. Lockout after 5 failed sign-ins.
- Role-based access: Manager, Reception, Housekeeping, Maintenance, Service staff (optionally limited to specific outlets), Kitchen & bar (order screens only), Finance (also stock).
- Money is stored as exact decimals, never floats.
- Nothing financial is deleted. Mistakes are **voided** by a manager with a reason, and every action is written to the activity log.
- Bookings for the same room are serialised with a database lock, so two receptionists can't double-book a room at the same moment.
- CSRF protection, secure cookies and HSTS when served over HTTPS.

---

## Windows app

Download **InnKeeper-Setup-x.y.z.exe** from the [Releases page](https://github.com/UncleKraken/InnKeeper/releases) and run it. It adds an InnKeeper icon; opening it starts InnKeeper and opens it in your browser. On first start you create the manager account and the setup wizard does the rest.

> **“Windows protected your PC”?** InnKeeper is free and its installer isn't code-signed, so Windows warns the first time. Click **More info → Run anyway**. Step-by-step help (browser warnings, antivirus, checking the file's SHA-256) in English and Albanian: [docs/windows-install.md](docs/windows-install.md).

- Data is kept in `%LOCALAPPDATA%\InnKeeper` (database, daily backups, logs), so updating or reinstalling never touches it.
- **Install it on one computer only.** Other computers, phones and tablets on the same Wi-Fi (waiters' tablets, the housekeeper's phone) need nothing installed: they scan the QR code in the InnKeeper window, or open the address shown there, and can *Add to Home Screen*. Everything is saved on the main computer. The installer adds a Windows Firewall rule that lets in only devices on the local network (and Tailscale). Each person signs in with their own account, or taps their name and PIN on a shared till; their role decides what they can open.
- When a new version is published, managers see a notice in the app. **Settings → Updates → Update now** downloads it from GitHub, checks its SHA-256, saves a backup and installs it; InnKeeper reopens by itself.
- **Automatic copies:** Settings → Backup & restore → *Automatic copies to another place* keeps a full, verified copy on a USB drive or in a OneDrive / Google Drive / Dropbox folder (optionally password-encrypted), thinned out over time. The dashboard warns when it stops working.

The installer is built automatically by GitHub Actions (`.github/workflows/windows.yml`) on every push; pushing a tag such as `v2.1.0` publishes it as a release.

## Try it in 2 minutes (developers)

Requires Python 3.11+.

```bash
git clone https://github.com/UncleKraken/InnKeeper.git
cd InnKeeper
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
echo "DJANGO_DEBUG=1" > .env
python manage.py migrate
python manage.py seed_demo --password demo-pass-2026
python manage.py runserver
```

(Skip `seed_demo` to start empty: you'll be asked to create the first manager account and run the setup wizard.)

Open http://127.0.0.1:8000 and sign in as `manager`, `reception`, `housekeeping`, `maintenance`, `waiter`, `bar`, `spa`, `finance` or `kitchen` (password `demo-pass-2026`). Each role sees only its own tools.

Run the tests with `python manage.py test`.

---

## Going live at a hotel

1. **Server.** Any small Linux server or a PC on the hotel network. Docker is the easiest route:
   ```bash
   cp .env.example .env        # set DJANGO_SECRET_KEY, DJANGO_ALLOWED_HOSTS, POSTGRES_PASSWORD
   docker compose up -d
   ```
   This runs InnKeeper, PostgreSQL, and the nightly room-charge job. Open the site and create the first manager account.
2. **HTTPS.** Put it behind a reverse proxy (Caddy, Nginx, or Cloudflare Tunnel: `cloudflared tunnel run --token …` pointing at the web service) with a certificate. The Windows app runs Cloudflare Tunnel itself from *Settings → Phones, tablets & remote access*; for the owner's phone, Tailscale is the private alternative. On a closed office LAN without HTTPS, set `DJANGO_SECURE_SSL_REDIRECT=0`.
3. **Set up the business.** The setup wizard runs on first sign-in. Then follow the getting-started checklist on the dashboard.
4. **Nightly room charges.** `python manage.py night_audit` posts last night's room charge for every in-house guest, so revenue is reported on the right day. The Docker setup runs it at 03:00; otherwise schedule it with cron or Windows Task Scheduler. Check-out always posts any nights still missing, so a missed run never loses money.
5. **Guest messages.** `python manage.py guest_messages` emails arrival information and review requests when due (Settings → Guest messages). Docker and the Windows app run it every 15 minutes.
6. **Campaign emails.** `python manage.py send_campaigns` sends campaign emails still waiting (they normally go out at once in the background). Docker and the Windows app run it every 15 minutes.
7. **Channel calendars.** `python manage.py sync_calendars` reads the Booking.com / Airbnb calendars added under *Rooms & rates → Calendar links*. Docker runs it every 15 minutes, and so does the Windows app; elsewhere schedule it with cron. Channels can only read InnKeeper's room links if the site is reachable from the internet (set the public web address in Settings).
8. **Channel manager and card payments.** Both need InnKeeper reachable from the internet (public web address in Settings). `python manage.py sync_channel_manager` fetches bookings and sends availability; Docker and the Windows app run it every minute. Card payment confirmations arrive at `/pay/…`, the Channex webhook at `/channex/webhook/…`.
9. **Backups.** Schedule `python manage.py backup` daily (keeps the newest 30 in `INNKEEPER_BACKUP_DIR`) and copy them off the server. *Settings → Backup & restore* downloads or restores backups from the browser.

`/admin/` (Django admin) is available to superusers for advanced fixes; the ledger is read-only there.

### Before using it for real money in Albania
- **Certified fiscal software.** Software that issues fiscal receipts in Albania must be certified by a commission of AKSHI and the tax office (VKM 239/2020, amended by VKM 433/2021); the certificate gives the software and maintainer codes. **InnKeeper is not certified.** For real receipts it fiscalizes **through fature.al**, a certified provider on the tax office's list (Settings → Fiscalization → Through fature.al): fature.al signs and registers each sale under its own certification and InnKeeper prints the codes it returns. The connection follows fature.al's published API and is tested against it in InnKeeper's tests; try it on demo.fature.al (its test system) before going live. Sending directly to the tax office (built to its specifications and validated against the official schemas) works on the test system, or with the codes of a certified software. Without a certified software code every receipt is rejected (error 42).
- **Fiscalisation.** Enable *Settings → Fiscalization* with the electronic seal certificate and the self-care codes (business unit, TCR, software, maintainer, operators). Test on the tax authority's test system first; *Finance → Fiscal* lists every document and its status. `python manage.py fiscal_resend` sends waiting documents (the Windows app and Docker do this every minute). The built-in help has a full go-live checklist.
- **Personal data.** Guest IDs and contact details are personal data under Law 124/2024 on personal data protection. Limit staff access, keep backups secure, and set a retention period.

---

## Project layout

```
config/            settings, URLs, WSGI
apps/
  core/            hotel settings, dashboard, activity log, shared UI helpers
  accounts/        staff, roles, sign-in, permissions
  frontdesk/       room types, rooms, guests, reservations, invoices
  housekeeping/    room status, cleaning tasks, maintenance tickets
  outlets/         restaurant/bar/spa/… menus, tables, orders, POS
  finance/         folios, charges, payments, reports
  inventory/       stock items, suppliers, recipes, deliveries, counts
  payments/        card payment links (POK, Paysera)
  fiscal/          fiscalization with the tax authority (signing, SOAP, offline queue)
templates/         HTML templates (one folder per app)
static/            CSS and icons (no build step, works offline)
locale/sq/         Albanian translations
```

Business rules live in each app's `services.py` (e.g. `frontdesk/services.py: check_out`), so views stay thin and the rules are tested directly.

### Translations
Interface text is in English in the code and translated in `locale/sq/LC_MESSAGES/django.po`. After changing text:
```bash
python manage.py makemessages -l sq
# edit django.po
python manage.py compilemessages
```
Each user can switch language (SQ / EN) from the sidebar; the choice is remembered.

## Ideas and requests
InnKeeper grows from what real businesses need. Suggest a feature or report a problem under [Issues](https://github.com/UncleKraken/InnKeeper/issues).
