# -*- coding: utf-8 -*-
import base64
import re

from odoo.tests import HttpCase, tagged

from .common import CafmMixin, picture


class PageCase(CafmMixin, HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._set_up_site()

    def _token(self, text):
        return re.search(r'name="csrf_token" value="([^"]+)"', text).group(1)

    def _login(self, user):
        self.authenticate(user.login, user.login + "_long")

    def _post(self, url, page, files=None, **data):
        token = self._token(self.url_open(page).text)
        response = self.url_open(url, data=dict(data, csrf_token=token), files=files)
        self.env.invalidate_all()
        return response


@tagged("post_install", "-at_install")
class TestRequestPage(PageCase):

    def _report(self, place=None, files=None, **data):
        url = "/cafm/at/" + (place or self.unit).qr_token
        return self._post(url, url, files, **{"subject": "Drips", "requester": "Omar", **data})

    def _made(self):
        return self.env["cafm.order"].search([("source", "=", "qr")], order="id desc", limit=1)

    def test_report_with_photo(self):
        response = self._report(files={"photo": ("p.png", picture(), "image/png")}, phone="555", email="omar@example.com", description="Since today", service_id=str(self.air.id))
        order = self._made()
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.url.endswith("/cafm/request/" + order.access_token))
        self.assertEqual((order.equipment_id, order.requester, order.requested_by_id.id, order.service_id, order.kind, len(order.photo_ids)), (self.unit, "Omar", False, self.air, "breakdown", 1))
        self.assertIn(order.name, response.text)
        self.assertEqual(self.env["mail.mail"].search_count([("email_to", "=", "omar@example.com")]), 1)
        self.assertIn("no-store", response.headers["Cache-Control"])

    def test_every_kind_of_place(self):
        for place, name in ((self.room, "space_id"), (self.building, "building_id")):
            self._report(place)
            self.assertEqual(self._made()[name], place)

    def test_nothing_private_on_the_page(self):
        self._order(subject="Secret of Nadia", requester="Nadia", phone="0000", technician_id=self.tech.id)
        page = self.url_open("/cafm/at/" + self.unit.qr_token).text
        self.assertIn("Already reported here", page)
        for text in ("Secret of Nadia", "Nadia", "Tech", "For staff"):
            self.assertNotIn(text, page)

    def test_refused(self):
        for data in ({"subject": " "}, {"requester": ""}, {"email": "no address"}, {"website": "spam"}):
            self._report(**data)
            self.assertFalse(self._made())
        self._report(files={"photo": ("p.png", b"<svg onload=alert(1)>", "image/png")})
        self.assertFalse(self._made())
        self.assertEqual(self.url_open("/cafm/at/" + "a" * 32).status_code, 404)
        self.assertEqual(self.url_open("/cafm/request/" + "a" * 32).status_code, 404)

    def test_typed_text_stays_text(self):
        response = self._report(subject="<script>alert(1)</script>", requester="<b>x</b>")
        self.assertNotIn("<script>alert(1)</script>", response.text)
        self.assertIn("&lt;script&gt;", response.text)

    def test_limit(self):
        self.env["cafm.order"].create([{"subject": "x", "equipment_id": self.unit.id, "source": "qr"}] * 10)
        self.assertIn("last hour", self._report().text)
        self.assertEqual(self.env["cafm.order"].search_count([("equipment_id", "=", self.unit.id)]), 10)

    def test_old_label_and_retired(self):
        old = self.unit.qr_token
        self.unit.action_new_qr()
        self.assertEqual(self.url_open("/cafm/at/" + old).status_code, 404)
        self.unit.state = "retired"
        self.assertEqual(self.url_open("/cafm/at/" + self.unit.qr_token).status_code, 404)

    def test_staff_only_site(self):
        self.site.public_requests = False
        self.assertIn("/web/login", self.url_open("/cafm/at/" + self.unit.qr_token).url)
        self._login(self.requester)
        self._report()
        self.assertEqual(self._made().requested_by_id, self.requester)

    def test_technician_sees_more(self):
        order = self._order(subject="Known fault", technician_id=self.tech.id)
        hidden = self._order(subject="Not for this one")
        self._login(self.tech)
        page = self.url_open("/cafm/at/" + self.unit.qr_token).text
        self.assertIn("For staff", page)
        self.assertIn(order.subject, page)
        self.assertNotIn(hidden.subject, page)

    def test_answer(self):
        self._report()
        order = self._made()
        order.technician_id = self.tech
        page = "/cafm/request/" + order.access_token
        self.assertNotIn("Is it fixed?", self.url_open(page).text)
        order.action_done()
        self._post(page + "/answer", page, fixed="no")
        self.assertEqual((order.state, order.answer), ("assigned", "not"))
        order.action_done()
        self._post(page + "/answer", page, fixed="yes")
        self.assertEqual((order.state, order.answer), ("done", "fixed"))

    def test_joined_request_shows_the_other_one(self):
        self._report()
        order, other = self._made(), self._order(subject="Inner words", technician_id=self.tech.id)
        order._join(other)
        other.action_done()
        page = self.url_open("/cafm/request/" + order.access_token).text
        self.assertIn("same problem", page)
        self.assertNotIn("Inner words", page)
        self.assertNotIn("Is it fixed?", page)


@tagged("post_install", "-at_install")
class TestTechnicianPage(PageCase):

    def setUp(self):
        super().setUp()
        self.order = self._order(equipment_id=self.generator.id, technician_id=self.tech.id, team_id=self.team.id,
                                 check_ids=[(0, 0, {"name": "Oil"}), (0, 0, {"name": "Volts", "kind": "number", "limited": True, "low": 12, "high": 14})])
        self.page = "/cafm/my/%s" % self.order.id
        self._login(self.tech)

    def _do(self, step, files=None, **data):
        return self._post("%s/%s" % (self.page, step), self.page, files, **data)

    def test_frame(self):
        """Title, styles and script reach the frame on every version."""
        shared = "/cafm/request/%s" % self.order.access_token
        for url, title in (("/cafm/my", "My jobs"), (self.page, self.order.name), ("/cafm/at/" + self.unit.qr_token, "Report a problem"), (shared, self.order.name)):
            with self.subTest(url=url):
                page = self.url_open(url).text
                self.assertIn("<title>%s</title>" % title, page)
                self.assertIn("phone.js", page)
                self.assertIn('name="viewport"', page)
                self.assertRegex(page, r'<link[^>]+href="[^"]*assets_frontend[^"]*css"')

    def test_the_day(self):
        free, foreign = self._order(subject="Free one", team_id=self.team.id), self._order(subject="Foreign one")
        page = self.url_open("/cafm/my").text
        self.assertIn(self.order.subject, page)
        self.assertIn(free.subject, page)
        self.assertNotIn(foreign.subject, page)
        self.assertEqual(self.url_open("/cafm/my/%s" % foreign.id).status_code, 404)

    def test_a_job_from_start_to_end(self):
        self._do("start")
        self.assertEqual(self.order.state, "progress")
        self._do("photo", files={"photo": ("p.png", picture(), "image/png")})
        self.assertEqual(self.order.photo_ids.moment, "after")
        oil, volts = self.order.check_ids
        self.assertIn("still open", self._do("done", work_done="x").text)
        self._do("checks", **{"result_%s" % oil.id: "good", "value_%s" % volts.id: "12,5"})
        self.assertEqual((oil.state, volts.value, volts.state), ("good", 12.5, "good"))
        self.assertIn("type a number", self._do("checks", **{"value_%s" % volts.id: "abc"}).text)
        self.assertEqual(volts.value, 12.5)
        self.assertRegex(self.url_open(self.page).text, r'<option value="%s"' % self.filter.id)  # offered from the stock
        self._do("part", product_id=str(self.filter.id), quantity="2")
        self.assertEqual((self.order.part_ids.used, self._stock(self.filter)), (True, 3))
        self._do("back", part_id=str(self.order.part_ids.id))
        self.assertEqual(self._stock(self.filter), 5)
        self._do("meter", value="1200")
        self.assertEqual((self.generator.meter_value, self.generator.meter_ids.order_id), (1200, self.order))
        self._do("hold", reason_id=str(self.env.ref("scidecs_cafm.hold_part").id), note="Oil ordered")
        self.assertEqual(self.order.state, "hold")
        self._do("start")
        sign = "data:image/png;base64," + base64.b64encode(picture()).decode()
        self.assertIn("name of the person", self._do("done", work_done="Oil changed", signature=sign).text)
        self.assertEqual(self.order.state, "progress")
        self._do("done", work_done="Oil changed", signature=sign, signed_by="Nadia")
        self.assertEqual((self.order.state, self.order.work_done, self.order.signed_by, bool(self.order.signature)), ("done", "Oil changed", "Nadia", True))
        self.assertIn("Oil changed", self.url_open(self.page).text)

    def test_take_a_free_job(self):
        free = self._order(team_id=self.team.id)
        self._post("/cafm/my/%s/take" % free.id, "/cafm/my/%s" % free.id)
        self.assertEqual(free.technician_id, self.tech)

    def test_who_may_come_in(self):
        foreign = self._order()
        token = self._token(self.url_open(self.page).text)
        self.assertEqual(self.url_open("/cafm/my/%s/start" % foreign.id, data={"csrf_token": token}).status_code, 404)
        self.assertEqual(self.url_open(self.page + "/unlink", data={"csrf_token": token}).status_code, 404)
        self.assertGreaterEqual(self.url_open(self.page + "/start", data={"x": "1"}).status_code, 400)  # no token of the form
        self._login(self.requester)
        self.assertEqual(self.url_open("/cafm/my").status_code, 404)
        self.assertEqual(self.url_open(self.page).status_code, 404)
