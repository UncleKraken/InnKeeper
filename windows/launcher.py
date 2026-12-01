"""
InnKeeper for Windows.

Starts InnKeeper on this computer and opens it in the browser. A small window
shows the address other devices on the same network can use, with buttons to
open InnKeeper, open the backups folder, and stop.

Data lives in %LOCALAPPDATA%\\InnKeeper (database, backups, logs), so updating
or reinstalling the app never touches it.

Run with --selftest to start, check /health/, and exit (used by the build).
"""

import logging
import os
import secrets
import socket
import sys
import threading
import time
import urllib.request
import webbrowser
from datetime import datetime, timedelta
from pathlib import Path

APP_NAME = "InnKeeper"
PORT = int(os.environ.get("INNKEEPER_PORT", "8765"))


def app_root() -> Path:
    # PyInstaller unpacks into sys._MEIPASS; in development this file lives in windows/.
    return Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))


def data_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    path = Path(os.environ.get("INNKEEPER_DATA_DIR", Path(base) / APP_NAME))
    (path / "backups").mkdir(parents=True, exist_ok=True)
    (path / "logs").mkdir(parents=True, exist_ok=True)
    return path


def configure_environment(data: Path) -> None:
    key_file = data / "secret.key"
    if not key_file.exists():
        key_file.write_text(secrets.token_urlsafe(50), encoding="utf-8")
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
    os.environ["DJANGO_DEBUG"] = "0"
    os.environ["DJANGO_SECRET_KEY"] = key_file.read_text(encoding="utf-8").strip()
    os.environ["DATABASE_URL"] = "sqlite:///" + str(data / "innkeeper.sqlite3").replace("\\", "/")
    os.environ["INNKEEPER_BACKUP_DIR"] = str(data / "backups")
    os.environ["INNKEEPER_WINDOWS_APP"] = "1"
    os.environ["DJANGO_ALLOWED_HOSTS"] = "*"
    os.environ["DJANGO_SECURE_SSL_REDIRECT"] = "0"
    os.environ["DJANGO_SECURE_COOKIES"] = "0"
    sys.path.insert(0, str(app_root()))


def lan_address() -> str:
    """This computer's address on the business network (also without internet), or 127.0.0.1."""
    try:
        from apps.core.remote import lan_address as found

        if addr := found():
            return addr
    except Exception:  # noqa: S110 - fall back to the socket check below
        pass
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"


def qr_matrix(text: str) -> list[list[bool]]:
    import qrcode

    qr = qrcode.QRCode(border=2, error_correction=qrcode.constants.ERROR_CORRECT_M)
    qr.add_data(text)
    qr.make(fit=True)
    return qr.get_matrix()


def already_running() -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/health/", timeout=1.5) as r:
            return r.status == 200
    except Exception:
        return False


def copy_database(data: Path, prefix: str, keep: int = 5) -> Path:
    """A consistent copy of the SQLite file, made before migrating.

    A full backup can't be used here: it is written by the new version's code, which expects
    the new tables. Restore it by replacing innkeeper.sqlite3 with this file while InnKeeper is stopped.
    """
    import sqlite3

    target = data / "backups" / f"{prefix}-{datetime.now():%Y-%m-%d_%H%M%S}.sqlite3"
    src = sqlite3.connect(str(data / "innkeeper.sqlite3"))
    dst = sqlite3.connect(str(target))
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    for old in sorted((data / "backups").glob("before-update-*.sqlite3"))[:-keep]:
        old.unlink(missing_ok=True)
    return target


def single_instance() -> bool:
    """False if another InnKeeper is already starting or running on this computer."""
    global _MUTEX
    if os.name != "nt":
        return True
    import ctypes

    _MUTEX = ctypes.windll.kernel32.CreateMutexW(None, False, "Local\\InnKeeperApp")
    return ctypes.windll.kernel32.GetLastError() != 183  # ERROR_ALREADY_EXISTS


_MUTEX = None


def prepare_database(log) -> None:
    import django
    from django.core.management import call_command

    django.setup()
    from django.db import connection

    from apps import __version__

    data = data_dir()
    version_file = data / "version.txt"
    db_exists = (data / "innkeeper.sqlite3").exists()
    previous = version_file.read_text().strip() if version_file.exists() else ""
    if db_exists and previous and previous != __version__:
        # An update: keep a copy of the data from before migrating.
        try:
            path = copy_database(data, f"before-update-{previous}")
            log(f"Backup before update: {path.name}")
        except Exception as e:  # an unreadable old database shouldn't block startup
            log(f"Backup before update failed: {e}")
    call_command("migrate", interactive=False, verbosity=0)
    with connection.cursor() as c:
        c.execute("PRAGMA journal_mode=WAL;")  # better with several devices at once
    version_file.write_text(__version__)
    log(f"Database ready (version {__version__}).")


def daily_jobs(log, stop: threading.Event) -> None:
    """Daily automatic backup, the nightly room-charge posting and channel calendar sync (every 15 minutes)."""
    from django.db import close_old_connections
    from django.utils import timezone

    from apps.core.backup import backup_dir, save_backup_to_disk
    from apps.core.models import clear_settings_cache
    from apps.frontdesk.services import night_audit

    state = data_dir() / "last_audit.txt"
    while not stop.is_set():
        clear_settings_cache()  # pick up settings changed in the browser
        close_old_connections()
        try:
            autos = sorted(backup_dir().glob("auto-*.innkeeper"), key=lambda p: p.stat().st_mtime)
            if not autos or datetime.fromtimestamp(autos[-1].stat().st_mtime) < datetime.now() - timedelta(hours=20):
                save_backup_to_disk("auto", keep=30)
                log("Daily backup saved.")
            today = timezone.localdate().isoformat()
            if timezone.localtime().hour >= 3 and (not state.exists() or state.read_text().strip() != today):
                n = night_audit()
                state.write_text(today)
                log(f"Room charges posted for {n} stay(s).")
                from apps.frontdesk.privacy import remove_old_id_details

                n = remove_old_id_details()
                if n:
                    log(f"Old ID details removed for {n} guest(s).")
        except Exception as e:
            log(f"Daily job error: {e}")
        try:
            from apps.finance.summary import run as send_summary_if_due

            if send_summary_if_due():
                log("Daily summary emailed.")
        except Exception as e:
            log(f"Daily summary error: {e}")
        try:
            from apps.marketing.services import run_pending

            n = run_pending(limit=300)
            if n:
                log(f"{n} campaign email(s) sent.")
        except Exception as e:
            log(f"Campaign emails error: {e}")
        try:
            from apps.frontdesk.guest_messages import run as send_guest_messages

            n = send_guest_messages()
            if n:
                log(f"{n} guest message(s) emailed.")
        except Exception as e:
            log(f"Guest messages error: {e}")
        try:
            from apps.frontdesk.ical import sync_all

            for feed, r in sync_all().items():
                if r.error or r.created or r.updated or r.cancelled or r.conflicts:
                    log(f"Calendar {feed}: +{r.created} ~{r.updated} -{r.cancelled} {r.error}")
        except Exception as e:
            log(f"Calendar sync error: {e}")
        stop.wait(900)


def channel_jobs(log, stop: threading.Event) -> None:
    """Channel manager (Channex): new bookings every minute, availability and prices when they change,
    and a full refresh every night."""
    from django.db import close_old_connections

    from apps.core.models import HotelSettings, clear_settings_cache
    from apps.frontdesk.channex import sync

    last_full = None
    while not stop.is_set():
        clear_settings_cache()  # pick up settings changed in the browser (fiscal, Channex)
        close_old_connections()
        try:
            from apps.core.sync import run as copy_if_due

            copied = copy_if_due()
            if copied:
                log(f"Copy saved: {copied}")
        except Exception as e:
            log(f"Copy error: {e}")
        try:
            from apps.fiscal.services import resend_pending

            n = resend_pending()
            if n:
                log(f"Fiscal: {n} document(s) sent after a connection problem")
        except Exception as e:
            log(f"Fiscal resend error: {e}")
        try:
            if HotelSettings.objects.filter(pk=1, channex_enabled=True).exists():
                today = datetime.now().date()
                r = sync(force_push=last_full != today)
                last_full = today if not r["error"] else last_full
                if r["error"] or r["bookings"]:
                    log(f"Channel manager: {r['bookings']} booking update(s) {r['error']}")
        except Exception as e:
            log(f"Channel manager error: {e}")
        stop.wait(60)


def download_cloudflared(target: Path, log) -> None:
    """Cloudflare's tunnel program, from its official GitHub releases (about 50 MB, once)."""
    from apps.core.remote import CLOUDFLARED_URL

    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_suffix(".part")
    req = urllib.request.Request(CLOUDFLARED_URL, headers={"User-Agent": "InnKeeper"})
    with urllib.request.urlopen(req, timeout=60) as resp, open(part, "wb") as f:  # noqa: S310 (fixed https URL)
        final = resp.geturl()
        if not final.startswith(("https://github.com/", "https://objects.githubusercontent.com/", "https://release-assets.githubusercontent.com/")):
            raise RuntimeError(f"unexpected download address {final}")
        while chunk := resp.read(1 << 20):
            f.write(chunk)
    if part.stat().st_size < 5_000_000 or part.read_bytes()[:2] != b"MZ":
        part.unlink(missing_ok=True)
        raise RuntimeError("the download is not a Windows program")
    part.replace(target)
    log("Cloudflare Tunnel program downloaded.")


TUNNEL = {"proc": None}  # so Stop can end cloudflared too


def tunnel_jobs(log, stop: threading.Event) -> None:
    """Keep Cloudflare Tunnel running while it is switched on in Settings → Phones, tablets & remote access."""
    import subprocess

    from django.db import close_old_connections

    from apps.core import remote
    from apps.core.models import HotelSettings, clear_settings_cache

    proc = None
    started_token = ""
    failures = 0
    while not stop.is_set():
        clear_settings_cache()
        close_old_connections()
        try:
            hs = HotelSettings.load()
            wanted = hs.tunnel_enabled and hs.tunnel_token.strip()
            if proc is not None and (not wanted or hs.tunnel_token.strip() != started_token):
                proc.terminate()
                proc = None
                remote.write_status("off")
            if wanted:
                exe = remote.cloudflared_path()
                if not exe.exists():
                    remote.write_status("starting", "Downloading Cloudflare Tunnel…")
                    download_cloudflared(exe, log)
                if proc is None or proc.poll() is not None:
                    if proc is not None:
                        failures += 1
                        log(f"Tunnel stopped (exit {proc.returncode}); starting again.")
                    started_token = hs.tunnel_token.strip()
                    proc = subprocess.Popen(  # noqa: S603 (our own downloaded cloudflared, fixed arguments)
                        [str(exe), "tunnel", "--no-autoupdate", "run"],
                        env={**os.environ, "TUNNEL_TOKEN": started_token},  # not on the command line
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                    )
                    TUNNEL["proc"] = proc
                    time.sleep(5)
                if proc.poll() is None:
                    failures = 0
                    remote.write_status("running")
                else:
                    remote.write_status("error", "Cloudflare Tunnel stopped right away: check the token.")
            elif proc is None:
                remote.write_status("off")
        except Exception as e:
            log(f"Tunnel error: {e}")
            remote.write_status("error", str(e))
        stop.wait(30 if failures < 5 else 300)
    if proc is not None:
        proc.terminate()
        remote.write_status("off")


# Cloudflare Tunnel runs on this computer and says the visitor came over https. Waitress drops that
# header unless the sender is trusted: trust it only from this computer, or sign-in through the
# tunnel fails Django's CSRF check (the page looks like plain http) and cookies aren't Secure.
PROXY_OPTIONS = {
    "trusted_proxy": "127.0.0.1",
    "trusted_proxy_headers": {"x-forwarded-proto"},
    "clear_untrusted_proxy_headers": True,
}


def serve(log, ready: threading.Event) -> None:
    from waitress import serve as waitress_serve

    from config.wsgi import application

    try:
        # Waitress shares a port another program already uses (SO_REUSEADDR on Windows), so
        # check first with an exclusive bind; otherwise the browser would open the other program.
        probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        try:
            probe.bind(("0.0.0.0", PORT))
        finally:
            probe.close()
    except OSError as e:
        log(f"Could not start on port {PORT}: {e}. Close the program using it, or set INNKEEPER_PORT.")
        SERVE_ERROR.append(str(e))
        ready.set()
        return
    ready.set()
    try:
        waitress_serve(
            application,
            host="0.0.0.0",
            port=PORT,
            threads=8,
            ident=APP_NAME,
            _quiet=True,
            **PROXY_OPTIONS,
        )
    except OSError as e:
        log(f"Could not start on port {PORT}: {e}. Close the program using it, or set INNKEEPER_PORT.")
        SERVE_ERROR.append(str(e))


SERVE_ERROR: list[str] = []


def selftest_fiscal() -> None:
    """Sign and verify a fiscal XML with a throw-away key: proves lxml and cryptography work in the .exe."""
    from datetime import UTC
    from datetime import datetime as dt

    from cryptography import x509
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID
    from lxml import etree

    from apps.fiscal import cis, signing

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "selftest")])
    now = dt.now(UTC)
    cert = (
        x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key()).serial_number(1)
        .not_valid_before(now).not_valid_after(now + timedelta(days=1)).sign(key, hashes.SHA256())
    )
    c = signing.Certificate(key, cert)
    root = etree.Element(f"{{{cis.NS}}}RegisterCashDepositRequest", nsmap={None: cis.NS}, Id="Request", Version="3")
    signing.sign_xml(root, c)
    if not signing.verify_xml(root, key.public_key()):
        raise RuntimeError("signature does not verify")
    signing.iic(c, ["L00000000A", "2026-01-01T00:00:00+01:00", "1", "bu", "tcr", "sw", "1.00"])


def selftest_copy() -> None:
    """A password-protected backup must open again in the .exe (encryption for the automatic copies)."""
    from apps.core import backup

    sealed = backup.encrypt(backup.export_full(), "selftest")
    assert backup.read_file(sealed, "selftest")["kind"] == "full"


def run_selftest() -> int:
    data = data_dir()
    configure_environment(data)
    prepare_database(print)
    try:
        selftest_fiscal()
        print("Fiscal signing OK")
    except Exception as e:  # the frozen build must be able to sign fiscal receipts
        print(f"SELFTEST FAILED: fiscal signing: {e!r}")
        return 1
    try:
        selftest_copy()
        print("Encrypted copy OK")
    except Exception as e:
        print(f"SELFTEST FAILED: encrypted copy: {e!r}")
        return 1
    ready = threading.Event()
    threading.Thread(target=serve, args=(print, ready), daemon=True).start()
    ready.wait(30)
    for _ in range(30):
        if already_running():
            print("SELFTEST OK")
            return 0
        time.sleep(1)
    print("SELFTEST FAILED")
    return 1


def attach_file_logging(path: Path) -> logging.Handler:
    """Send the app's own warnings and errors (failed fiscal sends, sync problems, page crashes) to the
    monthly log file. A windowed .exe has no console, so without this they would be lost."""
    handler = logging.FileHandler(path, encoding="utf-8")
    handler.setLevel(logging.WARNING)
    handler.setFormatter(logging.Formatter("%(asctime)s  %(levelname)s %(name)s: %(message)s", "%Y-%m-%d %H:%M:%S"))
    logging.getLogger().addHandler(handler)
    return handler


def main() -> int:
    # A windowed .exe has no console; give Python somewhere harmless to write.
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w")  # noqa: SIM115
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w")  # noqa: SIM115
    if "--selftest" in sys.argv:
        out = data_dir() / "logs" / "selftest.txt"
        sys.stdout = sys.stderr = out.open("w", encoding="utf-8")
        try:
            return run_selftest()
        except BaseException:
            import traceback

            traceback.print_exc()
            return 1
        finally:
            sys.stdout.flush()

    local_url = f"http://localhost:{PORT}/"
    if already_running() or not single_instance():
        webbrowser.open(local_url)
        return 0

    data = data_dir()
    log_file = (data / "logs" / f"{datetime.now():%Y-%m}.log").open("a", encoding="utf-8")
    lines: list[str] = []

    def log(msg: str) -> None:
        line = f"{datetime.now():%Y-%m-%d %H:%M:%S}  {msg}"
        lines.append(line)
        log_file.write(line + "\n")
        log_file.flush()

    configure_environment(data)
    try:
        prepare_database(log)
    except Exception as e:
        log(f"Could not prepare the database: {e}")
        raise
    attach_file_logging(data / "logs" / f"{datetime.now():%Y-%m}.log")  # after Django set up its logging

    stop = threading.Event()
    ready = threading.Event()
    threading.Thread(target=serve, args=(log, ready), daemon=True).start()
    threading.Thread(target=daily_jobs, args=(log, stop), daemon=True).start()
    threading.Thread(target=channel_jobs, args=(log, stop), daemon=True).start()
    threading.Thread(target=tunnel_jobs, args=(log, stop), daemon=True).start()
    ready.wait(30)
    for _ in range(40):
        if SERVE_ERROR or already_running():
            break
        time.sleep(0.25)
    lan_url = f"http://{lan_address()}:{PORT}/"
    if not SERVE_ERROR:
        log(f"Running at {local_url} and {lan_url}")
        webbrowser.open(local_url)

    try:
        import tkinter as tk
    except ImportError:  # no GUI available: keep serving until interrupted
        try:
            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            return 0

    root = tk.Tk()
    root.title(APP_NAME)
    root.geometry("440x470")
    root.resizable(False, False)
    root.configure(bg="#16202f")
    ico = app_root() / "windows" / "innkeeper.ico"
    if ico.exists():
        try:
            root.iconbitmap(str(ico))
        except tk.TclError:
            pass

    def label(text, size=10, bold=False, fg="#dfe5ee", pady=2):
        w = tk.Label(root, text=text, bg="#16202f", fg=fg, font=("Segoe UI", size, "bold" if bold else "normal"))
        w.pack(pady=pady)
        return w

    label("InnKeeper", 16, True, "#ffffff", (16, 2))
    if SERVE_ERROR:
        label(f"Porta {PORT} është e zënë · Port {PORT} is in use", 10, True, "#f08a7e")
    else:
        label("InnKeeper po punon · is running", 10, False, "#b9c3d2")
    label("Në këtë kompjuter · On this computer:", 9, False, "#7d8899", (12, 0))
    label(local_url, 11, True, "#d9b679", 0)
    label("Pajisjet e tjera në Wi-Fi · Other devices on Wi-Fi:", 9, False, "#7d8899", (8, 0))
    lan_label = label(lan_url, 11, True, "#d9b679", 0)
    qr_size = 150
    qr_canvas = tk.Canvas(root, width=qr_size, height=qr_size, bg="#ffffff", highlightthickness=0)
    qr_canvas.pack(pady=(8, 0))
    label("Skanoje me kamerën e telefonit · Scan with the phone's camera", 8, False, "#7d8899", (2, 0))

    def draw_qr(text: str) -> None:
        qr_canvas.delete("all")
        try:
            matrix = qr_matrix(text)
        except Exception as e:  # the address is still shown as text
            log(f"QR code failed: {e}")
            return
        cell = qr_size / len(matrix)
        for y, row in enumerate(matrix):
            for x, dark in enumerate(row):
                if dark:
                    qr_canvas.create_rectangle(x * cell, y * cell, (x + 1) * cell, (y + 1) * cell, fill="#000000", width=0)

    draw_qr(lan_url)
    shown = {"url": lan_url}

    def refresh_address() -> None:
        # The router may give this computer a new address (after a power cut, say): keep the window right.
        url = f"http://{lan_address()}:{PORT}/"
        if url != shown["url"]:
            shown["url"] = url
            lan_label.config(text=url)
            draw_qr(url)
            log(f"Network address changed: {url}")
        root.after(60_000, refresh_address)

    root.after(60_000, refresh_address)

    bar = tk.Frame(root, bg="#16202f")
    bar.pack(pady=16)

    def button(text, cmd, primary=False):
        tk.Button(
            bar,
            text=text,
            command=cmd,
            relief="flat",
            padx=12,
            pady=6,
            cursor="hand2",
            bg="#0e6e64" if primary else "#2f3d52",
            fg="#ffffff",
            activebackground="#0a5a52",
            activeforeground="#ffffff",
            font=("Segoe UI", 9, "bold"),
        ).pack(side="left", padx=4)

    def quit_app():
        stop.set()
        if TUNNEL["proc"] is not None and TUNNEL["proc"].poll() is None:
            TUNNEL["proc"].terminate()
        try:  # a last copy, so the other place has everything up to the moment InnKeeper stopped
            from apps.core.sync import run as copy_now

            copy_now(if_changed=True)
        except Exception as e:
            log(f"Copy on stop failed: {e}")
        root.destroy()

    button("Hap · Open", lambda: webbrowser.open(local_url), True)
    button("Kopjet rezervë · Backups", lambda: os.startfile(str(data / "backups")))  # noqa: S606
    button("Ndalo · Stop", quit_app)
    root.protocol("WM_DELETE_WINDOW", root.iconify)  # closing the window keeps InnKeeper running
    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
