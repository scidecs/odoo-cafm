# -*- coding: utf-8 -*-
from datetime import date, timedelta
from unittest.mock import patch

from odoo import fields
from odoo.exceptions import UserError, ValidationError
from odoo.tests import tagged

from .common import CafmCase


@tagged("post_install", "-at_install")
class TestPlan(CafmCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.today = cls.env["cafm.order"]._today(cls.site)

    def _plan(self, item=None, line=None, **vals):
        values = {"name": "Service", "every": 1, "unit": "months", "lead_days": 0, "line_ids": [(0, 0, dict({"equipment_id": (item or self.unit).id}, **(line or {})))], **vals}
        return self.env["cafm.plan"].with_user(self.desk).create(values)

    def _on(self, day):
        return patch.object(fields.Date, "context_today", staticmethod(lambda *args, **kwargs: day))

    def test_by_date(self):
        plan = self._plan(line={"next_date": self.today}, team_id=self.team.id, checklist_id=self.env.ref("scidecs_cafm.checklist_air").id,
                          part_ids=[(0, 0, {"product_id": self.filter.id, "quantity": 2})], instructions="Switch off first")
        self.env["cafm.plan"]._cron_make_orders()
        order = plan.line_ids.order_id
        self.assertEqual((order.kind, order.source, order.team_id, order.equipment_id, order.subject), ("planned", "plan", self.team, self.unit, "Service"))
        self.assertEqual((len(order.check_ids), order.part_ids.quantity, order.description), (5, 2, "Switch off first"))
        self.assertEqual(plan.line_ids.next_date, fields.Date.add(self.today, months=1))
        self.assertEqual(order._local(order.complete_by)[-5:], "23:59")
        self.env["cafm.plan"]._cron_make_orders()
        self.assertEqual(self.env["cafm.order"].search_count([("plan_line_id", "in", plan.line_ids.ids)]), 1)

    def test_not_yet(self):
        plan = self._plan(line={"next_date": fields.Date.add(self.today, days=8)}, lead_days=7)
        with self.assertRaises(UserError):
            plan.action_make_orders()
        plan.lead_days = 8
        plan.action_make_orders()
        self.assertTrue(plan.line_ids.waiting)

    def test_missed_dates_make_one_order(self):
        plan = self._plan(line={"next_date": fields.Date.subtract(self.today, months=4, days=1)})
        plan.action_make_orders()
        self.assertEqual(len(self.env["cafm.order"].search([("plan_line_id", "in", plan.line_ids.ids)])), 1)
        self.assertGreater(plan.line_ids.next_date, self.today)

    def test_end_of_the_month_stays(self):
        plan = self._plan(line={"next_date": date(2026, 1, 31)})
        with self._on(date(2026, 3, 1)):
            plan.line_ids._make_due()
        self.assertEqual(plan.line_ids.next_date, date(2026, 3, 31))

    def test_from_the_day_it_was_done(self):
        plan = self._plan(line={"next_date": fields.Date.subtract(self.today, days=10)}, basis="done", technician_id=self.tech.id)
        plan.action_make_orders()
        order = plan.line_ids.order_id
        self.assertEqual(order.state, "assigned")
        order.action_done()
        self.assertEqual((plan.line_ids.done_on, plan.line_ids.next_date), (self.today, fields.Date.add(self.today, months=1)))

    def test_by_meter(self):
        Meter = self.env["cafm.meter"].with_user(self.tech)
        Meter.create({"equipment_id": self.generator.id, "value": 100})
        plan = self._plan(self.generator, by_date=False, by_meter=True, every_meter=250)
        line = plan.line_ids
        self.assertEqual((line.next_meter, line.next_date), (350, False))
        Meter.create({"equipment_id": self.generator.id, "value": 349})
        self.env["cafm.plan"]._cron_make_orders()
        self.assertFalse(line.order_id)
        Meter.create({"equipment_id": self.generator.id, "value": 360})
        self.env["cafm.plan"]._cron_make_orders()
        self.assertTrue(line.order_id)
        line.order_id.technician_id = self.tech
        line.order_id.action_done()
        self.assertEqual(line.next_meter, 610)

    def test_whichever_comes_first(self):
        Meter = self.env["cafm.meter"]
        Meter.create({"equipment_id": self.generator.id, "value": 0})
        plan = self._plan(self.generator, by_meter=True, every_meter=100, line={"next_date": fields.Date.add(self.today, days=20)})
        Meter.create({"equipment_id": self.generator.id, "value": 100})
        plan.action_make_orders()
        order = plan.line_ids.order_id
        self.assertEqual(order.complete_by.date(), order.env["cafm.order"]._end_of_day(self.site, self.today).date())

    def test_new_meter_keeps_what_was_left(self):
        Meter = self.env["cafm.meter"]
        Meter.create({"equipment_id": self.generator.id, "value": 900})
        plan = self._plan(self.generator, by_date=False, by_meter=True, every_meter=250)
        Meter.create({"equipment_id": self.generator.id, "value": 1000})
        with self.assertRaises(ValidationError):
            Meter.create({"equipment_id": self.generator.id, "value": 3})
        new = Meter.create({"equipment_id": self.generator.id, "value": 3, "new_meter": True})
        self.assertEqual((plan.line_ids.next_meter, self.generator.meter_value), (153, 3))
        new.unlink()
        self.assertEqual((plan.line_ids.next_meter, self.generator.meter_value), (1150, 1000))

    def test_readings(self):
        Meter = self.env["cafm.meter"]
        with self.assertRaises(UserError):
            Meter.create({"equipment_id": self.unit.id, "value": 1})
        first = Meter.create({"equipment_id": self.generator.id, "value": 5, "read_on": fields.Datetime.now() - timedelta(days=1)})
        with self.assertRaises(ValidationError):
            Meter.create({"equipment_id": self.generator.id, "value": 6, "read_on": fields.Datetime.now() - timedelta(days=2)})
        Meter.create({"equipment_id": self.generator.id, "value": 7})
        with self.assertRaises(UserError):
            first.unlink()
        with self.assertRaises(UserError):
            first.value = 6

    def test_cancelled_visit(self):
        plan = self._plan(line={"next_date": self.today})
        plan.action_make_orders()
        plan.line_ids.order_id.action_cancel()
        self.assertFalse(plan.line_ids.done_on or plan.line_ids.waiting)
        self.assertEqual(plan.line_ids.next_date, fields.Date.add(self.today, months=1))

    def test_retired_machine(self):
        plan = self._plan(line={"next_date": self.today})
        self.unit.state = "retired"
        self.assertFalse(plan.line_ids._make_due())

    def test_contractor_with_expired_papers(self):
        self.env["cafm.document"].create({"name": "Insurance", "contractor_id": self.contractor.id, "expires_on": fields.Date.subtract(self.today, days=1)})
        plan = self._plan(line={"next_date": self.today}, contractor_id=self.contractor.id)
        plan.action_make_orders()
        order = plan.line_ids.order_id
        self.assertFalse(order.contractor_id)
        self.assertTrue(self._todos(order))

    def test_building_without_machine(self):
        plan = self.env["cafm.plan"].create({"name": "Round", "line_ids": [(0, 0, {"building_id": self.building.id, "next_date": self.today})]})
        plan.action_make_orders()
        self.assertEqual((plan.line_ids.order_id.building_id, plan.line_ids.order_id.equipment_id.id), (self.building, False))

    def test_impossible_plans(self):
        for vals in ({"by_date": False}, {"every": 0}, {"by_meter": True, "every_meter": 0}, {"by_date": False, "by_meter": True, "every_meter": 5}):
            with self.assertRaises(ValidationError), self.env.cr.savepoint():
                self._plan(**vals)
