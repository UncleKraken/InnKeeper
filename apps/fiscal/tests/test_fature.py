"""Fiscalization through fature.al (a certified provider), against a fake that answers as its API docs say."""

import io
import json
import urllib.error
from decimal import Decimal
from unittest import mock

from django.urls import reverse

from apps.core.models import HotelSettings, clear_settings_cache
from apps.core.testing import PASSWORD, HotelTestCase
from apps.fiscal import cis, fature, services
from apps.fiscal.models import CashDeposit, FiscalDocument
from apps.outlets import services as pos


def configure_fature(**extra):
    hs = HotelSettings.load()
    hs.tax_id, hs.legal_name, hs.address, hs.currency = "L12345678A", "Hotel Test sh.p.k.", "Rruga e Kavajës 1", "ALL"
    hs.fiscal_enabled, hs.fiscal_provider = True, "fature"
    hs.fature_token, hs.fature_client_id, hs.fature_client_secret = "tok-123", "ft_id_abc", "ft_sk_xyz"
    for k, v in extra.items():
        setattr(hs, k, v)
    hs.save()
    clear_settings_cache()
    return hs


class FakeFature:
    """Records each call to fature.al and answers like its v1 API."""

    def __init__(self):
        self.calls, self.invoices, self.mode = [], {}, "ok"

    def __call__(self, path, body, hs, timeout=15):
        self.calls.append((path, body))
        if self.mode == "down":
            raise cis.CISUnavailable("fature.al HTTP 503")
        if self.mode == "reject":
            raise cis.CISError("fature.al: The client city is required", "400")
        if path.startswith("/invoice/cancel-by-internal-id/"):
            iid = path.rsplit("/", 1)[1]
            inv = self.invoices[iid]
            if inv.get("reversed"):
                raise cis.CISError("fature.al: already reversed", "422")
            inv["reversed"] = {"id": 999, "number": "9/2026/tcr1", "iic": "C" * 32, "fic": "corr-fic"}
            return {"invoice": inv["reversed"]}
        if path.startswith("/invoice/details/"):
            inv = self.invoices[path.rsplit("/", 1)[1]]
            out = {"invoice": {**inv["data"], "fic": inv["data"]["fic"] or ("late-fic" if self.mode == "ok" else None)}}
            if inv.get("reversed"):
                out["correction"] = {"isReversed": True, "corrections": [inv["reversed"]]}
            return out
        if path == "/cash-register/open-balance":
            return {}
        iid = body["internalId"]
        if iid not in self.invoices:
            n = len(self.invoices) + 1
            self.invoices[iid] = {"data": {
                "id": 1000 + n, "number": f"{n}/2026/tcr1", "iic": "A" * 32,
                "fic": None if self.mode == "saved" else f"fic-{n}",
                "eic": "eic-1" if path == "/invoice/e-invoice" else None,
                "tcrCode": "tcr1", "businessCode": "bu1", "operatorCode": "op1",
                "verifyURL": f"https://efiskalizimi-app.tatime.gov.al/invoice-check/#/verify?iic=AAA{n}",
            }}
        return {"invoice": self.invoices[iid]["data"]}


class FatureTestCase(HotelTestCase):
    def setUp(self):
        configure_fature()
        self.fake = FakeFature()
        p = mock.patch.object(fature, "request", self.fake)
        p.start()
        self.addCleanup(p.stop)

    def sale(self, method="cash", item=None):
        order = pos.open_order(self.restaurant, table=self.table, user=self.waiter)
        pos.add_item(order, item or self.dish, user=self.waiter)
        with self.captureOnCommitCallbacks(execute=True):
            pos.pay_order(order, method=method, user=self.waiter)
        return order, order.fiscal_documents.get()


class FatureSalesTests(FatureTestCase):
    def test_cash_sale_is_registered_without_a_local_certificate(self):
        order, doc = self.sale()
        self.assertEqual(doc.status, FiscalDocument.Status.REGISTERED)
        path, body = self.fake.calls[0]
        self.assertEqual(path, "/invoice/cash")
        self.assertEqual(body["internalId"], f"innkeeper-{doc.pk}")
        self.assertEqual(body["payment_method"], "BANKNOTE")
        line = body["lines"][0]
        self.assertEqual((line["product_name"], line["quantity"], line["price"], line["total"]), ("Tavë kosi", 1, 11.0, 11.0))
        self.assertEqual(line["vat"], 20)
        self.assertNotIn("client", body)
        # What fature.al answered is what goes on the receipt.
        self.assertEqual((doc.fic, doc.iic, doc.inv_num, doc.tcr_code), ("fic-1", "A" * 32, "1/2026/tcr1", "tcr1"))
        self.assertEqual(doc.provider_ref, "1001")
        self.assertTrue(doc.verify_url.endswith("iic=AAA1"))

    def test_card_payment(self):
        _, doc = self.sale(method="card")
        self.assertEqual(self.fake.calls[0][1]["payment_method"], "CARD")
        self.assertEqual(doc.status, FiscalDocument.Status.REGISTERED)

    def test_offline_then_sent_again_with_the_same_id(self):
        self.fake.mode = "down"
        _, doc = self.sale()
        self.assertEqual(doc.status, FiscalDocument.Status.PENDING)
        self.assertTrue(doc.was_offline)
        self.assertIn("fature.al", doc.last_error)
        self.fake.mode = "ok"
        self.assertEqual(services.resend_pending(), 1)
        doc.refresh_from_db()
        self.assertEqual(doc.status, FiscalDocument.Status.REGISTERED)
        ids = [b["internalId"] for p, b in self.fake.calls if p == "/invoice/cash"]
        self.assertEqual(ids, [f"innkeeper-{doc.pk}"] * 2)  # same id: never a second invoice
        self.assertEqual(len(self.fake.invoices), 1)

    def test_saved_by_fature_but_tax_office_late(self):
        self.fake.mode = "saved"
        _, doc = self.sale()
        self.assertEqual(doc.status, FiscalDocument.Status.PENDING)
        self.assertEqual(doc.iic, "A" * 32)  # the NSLF is already known and printed
        self.assertTrue(doc.was_offline)
        self.assertIn("fature.al", doc.last_error)
        self.fake.mode = "ok"
        self.fake.invoices[f"innkeeper-{doc.pk}"]["data"]["fic"] = "fic-later"
        services.resend_pending()
        doc.refresh_from_db()
        self.assertEqual((doc.status, doc.fic), (FiscalDocument.Status.REGISTERED, "fic-later"))

    def test_rejected_shows_the_reason(self):
        self.fake.mode = "reject"
        _, doc = self.sale()
        self.assertEqual(doc.status, FiscalDocument.Status.FAILED)
        self.assertIn("client city", doc.last_error)

    def test_voided_receipt_is_reversed_by_internal_id(self):
        order, doc = self.sale()
        corr = services.correct_order(order, self.manager)
        self.assertEqual(self.fake.calls[-1][0], f"/invoice/cancel-by-internal-id/innkeeper-{doc.pk}")
        self.assertEqual((corr.status, corr.fic, corr.total), (FiscalDocument.Status.REGISTERED, "corr-fic", -doc.total))

    def test_reversal_that_already_went_through_is_picked_up(self):
        order, doc = self.sale()
        self.fake.invoices[f"innkeeper-{doc.pk}"]["reversed"] = {"id": 5, "number": "5/2026/tcr1", "iic": "D" * 32, "fic": "old-corr"}
        corr = services.correct_order(order, self.manager)
        self.assertEqual((corr.status, corr.fic), (FiscalDocument.Status.REGISTERED, "old-corr"))


class FatureCompanyTests(FatureTestCase):
    def test_company_paying_by_transfer_gets_an_einvoice(self):
        res = self.make_reservation(status="checked_in")
        folio = res.folio
        folio.buyer_name, folio.buyer_nuis, folio.buyer_address, folio.buyer_town = "Beta sh.p.k.", "M01234567C", "Rr. 1", "Durrës"
        folio.save()
        HotelSettings.objects.filter(pk=1).update(bank_iban="AL47212110090000000235698741")
        clear_settings_cache()
        from apps.finance.models import Charge, Payment

        Charge.objects.create(folio=folio, kind=Charge.Kind.ACCOMMODATION, description="Room", quantity=1, unit_price=Decimal("50.00"))
        Payment.objects.create(folio=folio, amount=Decimal("50.00"), method="bank_transfer")
        with self.captureOnCommitCallbacks(execute=True):
            doc = services.fiscalize_folio(folio, self.manager)
        path, body = self.fake.calls[-1]
        self.assertEqual(path, "/invoice/e-invoice")
        self.assertEqual((body["doc_type"], body["process"]), ("380", "P1"))
        self.assertEqual(body["client"]["id"], {"type": "NUIS", "id": "M01234567C"})
        self.assertEqual(body["client"]["city"], "Durrës")
        self.assertEqual(body["lines"][0]["unit_code"], "DAY")
        self.assertEqual(body["bank_account_iban"], "AL47212110090000000235698741")
        doc.refresh_from_db()
        self.assertEqual((doc.eic, doc.einvoice_status), ("eic-1", services.EINVOICE_REGISTERED))

    def test_prices_in_euros_carry_the_exchange_rate(self):
        configure_fature(currency="EUR", fiscal_exchange_rate=Decimal("97.50"))
        self.sale()
        body = self.fake.calls[-1][1]
        self.assertEqual((body["currency"], body["exchange_rate"]), ("EUR", 97.5))


class FatureCashTests(FatureTestCase):
    def test_opening_cash_is_reported_other_moves_are_explained(self):
        dep = services.register_cash("tcr1", CashDeposit.Operation.INITIAL, Decimal("50"), self.manager)
        self.assertEqual(dep.status, "registered")
        self.assertEqual(self.fake.calls[-1], ("/cash-register/open-balance", {"balance": 50.0}))
        dep = services.register_cash("tcr1", CashDeposit.Operation.WITHDRAW, Decimal("10"), self.manager)
        self.assertEqual(dep.status, "failed")
        self.assertIn("fature.al", dep.last_error)

    def test_no_opening_cash_call_before_each_sale(self):
        self.sale()
        self.assertEqual([p for p, _ in self.fake.calls], ["/invoice/cash"])


class FatureHttpTests(HotelTestCase):
    """The real request(): headers, and how fature.al's answers map to retry / fix."""

    def setUp(self):
        self.hs = configure_fature()

    def answer(self, status, body):
        if status == 200:
            resp = mock.MagicMock(status=200)
            resp.read.return_value = json.dumps(body).encode()
            resp.__enter__.return_value = resp
            return mock.patch("urllib.request.urlopen", return_value=resp)
        err = urllib.error.HTTPError("u", status, "x", {}, io.BytesIO(json.dumps(body).encode()))
        return mock.patch("urllib.request.urlopen", side_effect=err)

    def test_headers_and_test_system(self):
        with self.answer(200, {"status": True, "data": {"invoice": {"id": 1}}}) as m:
            fature.request("/invoice/cash", {"internalId": "x"}, self.hs)
        req = m.call_args[0][0]
        self.assertEqual(req.full_url, "https://demo.fature.al/api/v1/invoice/cash")
        self.assertEqual(req.get_header("Authorization"), "Bearer tok-123")
        self.assertEqual(req.get_header("X-client-id"), "ft_id_abc")
        self.assertEqual(req.get_header("X-client-secret"), "ft_sk_xyz")
        self.assertTrue(req.get_header("User-agent").startswith("InnKeeper/"))
        self.hs.fiscal_test = False
        with self.answer(200, {"status": True, "data": {}}) as m:
            fature.request("/invoice/cash", {}, self.hs)
        self.assertTrue(m.call_args[0][0].full_url.startswith("https://fature.al/api/v1/"))

    def test_answers_that_mean_try_again_later(self):
        for status in (409, 429, 500, 503):
            with self.answer(status, {"status": False, "message": "busy"}), self.assertRaises(cis.CISUnavailable):
                fature.request("/invoice/cash", {}, self.hs)
        with mock.patch("urllib.request.urlopen", side_effect=urllib.error.URLError("no route")), self.assertRaises(cis.CISUnavailable):
            fature.request("/invoice/cash", {}, self.hs)

    def test_answers_that_need_a_fix(self):
        with self.answer(200, {"status": False, "message": "No TCR for this user"}), self.assertRaises(cis.CISError) as e:
            fature.request("/invoice/cash", {}, self.hs)
        self.assertIn("No TCR", str(e.exception))
        with self.answer(422, {"success": False, "errors": {"lines.0.vat": ["invalid"]}}), self.assertRaises(cis.CISError) as e:
            fature.request("/invoice/cash", {}, self.hs)
        self.assertIn("lines.0.vat: invalid", str(e.exception))
        self.assertEqual(e.exception.code, "422")


class FatureSettingsTests(HotelTestCase):
    def test_settings_need_the_three_keys_not_the_certificate(self):
        hs = HotelSettings.load()
        hs.tax_id, hs.demo_data, hs.currency = "L12345678A", False, "ALL"
        hs.save()
        clear_settings_cache()
        self.client.login(username="boss", password=PASSWORD)
        url = reverse("core:settings") + "?tab=fiscal"
        data = {"fiscal_enabled": "on", "fiscal_test": "on", "fiscal_provider": "fature", "fiscal_town": "Tiranë",
                "vat_rate_accommodation": "6", "einvoice_due_days": "15"}
        r = self.client.post(url, data)
        self.assertEqual(r.status_code, 200)
        self.assertIn("fature_token", r.context["form"].errors)
        self.assertNotIn("certificate_file", r.context["form"].errors)
        data.update(fature_token="tok", fature_client_id="ft_id_1", fature_client_secret="ft_sk_1")
        r = self.client.post(url, data)
        self.assertEqual(r.status_code, 302, getattr(r, "context", None) and r.context["form"].errors)
        clear_settings_cache()
        self.assertTrue(HotelSettings.load().fiscal_configured)

    def test_secrets_are_not_in_backups(self):
        from apps.core.backup import SETTINGS_FIELDS_SKIP

        self.assertTrue({"fature_token", "fature_client_secret"} <= SETTINGS_FIELDS_SKIP)


class FatureReceiptTests(FatureTestCase):
    def test_receipt_before_fature_answers_shows_no_empty_codes(self):
        from apps.fiscal.views import fiscal_block

        self.fake.mode = "down"
        _, doc = self.sale()
        self.assertEqual(fiscal_block(doc), {"fdoc": None, "qr": ""})
        self.fake.mode = "ok"
        services.resend_pending()
        doc.refresh_from_db()
        block = fiscal_block(doc)
        self.assertEqual(block["fdoc"], doc)
        self.assertIn("<svg", block["qr"])
