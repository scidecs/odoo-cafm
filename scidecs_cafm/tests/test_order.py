# -*- coding: utf-8 -*-
from datetime import timedelta
from unittest.mock import patch

from odoo import fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import tagged

from .common import CafmCase


@tagged("post_install", "-at_install")
class TestTargets(CafmCase):

    def _late_by_clock(self, moment):
        return patch.object(fields.Datetime, "now", staticmethod(lambda *args: moment))

    def test_working_hours_of_the_site(self):
        """Friday 16:00, 8 and 24 working hours: Monday 16:00 and Wednesday 16:00, on the clock of the site."""
        order = self._order(reported_on=self._at(4, 16), priority="1")
        self.assertEqual(order.respond_by, self._at(7, 16))
        self.assertEqual(order.complete_by, self._at(9, 16))

    def test_lunch_and_night(self):
        order = self._order(reported_on=self._at(0, 11), priority="2")  # 2 h and 8 h
        self.assertEqual((order.respond_by, order.complete_by), (self._at(0, 14), self._at(1, 11)))
        night = self._order(reported_on=self._at(0, 22), priority="2")
        self.assertEqual(night.respond_by, self._at(1, 10))

    def test_public_holiday(self):
        self.env["resource.calendar.leaves"].create({"name": "Holiday", "calendar_id": self.calendar.id, "company_id": self.company.id, "date_from": self._at(1, 0), "date_to": self._at(1, 23, 59)})
        order = self._order(reported_on=self._at(0, 16), priority="2")
        self.assertEqual(order.respond_by, self._at(2, 9))

    def test_emergency_counts_day_and_night(self):
        order = self._order(reported_on=self._at(5, 23), priority="3")
        self.assertEqual((order.respond_by, order.complete_by), (self._at(6, 0), self._at(6, 3)))

    def test_closest_target_wins(self):
        Target = self.env["cafm.target"]
        both = Target.create({"priority": "1", "site_id": self.site.id, "service_id": self.air.id, "response_hours": 1, "completion_hours": 2})
        site = Target.create({"priority": "1", "site_id": self.site.id, "response_hours": 3, "completion_hours": 4})
        service = Target.create({"priority": "1", "service_id": self.water.id, "response_hours": 5, "completion_hours": 6})
        self.assertEqual(self._order(service_id=self.air.id).target_id, both)
        self.assertEqual(self._order(service_id=self.water.id).target_id, site)
        site.active = False
        self.assertEqual(self._order(service_id=self.water.id).target_id, service)

    def test_no_target(self):
        self.env["cafm.target"].search([]).active = False
        order = self._order()
        self.assertFalse(order.respond_by or order.complete_by or order.late)
        order.write({"technician_id": self.tech.id})
        order.action_done()
        self.assertFalse(order.completion_result)

    def test_new_priority_new_target(self):
        order = self._order(reported_on=self._at(0, 8), priority="1")
        order.priority = "2"
        self.assertEqual(order.complete_by, self._at(0, 17))

    def test_response_when_assigned(self):
        self.env.ref("scidecs_cafm.target_normal").response_by = "assigned"
        order = self._order()
        self.assertFalse(order.responded_on)
        order.technician_id = self.tech
        self.assertTrue(order.responded_on)
        self.assertEqual((order.state, order.response_result), ("assigned", "met"))

    def test_waiting_stops_the_clock(self):
        order = self._order(reported_on=self._at(0, 8), priority="2", technician_id=self.tech.id)
        with self._late_by_clock(self._at(0, 10)):
            order._hold(self.env.ref("scidecs_cafm.hold_access"))
        self.assertTrue(order.on_pause)
        with self._late_by_clock(self._at(2, 10)):  # two working days later
            order.invalidate_recordset(["late"])
            self.assertFalse(order.late)
            self.assertNotIn(order, self.env["cafm.order"].search([("late", "=", True)]))
            order.action_resume()
        self.assertEqual(order.respond_by, self._at(2, 10))  # nobody had come yet, so this time is added too
        self.assertEqual(order.complete_by, self._at(2, 17))
        self.assertEqual((order.state, order.on_pause), ("assigned", False))

    def test_waiting_with_running_clock(self):
        order = self._order(reported_on=self._at(0, 8), priority="2", technician_id=self.tech.id)
        before = order.complete_by
        with self._late_by_clock(self._at(0, 10)):
            order._hold(self.env.ref("scidecs_cafm.hold_part"))
        with self._late_by_clock(self._at(1, 10)):
            order.action_resume()
        self.assertEqual(order.complete_by, before)

    def test_late_and_told_once(self):
        order = self._order(reported_on=fields.Datetime.now() - timedelta(days=30))
        fine = self._order()
        self.assertTrue(order.late)
        Order = self.env["cafm.order"]
        self.assertIn(order, Order.search([("late", "=", True)]))
        self.assertNotIn(fine, Order.search([("late", "=", True)]))
        self.assertIn(fine, Order.search([("late", "=", False)]))
        self.assertNotIn(order, Order.search([("late", "!=", True)]))
        Order._cron_late()
        Order._cron_late()
        self.assertEqual(self._todos(order).user_id, self.boss)
        self.assertEqual(len(self._todos(order)), 1)

    def test_calendar_without_hours(self):
        """No working hours at all: the target is counted day and night instead of never."""
        self.calendar.attendance_ids.unlink()
        order = self._order(reported_on=self._at(0, 8), priority="2")
        self.assertEqual(order.complete_by, self._at(0, 16))

    def test_impossible_targets(self):
        for vals in ({"response_hours": 5, "completion_hours": 2}, {"response_hours": -1, "completion_hours": 2}, {"response_hours": 1, "completion_hours": 5000}):
            with self.assertRaises(ValidationError):
                self.env["cafm.target"].create(vals)


@tagged("post_install", "-at_install")
class TestSteps(CafmCase):

    def test_place_and_team_are_filled_in(self):
        self.air.team_id = self.team
        order = self._order()
        self.assertEqual((order.site_id, order.building_id, order.floor_id, order.space_id), (self.site, self.building, self.floor, self.room))
        self.assertEqual((order.service_id, order.team_id, order.requester, order.source), (self.air, self.team, "Desk", "desk"))
        self.assertTrue(order.name.startswith("WO"))
        self.assertEqual(self._order(equipment_id=self.generator.id).priority, "2")  # critical
        with self.assertRaises(UserError):
            self._order(site_id=False)

    def test_the_whole_way(self):
        order = self._order(team_id=self.team.id)
        mine = order.with_user(self.tech)
        mine.action_take()
        self.assertEqual((order.state, order.technician_id), ("assigned", self.tech))
        with self.assertRaises(UserError):
            order.with_user(self.desk).action_take()
        mine.action_start()
        self.assertEqual(order.state, "progress")
        self.assertTrue(mine.my_timer)
        self.assertEqual(order.response_result, "met")
        mine.action_stop()
        self.assertFalse(order.time_ids.filtered(lambda line: not line.end))
        order.time_ids.sudo().start = fields.Datetime.now() - timedelta(hours=2)
        mine.write({"work_done": "Cleaned"})
        mine.action_done()
        self.assertEqual((order.state, order.completion_result), ("done", "met"))
        self.assertAlmostEqual(order.hours, 2, 1)
        self.assertAlmostEqual(order.sudo().cost_total, 40, 0)
        order.action_close()
        self.assertEqual(order.state, "closed")
        with self.assertRaises(UserError):
            order.write({"subject": "Changed"})
        with self.assertRaises(UserError):
            order.action_done()

    def test_one_clock_for_each_person(self):
        first, second = self._order(technician_id=self.tech.id), self._order(technician_id=self.tech.id)
        first.with_user(self.tech).action_start()
        second.with_user(self.tech).action_start()
        self.assertTrue(first.time_ids.end)
        self.assertFalse(second.time_ids.end)
        second.with_user(self.tech).action_start()
        self.assertEqual(len(second.time_ids), 1)

    def test_forgotten_clock(self):
        order = self._order(technician_id=self.tech.id)
        order.with_user(self.tech).action_start()
        order.time_ids.sudo().start = fields.Datetime.now() - timedelta(days=3)
        order.with_user(self.tech).action_stop()
        self.assertEqual(order.hours, 24)

    def test_checklist_first(self):
        order = self._order(technician_id=self.tech.id, check_ids=[(0, 0, {"name": "Filter"}), (0, 0, {"name": "Volts", "kind": "number", "limited": True, "low": 12, "high": 14}),
                                                                 (0, 0, {"name": "Note", "kind": "text", "required": False})])
        mine = order.with_user(self.tech)
        with self.assertRaises(UserError):
            mine.action_done()
        mine.action_all_good()
        tick, volts, note = order.check_ids
        self.assertEqual((tick.state, volts.state), ("good", "open"))
        volts.with_user(self.tech).value = 9
        self.assertEqual((volts.state, note.state), ("bad", "open"))
        mine.action_done()
        action = mine.action_follow_up()
        new = self.env["cafm.order"].browse(action["res_id"])
        self.assertEqual((new.follow_up_of_id, new.equipment_id, new.kind), (order, self.unit, "breakdown"))
        self.assertIn("Volts", new.subject)

    def test_a_measured_zero(self):
        order = self._order(check_ids=[(0, 0, {"name": "Leak", "kind": "number", "limited": True, "low": 0, "high": 1})])
        self.assertEqual(order.check_ids.state, "open")
        order.check_ids.measured = True
        self.assertEqual(order.check_ids.state, "good")

    def test_not_fixed(self):
        order = self._order(technician_id=self.tech.id, reported_on=self._at(0, 8))
        order.action_done()
        due = order.complete_by
        self.assertTrue(order._requester_answers(False))
        self.assertEqual((order.state, order.answer, order.reopened, order.done_on), ("assigned", "not", 1, False))
        self.assertGreaterEqual(order.complete_by, due)
        self.assertTrue(self._todos(order))
        order.action_done()
        self.assertFalse(order.answer)
        self.assertTrue(order._requester_answers(True))
        self.assertFalse(order._requester_answers(False))
        self.assertEqual(order.state, "done")

    def test_not_fixed_too_late(self):
        order = self._order(technician_id=self.tech.id)
        order.action_done()
        order.sudo().done_on = fields.Datetime.now() - timedelta(days=8)
        self.assertFalse(order._requester_answers(False))
        self.env["cafm.order"]._cron_close()
        self.assertEqual(order.state, "closed")
        order.action_reopen()
        self.assertEqual(order.state, "assigned")

    def test_reported_twice(self):
        first, second = self._order(), self._order(requester="Omar")
        second._join(first)
        self.assertEqual((second.state, second.duplicate_of_id, first.duplicate_ids), ("cancelled", first, second))
        third = self._order()
        with self.assertRaises(UserError):
            third._join(third)
        first._join(third)
        self.assertEqual(second.duplicate_of_id, third)

    def test_cancel_gives_nothing_away(self):
        order = self._order(technician_id=self.tech.id)
        with self.assertRaises(AccessError):
            order.with_user(self.tech).action_cancel()
        order.part_ids = [(0, 0, {"product_id": self.filter.id})]
        order.part_ids.action_use()
        with self.assertRaises(UserError):
            order.action_cancel()
        order.part_ids.action_give_back()
        order.action_cancel()
        self.assertEqual(order.state, "cancelled")

    def test_wrong_place(self):
        other = self.env["cafm.building"].create({"name": "B", "code": "B", "site_id": self.site.id})
        with self.assertRaises(ValidationError):
            self._order(equipment_id=self.unit.id, building_id=other.id)
        order = self._order()
        with self.assertRaises(ValidationError):
            order.space_id = self.env["cafm.space"].create({"name": "X", "code": "X", "building_id": other.id})

    def test_assigned_follows_people(self):
        order = self._order(technician_id=self.tech.id)
        self.assertEqual(order.state, "assigned")
        order.technician_id = False
        self.assertEqual(order.state, "new")

    def test_copy_starts_fresh(self):
        order = self._order(technician_id=self.tech.id)
        order.action_done()
        copy = order.copy()
        self.assertEqual((copy.state, copy.done_on, copy.source), ("assigned", False, "desk"))
        self.assertNotEqual(copy.name, order.name)
        self.assertNotEqual(copy.sudo().access_token, order.sudo().access_token)

    def test_work_order_with_time_is_not_deleted(self):
        order = self._order(technician_id=self.tech.id)
        order.with_user(self.tech).action_start()
        with self.assertRaises(UserError):
            order.with_user(self.boss).unlink()

    def test_mail_to_the_requester(self):
        order = self._order(email="occupant@example.com", requester="Omar", technician_id=self.tech.id)
        order.action_done()
        mail = self.env["mail.mail"].sudo().search([("email_to", "=", "occupant@example.com")])
        self.assertEqual(len(mail), 1)
        self.assertIn(order.sudo().access_token, mail.body_html)
        self.assertNotIn(order.sudo().access_token, " ".join(order.message_ids.mapped("body")))
        self.site.email_updates = False
        order.action_reopen()
        order.action_done()
        self.assertEqual(self.env["mail.mail"].sudo().search_count([("email_to", "=", "occupant@example.com")]), 1)
