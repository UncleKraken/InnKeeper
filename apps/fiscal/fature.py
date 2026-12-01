"""
Fiscalization through fature.al, a certified fiscal software provider (Ei3 Software Solution, on the tax
office's list of certified producers).

InnKeeper itself is not certified software (VKM 239/2020). In this mode it sends each sale to fature.al's
API; fature.al signs it with the business's certificate under its own certified software code, registers
it with the tax office and answers with the NSLF (iic), NIVF (fic), the number and the verification link.

API reference: https://fature.al/docs/api/en (v1). Everything here follows it:
- headers: Authorization: Bearer <token>, X-Client-Id, X-Client-Secret, User-Agent "<app>/<version>";
- POST /invoice/cash, /invoice/noncash, /invoice/e-invoice with an `internalId` that is also the
  idempotency key (sending it again returns the same invoice, never a second one);
- POST /invoice/cancel-by-internal-id/{internalId} reverses a whole invoice;
- POST /invoice/details/{internalId} reads it back (fic is null while the tax office is unreachable:
  fature.al keeps retrying by itself);
- POST /cash-register/open-balance reports the opening cash.
"""

import json
import ssl
import urllib.error
import urllib.request
from decimal import Decimal

from . import cis

BASE = {True: "https://demo.fature.al/api/v1", False: "https://fature.al/api/v1"}
PROVIDER = "fature"

# InnKeeper's fiscal payment types (cis.PAY_TYPES) → fature.al payment_method.
CASH_METHODS = {"BANKNOTE": "BANKNOTE", "CARD": "CARD", "SVOUCHER": "SVOUCHER", "COMPANY": "COMPANY"}
NONCASH_METHODS = {"ACCOUNT": "TRANSFER", "OTHER": "TRANSFER"}
UNIT_NIGHT, UNIT_PIECE = "DAY", "C62"


def internal_id(doc) -> str:
    """Unique per business per year, and the same every time the document is sent again."""
    return f"innkeeper-{doc.pk}"


def _money(value) -> float:
    return float(Decimal(str(value)).quantize(Decimal("0.01")))


def _number(value):
    d = Decimal(str(value))
    return int(d) if d == d.to_integral_value() else float(d)


def _lines(payload: dict, einvoice: bool) -> list[dict]:
    out = []
    for x in payload["lines"]:
        qty, price = Decimal(str(x["quantity"])), Decimal(str(x["unit_price"]))
        vat = x.get("vat_rate")
        line = {
            "product_name": x["name"][:200],
            "product_code": (x.get("code") or "item")[:50],
            "unit": x["unit"],
            "quantity": _number(abs(qty)),
            "price": _money(price),
            "total": _money(price * abs(qty)),
            "vat": _number(vat) if vat is not None else 0,
        }
        if vat is None:  # the business isn't registered for VAT
            line["vat_exempt_type"] = "TYPE_1"
        if einvoice:
            line["unit_code"] = UNIT_NIGHT if x.get("code") == "accommodation" else UNIT_PIECE
        out.append(line)
    return out


def _client(buyer: dict | None, *, required: bool, hs=None) -> dict | None:
    """fature.al's client from InnKeeper's fiscal buyer (buyer.payload: IDType, IDNum, Name, Address, Town, Country)."""
    if buyer and buyer.get("IDNum"):
        return {
            "name": buyer.get("Name") or "-",
            "address": buyer.get("Address") or "-",
            "city": buyer.get("Town") or "-",
            "country": buyer.get("Country") or "ALB",
            "id": {"type": buyer.get("IDType") or "NUIS", "id": buyer["IDNum"]},
        }
    if required:  # a private person paying by bank transfer
        town = (getattr(hs, "fiscal_town", "") or "-") if hs else "-"
        return {"name": "Klient privat", "address": "-", "city": town, "country": "ALB"}
    return None


def build(doc, hs) -> tuple[str, dict]:
    """The endpoint and JSON body for a document (not for corrections: see cancel())."""
    p = doc.payload
    inv = p["invoice"]
    body = {"internalId": internal_id(doc), "lines": _lines(p, einvoice=inv.get("is_einvoice"))}
    currency = (p.get("currency") or "ALL").upper()
    if currency != "ALL":
        body["currency"] = currency
        if p.get("ex_rate"):
            body["exchange_rate"] = _number(p["ex_rate"])
    payments = sorted(p.get("payments") or [], key=lambda x: Decimal(x["amount"]), reverse=True)
    main = payments[0]["type"] if payments else "BANKNOTE"
    if inv.get("is_einvoice"):
        body.update(doc_type="380", process="P1", client=_client(p.get("buyer"), required=True, hs=hs))
        if hs.bank_iban:
            body["bank_account_iban"] = hs.bank_iban
        return "/invoice/e-invoice", body
    if doc.type_of_inv == "NONCASH":
        body["payment_method"] = NONCASH_METHODS.get(main, "TRANSFER")
        body["client"] = _client(p.get("buyer"), required=True, hs=hs)
        if hs.bank_iban:
            body["bank_account_iban"] = hs.bank_iban
        return "/invoice/noncash", body
    body["payment_method"] = CASH_METHODS.get(main, "BANKNOTE")
    client = _client(p.get("buyer"), required=False)
    if client:
        body["client"] = client
    return "/invoice/cash", body


def request(path: str, body: dict | None, hs, *, timeout: int = 15) -> dict:
    """POST to fature.al. Raises cis.CISUnavailable (send again later) or cis.CISError (fix and resend)."""
    from apps import __version__

    req = urllib.request.Request(BASE[hs.fiscal_test] + path, data=json.dumps(body or {}).encode(), method="POST")
    req.add_header("Content-Type", "application/json")
    req.add_header("Accept", "application/json")
    req.add_header("Authorization", f"Bearer {hs.fature_token.strip()}")
    req.add_header("X-Client-Id", hs.fature_client_id.strip())
    req.add_header("X-Client-Secret", hs.fature_client_secret.strip())
    req.add_header("User-Agent", f"InnKeeper/{__version__}")
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=ssl.create_default_context()) as resp:  # noqa: S310
            status, raw = resp.status, resp.read()
    except urllib.error.HTTPError as e:
        status, raw = e.code, e.read()
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise cis.CISUnavailable(str(getattr(e, "reason", e))) from e
    try:
        data = json.loads(raw or b"{}")
    except ValueError:
        data = {}
    if status in (409, 429, 500, 502, 503, 504):  # busy, in progress or down: same internalId later
        raise cis.CISUnavailable(f"fature.al HTTP {status}: {_message(data)}".strip(": "))
    if status >= 400 or not (data.get("status") is True or data.get("success") is True):
        raise cis.CISError(f"fature.al: {_message(data) or f'HTTP {status}'}", str(status) if status >= 400 else "")
    return data.get("data") or {}


def _message(data: dict) -> str:
    msg = str(data.get("message") or "").strip()
    errors = data.get("errors")
    if isinstance(errors, dict):
        errors = [f"{k}: {', '.join(v) if isinstance(v, list) else v}" for k, v in errors.items()]
    if errors:
        msg = f"{msg} ({'; '.join(map(str, errors))})" if msg else "; ".join(map(str, errors))
    return msg[:450]


def invoice_from(data: dict) -> dict:
    inv = data.get("invoice") or data
    return {
        "id": str(inv.get("id") or ""),
        "number": inv.get("number") or "",
        "iic": inv.get("iic") or "",
        "fic": inv.get("fic") or "",
        "eic": inv.get("eic") or "",
        "tcr": inv.get("tcrCode") or "",
        "business_unit": inv.get("businessCode") or "",
        "operator": inv.get("operatorCode") or "",
        "verify_url": inv.get("verifyURL") or "",
    }


def register(doc, hs) -> dict:
    path, body = build(doc, hs)
    return invoice_from(request(path, body, hs))


def cancel(original, hs) -> dict:
    """Reverse a whole invoice (a voided receipt, a refunded bill)."""
    data = request(f"/invoice/cancel-by-internal-id/{internal_id(original)}", {}, hs)
    corrections = (data.get("correction") or {}).get("corrections") or []
    return invoice_from(corrections[-1] if corrections else data)


def details(doc, hs) -> dict:
    return invoice_from(request(f"/invoice/details/{internal_id(doc)}", {}, hs))


def open_balance(amount: Decimal, hs) -> None:
    request("/cash-register/open-balance", {"balance": _money(amount)}, hs)


def correction_of(original, hs) -> dict:
    """The corrective document of an invoice that is already reversed."""
    data = request(f"/invoice/details/{internal_id(original)}", {}, hs)
    corrections = (data.get("correction") or {}).get("corrections") or []
    if not corrections:
        raise cis.CISError("fature.al: the invoice is reversed but no corrective document was returned")
    return invoice_from(corrections[-1])
