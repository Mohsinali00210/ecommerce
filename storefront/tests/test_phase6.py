"""Phase 6: server-side validation (Pakistani mobile, names, email, lengths, links), inline errors,
minimum fill time, rate limits."""
import json
import time
from unittest import mock

from django.core import signing
from django.core.exceptions import ValidationError
from django.test import Client
from django.urls import reverse

from accounts.models import User
from adminpanel import spam, validation
from Web.models import SupportTicket

from .test_storefront import ShopBase


class ValidatorTests(ShopBase):
    def test_pk_mobile(self):
        for raw in ("0300-1234567", "0300 1234567", "+92 300 1234567", "923001234567", "00923001234567",
                    "3001234567", "(0300) 1234567"):
            self.assertEqual(validation.pk_mobile(raw), "03001234567", raw)
        for bad in ("0300", "04231234567", "+1 202 555 0101", "0300-123456a", "030012345678"):
            with self.assertRaises(ValidationError, msg=bad):
                validation.pk_mobile(bad)
        self.assertEqual(validation.pk_mobile("", required=False), "")

    def test_names_text_postal(self):
        self.assertEqual(validation.person_name("  Ayesha   Khan "), "Ayesha Khan")
        self.assertEqual(validation.person_name("عائشہ خان"), "عائشہ خان")             # Urdu names are fine
        self.assertEqual(validation.person_name("M. O'Neil-Shah"), "M. O'Neil-Shah")
        for bad in ("A", "Buy cheap www.spam.com", "Ali123", "<b>x</b>"):
            with self.assertRaises(ValidationError, msg=bad):
                validation.person_name(bad)
        with self.assertRaises(ValidationError):
            validation.text("see http://a.com http://b.com http://c.com", "Message", max_links=2)
        self.assertEqual(validation.text("a\x00b  c", "Message"), "ab c")
        self.assertEqual(validation.postal_code(" 54000 "), "54000")
        with self.assertRaises(ValidationError):
            validation.postal_code("5400")


class ContactFormTests(ShopBase):
    def test_inline_errors_and_nothing_saved(self):
        r = Client().post(reverse("home:Contact"), {"name": "A", "email": "nope", "support_type": "other",
                                                    "subject": "Hi", "message": "short"})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(SupportTicket.objects.exists())
        html = r.content.decode()
        self.assertIn('id="errName"', html)
        self.assertIn('id="errEmail"', html)
        self.assertIn('id="errMessage"', html)
        self.assertIn('aria-invalid="true"', html)
        self.assertIn('value="nope"', html)                     # typed values are kept

    def test_valid_message_is_cleaned(self):
        Client().post(reverse("home:Contact"), {"name": "  Ali   Khan ", "email": "ALI@X.COM", "support_type": "other",
                                                "subject": "Order help", "message": "Where is my parcel, please?"})
        t = SupportTicket.objects.get()
        self.assertEqual((t.name, t.email), ("Ali Khan", "ali@x.com"))

    def test_form_has_time_and_trap_fields(self):
        html = Client().get(reverse("home:Contact")).content.decode()
        self.assertIn('name="sz_t"', html)
        self.assertIn('name="website"', html)


class FillTimeTests(ShopBase):
    def post(self, sz_t):
        return Client().post(reverse("home:Contact"), {
            "name": "Ali Khan", "email": "a@x.com", "support_type": "other", "subject": "Order help",
            "message": "Where is my parcel, please?", "sz_t": sz_t})

    def test_too_fast_or_forged_is_refused(self):
        self.post(spam.form_time_token())                                     # sent at once
        self.post("forged-value")
        self.assertFalse(SupportTicket.objects.exists())
        old = signing.dumps(int(time.time()) - 30, salt=spam.TIME_SALT, compress=False)
        self.post(old)
        self.assertEqual(SupportTicket.objects.count(), 1)


class AddressAndCheckoutTests(ShopBase):
    def guest(self):            # a signed-in customer on a phone
        c = Client(HTTP_USER_AGENT="Mozilla/5.0 (Linux; Android 14) Chrome/120.0 Mobile Safari/537.36")
        c.force_login(self.cust)
        return c

    def add(self, c, **over):
        data = {"address_type": "shipping", "full_name": "Ayesha Khan", "phone": "0300-1234567",
                "street_address": "House 1, Street 2", "city": "Lahore", "state": "Punjab",
                "postal_code": "54000", "country": "Pakistan"}
        data.update(over)
        return c.post(reverse("add_address"), json.dumps(data), content_type="application/json")

    def test_phone_normalised_and_errors_per_field(self):
        c = self.guest()
        r = self.add(c)
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.json()["address"]["phone"], "03001234567")
        r = self.add(c, phone="12345", full_name="X", postal_code="abc", city="")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(set(r.json()) >= {"phone", "full_name", "postal_code"}, True, r.json())
        self.assertIn("0300-1234567", r.json()["phone"][0])

    def test_place_order_rate_limited_with_friendly_message(self):
        c = self.guest()
        with mock.patch("django_ratelimit.core.is_ratelimited", return_value=True):
            r = c.post(reverse("place_order"), json.dumps({"address_id": 1}), content_type="application/json")
        self.assertEqual(r.status_code, 429)
        self.assertIn("Too many attempts", r.json()["message"])


class ReviewQuestionSignupTests(ShopBase):
    def test_review_and_question_limits(self):
        c = Client()
        c.force_login(self.cust)
        r = c.post(reverse("home:SubmitQuestion"), json.dumps({"product_id": self.product.pk, "question": "x" * 1001}),
                   content_type="application/json")
        self.assertEqual(r.json()["field"], "question")
        r = c.post(reverse("home:SubmitQuestion"), json.dumps({"product_id": "abc", "question": "Is it lined?"}),
                   content_type="application/json")
        self.assertEqual(r.status_code, 400)
        r = c.post(reverse("home:SubmitReview"), json.dumps({"product_id": self.product.pk, "rating": 5,
                                                             "comment": "Nice"}), content_type="application/json")
        self.assertEqual((r.status_code, r.json()["field"]), (400, "comment"))

    def test_signup_api_normalises_mobile_and_checks_password(self):
        url = reverse("register_api")
        base = {"full_name": "Sana Ali", "email": "sana@x.com", "password1": "password", "password2": "password"}
        r = Client().post(url, dict(base, mobile="0300-7654321"))
        self.assertEqual(r.json()["field"], "password1")                     # too common
        r = Client().post(url, dict(base, mobile="0300-7654321", password1="Lawn-Suit-2026!",
                                    password2="Lawn-Suit-2026!"))
        self.assertTrue(r.json()["success"], r.content)
        self.assertEqual(User.objects.get(email="sana@x.com").mobile, "03007654321")

    def test_two_signups_without_mobile(self):
        url = reverse("register_api")
        for e in ("a1@x.com", "a2@x.com"):
            r = Client().post(url, {"full_name": "Sana Ali", "email": e, "mobile": "",
                                    "password1": "Lawn-Suit-2026!", "password2": "Lawn-Suit-2026!"})
            self.assertTrue(r.json()["success"], r.content)
        self.assertEqual(User.objects.filter(email__in=["a1@x.com", "a2@x.com"], mobile__isnull=True).count(), 2)
