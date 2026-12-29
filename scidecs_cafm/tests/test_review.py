# -*- coding: utf-8 -*-
"""Cases a second reader of the code asked for."""
import io
from datetime import datetime, timedelta
from unittest.mock import patch

from PIL import Image, MpoImagePlugin  # noqa: F401 - so that the test can write one

from odoo import fields
from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged

from ..models import cafm_target, compat
from .common import PHOTO, CafmCase
from .test_pages import PageCase


@tagged("post_install", "-at_install")
class TestReview(CafmCase):

    def _now(self, moment):
        return patch.object(fields.Datetime, "now", staticmethod(lambda *args: moment))

    def _today(self, days=0):
        return fields.Date.add(self.env["cafm.order"]._today(self.site), days=days)

    def _plan(self, item=None, **vals):
        return self.env["cafm.plan"].create({"name": "Service", "every": 6, "lead_days": 0, "line_ids": [(0, 0, {"equipment_id": (item or self.unit).id, "next_date": self._today()})], **vals})

    def test_old_time_zone_names(self):
        """With and without the old names in the list of the server. The user got the name on another server or version."""
        self.env.flush_all()
        self.env.cr.execute("UPDATE res_partner SET tz = 'Asia/Calcutta' WHERE id = %s", [self.desk.partner_id.id])
        self.env.invalidate_all()
        self.assertEqual(self.desk.tz, "Asia/Calcutta")
        new = [(name, name) for name in ("UTC", "Asia/Kolkata", "Europe/Paris")]
        reported = self._at(0, 8)
        for names, expected in ((new, "Asia/Kolkata"), (new + [("Asia/Calcutta", "Asia/Calcutta")], "Asia/Calcutta")):
            with self.subTest(expected=expected), patch.object(cafm_target, "_tz_get", lambda records, names=names: names):
                site = self.env["cafm.site"].with_user(self.desk).create({"name": "Old Name", "code": "ON%s" % len(names)})
                self.assertEqual(site.tz, expected)
                same = self.env["cafm.site"].create({"name": "New Name", "code": "NN%s" % len(names), "tz": "Asia/Kolkata"})
                orders = [self.env["cafm.order"].create({"subject": "x", "site_id": place.id, "reported_on": reported}) for place in (site, same)]
                self.assertTrue(orders[0].complete_by)
                self.assertEqual(orders[0].complete_by, orders[1].complete_by)
                self.assertEqual(self.env["cafm.order"]._today(site), self.env["cafm.order"]._today(same))
        # A site that was stored under an old name keeps its clock where only the new one is known
        moment, real = datetime(2026, 6, 1, 0, 0), compat._load_zone

        def modern(name):
            if name == "Asia/Calcutta" or name == "Mars/Base":
                raise KeyError(name)
            return real(name)
        for loader in (real, modern):
            with patch.object(compat, "_load_zone", loader):
                self.assertEqual(compat.to_local(moment, "Asia/Calcutta").strftime("%H:%M"), "05:30")
                self.assertEqual(compat.to_local(moment, "Mars/Base").strftime("%H:%M"), "00:00")

    def test_moved_machine_keeps_its_plan(self):
        plan = self._plan()
        other = self.env["cafm.building"].create({"name": "Block B", "code": "B", "site_id": self.site.id})
        self.room.write({"floor_id": False, "building_id": other.id})  # its machines move with it
        self.assertEqual((self.unit.building_id, plan.line_ids.building_id), (other, other))
        self.env["cafm.plan"]._cron_make_orders()
        self.assertEqual(plan.line_ids.order_id.building_id, other)

    def test_one_bad_line_does_not_stop_the_others(self):
        bad, good = self._plan(name="Bad"), self._plan(self.generator, name="Good")
        Line = type(bad.line_ids)
        make = Line._make_order

        def fail(line, *args):
            if line.plan_id == bad:
                raise UserError("No")
            return make(line, *args)
        with patch.object(Line, "_make_order", fail), self.assertLogs("odoo.addons.scidecs_cafm.models.cafm_plan", "WARNING"):
            self.env["cafm.plan"]._cron_make_orders()
            self.env["cafm.plan"]._cron_make_orders()
        self.assertFalse(bad.line_ids.order_id)
        self.assertTrue(good.line_ids.order_id)
        self.assertEqual(len(self._todos(bad)), 1)

    def test_bought_part_costs_once(self):
        buyer = self._user("buyer", "coordinator", extra=("purchase.group_purchase_user",))
        order = self._order(technician_id=self.tech.id, part_ids=[(0, 0, {"product_id": self.rag.id, "quantity": 3})])
        self.env["cafm.buy"].with_user(buyer).create({"order_id": order.id, "partner_id": self.partner.id, "part_ids": [(6, 0, order.part_ids.ids)]}).action_buy()
        buy = order.sudo().purchase_ids
        buy.order_line.write({"price_unit": 5, "tax_ids" if "tax_ids" in buy.order_line._fields else "taxes_id": False})
        order.part_ids.with_user(self.tech).action_use()
        self.assertEqual(order.sudo().cost_total, 6, "Its own cost as long as nothing is bought")
        buy.button_confirm()
        self.assertEqual((order.sudo().cost_parts, order.sudo().cost_total), (0, 15))
        buy.button_cancel()
        self.assertEqual(order.sudo().cost_total, 6)

    def test_reporting_is_not_working(self):
        """A technician who only reported something for another team can follow it, not finish it."""
        team = self.env["cafm.team"].create({"name": "Others", "member_ids": [(6, 0, self.other_tech.ids)]})
        order = self._order(user=self.tech)
        order.with_user(self.desk).write({"team_id": team.id, "technician_id": self.other_tech.id, "check_ids": [(0, 0, {"name": "Tight"})]})
        mine = order.with_user(self.tech)
        self.assertEqual(mine.state, "assigned")
        for step in (mine.action_done, mine.action_start, lambda: mine.write({"work_done": "x"}), lambda: mine._hold(self.env.ref("scidecs_cafm.hold_part"))):
            with self.assertRaises(AccessError), self.env.cr.savepoint():
                step()
        with self.assertRaises(UserError):
            order.with_user(self.other_tech).action_done()  # the checklist is open

    def test_holiday_of_another_company(self):
        second = self.env["res.company"].create({"name": "Second"})
        values = {"name": "Holiday", "date_from": self._at(1, 0), "date_to": self._at(1, 23, 59), "calendar_id": False}
        leave = self.env["resource.calendar.leaves"].with_company(second).create({**values, "company_id": second.id})
        leave.write({"company_id": second.id})  # Odoo works the company out again from the current one
        self.env.flush_all()
        self.assertEqual(leave.company_id, second)
        self.assertEqual(self._order(reported_on=self._at(0, 16), priority="2").respond_by, self._at(1, 9))
        self.env["resource.calendar.leaves"].create({**values, "company_id": self.company.id})
        self.assertEqual(self._order(reported_on=self._at(0, 16), priority="2").respond_by, self._at(2, 9))

    def test_planned_visit_waits(self):
        plan = self._plan(technician_id=self.tech.id)
        plan.action_make_orders()
        order, now = plan.line_ids.order_id, fields.Datetime.now()
        before = order.complete_by
        order._hold(self.env.ref("scidecs_cafm.hold_access"))
        with self._now(now + timedelta(days=5)):
            order.action_resume()
            self.assertFalse(order.late)
        self.assertGreaterEqual(order.complete_by, before + timedelta(days=5))
        self.assertEqual(order._local(order.complete_by)[-5:], "23:59")

    def test_meter_visit_moves_the_date(self):
        self.env["cafm.meter"].create({"equipment_id": self.generator.id, "value": 0})
        plan = self._plan(self.generator, by_meter=True, every_meter=100)
        plan.line_ids.next_date = self._today(21)
        self.env["cafm.meter"].create({"equipment_id": self.generator.id, "value": 100})
        plan.action_make_orders()
        self.assertEqual(plan.line_ids.next_date, fields.Date.add(self._today(), months=6))

    def test_meter_switched_on_later(self):
        plan = self._plan(by_meter=True, every_meter=50)
        self.assertFalse(plan.line_ids.next_meter)
        self.unit.has_meter = True
        self.assertEqual(plan.line_ids.next_meter, 50)

    def test_joined_requester_hears_that_it_is_done(self):
        main, same = self._order(technician_id=self.tech.id, email="a@example.com"), self._order(email="b@example.com")
        same._join(main)
        main.action_done()
        self.assertEqual(self.env["mail.mail"].search_count([("email_to", "in", ("a@example.com", "b@example.com")), ("subject", "like", "is done")]), 2)

    def test_hour_without_team(self):
        order = self._order(team_id=False, technician_id=self.tech.id)
        line = self.env["cafm.order.time"].create({"order_id": order.id, "user_id": self.tech.id, "start": self._at(0, 8), "end": self._at(0, 10)})
        self.assertEqual((line.rate, order.sudo().cost_labour), (20, 40), "The team of the person")
        alone = self._order(team_id=False, technician_id=self.other_tech.id)
        line = self.env["cafm.order.time"].create({"order_id": alone.id, "user_id": self.other_tech.id, "start": self._at(0, 8), "end": self._at(0, 9)})
        self.assertEqual(line.rate, 0)
        alone.team_id = self.team
        self.assertEqual((line.rate, alone.sudo().cost_labour), (20, 20))

    def test_second_person_is_a_helper(self):
        self.team.member_ids = self.tech | self.other_tech
        order = self._order(team_id=self.team.id, technician_id=self.tech.id)
        order.with_user(self.other_tech).action_start()
        self.assertEqual((order.technician_id, order.helper_ids), (self.tech, self.other_tech))

    def test_papers_on_the_day_of_the_visit(self):
        self.env["cafm.document"].create({"name": "Card", "contractor_id": self.contractor.id, "expires_on": self._today(2)})
        order = self._order(contractor_id=self.contractor.id)
        with self.assertRaises(UserError):
            order.visit_on = fields.Datetime.now() + timedelta(days=4)

    def test_each_missed_target_is_told(self):
        order = self._order(reported_on=self._at(0, 8), priority="2")  # respond by 10:00, complete by 17:00
        for hour, todos in ((9, 0), (11, 1), (12, 1), (18, 2), (19, 2)):
            with self._now(self._at(0, hour)):
                self.env["cafm.order"]._cron_late()
            self.assertEqual(len(self._todos(order)), todos, hour)

    def test_photos_of_finished_work(self):
        order, other = self._order(technician_id=self.tech.id), self._order(technician_id=self.tech.id)
        photo = self.env["cafm.photo"].with_user(self.tech).create({"order_id": order.id, "image": PHOTO})
        with self.assertRaises(AccessError):
            photo.order_id = other
        order.action_done()
        with self.assertRaises(UserError):
            photo.unlink()
        with self.assertRaises(UserError):
            order.with_user(self.tech).signed_by = "Somebody else"

    def test_reopened_after_cancelling(self):
        order = self._order(reported_on=self._at(0, 8), priority="2")
        with self._now(self._at(0, 9)):
            order.action_cancel()
        with self._now(self._at(3, 9)):
            order.action_reopen()
            self.assertFalse(order.late)
        self.assertEqual((order.complete_by, order.reopened), (self._at(3, 17), 0))

    def test_code_of_another_company(self):
        second = self.env["res.company"].create({"name": "Second"})
        site = self.env["cafm.site"].create({"name": "Far", "code": "F", "company_id": second.id, "calendar_id": self._calendar(second).id, "tz": "UTC"})
        far = self.env["cafm.building"].create({"name": "Far", "code": "F", "site_id": site.id})
        with self.assertRaises(AccessError):
            far.with_user(self.desk).action_new_qr()


@tagged("post_install", "-at_install")
class TestReviewPages(PageCase):

    def _send(self, place, **data):
        url = "/cafm/at/" + place.qr_token
        files = data.pop("files", None)
        return self._post(url, url, files, **{"subject": "Drips", "requester": "Omar", **data})

    def test_photos_of_phones(self):
        """WebP, and the JPEG with a second picture that many phones write."""
        for name, kind, extra in (("a.webp", "WEBP", {}), ("b.jpg", "MPO", {"save_all": True, "append_images": [Image.new("RGB", (30, 20))]})):
            out = io.BytesIO()
            Image.new("RGB", (60, 40), "blue").save(out, kind, **extra)
            self._send(self.unit, files={"photo": (name, out.getvalue(), "image/jpeg")})
            order = self.env["cafm.order"].search([], order="id desc", limit=1)
            self.assertEqual(len(order.photo_ids), 1, kind)

    def test_limit_of_the_entrance(self):
        for _turn in range(10):
            self._order(user=self.env.user, space_id=self.room.id).sudo().write({"source": "qr", "requested_by_id": False})
        self._send(self.building)
        self.assertEqual(self.env["cafm.order"].search_count([("building_id", "=", self.building.id), ("space_id", "=", False)]), 1)

    def test_phone_new_meter_and_follow_up(self):
        order = self._order(equipment_id=self.generator.id, technician_id=self.tech.id, check_ids=[(0, 0, {"name": "Oil", "result": "bad"})])
        self.env["cafm.meter"].create({"equipment_id": self.generator.id, "value": 500})
        self._login(self.tech)
        page = "/cafm/my/%s" % order.id
        self._post(page + "/meter", page, value="3")
        self.assertEqual(self.generator.meter_value, 500)
        self._post(page + "/meter", page, value="3", new_meter="1")
        self.assertEqual(self.generator.meter_value, 3)
        for _turn in range(2):
            text = self._post(page + "/follow", page).text
        self.assertEqual(len(order.follow_up_ids), 1)
        self.assertIn("Reported for later", text)
