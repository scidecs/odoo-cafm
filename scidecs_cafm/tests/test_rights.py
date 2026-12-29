# -*- coding: utf-8 -*-
from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged

from .common import PHOTO, CafmCase


@tagged("post_install", "-at_install")
class TestRights(CafmCase):

    def test_no_role_nothing(self):
        order = self._order()
        for record in (order, self.unit, self.site, self.contractor, self.team):
            with self.assertRaises(AccessError):
                record.with_user(self.outsider).read(["display_name"])
        with self.assertRaises(AccessError):
            self._order(user=self.outsider)

    def test_requester(self):
        """Staff report and see their own requests, without the inner side of them."""
        order = self.env["cafm.order"].with_user(self.requester).create({"subject": "Cold", "space_id": self.room.id, "photo_ids": [(0, 0, {"image": PHOTO})]})
        self.assertEqual((order.source, order.requester, order.requested_by_id, len(order.sudo().photo_ids)), ("staff", "Requester", self.requester, 1))
        other = self._order()
        self.assertEqual(self.env["cafm.order"].with_user(self.requester).search([]), order)
        with self.assertRaises(AccessError):
            other.with_user(self.requester).read(["subject"])
        with self.assertRaises(AccessError):
            order.write({"subject": "New"})
        for name in ("cost_total", "access_token", "email"):
            with self.assertRaises(AccessError):
                order.read([name])
        for record in (self.contractor, self.team):
            with self.assertRaises(AccessError):
                record.with_user(self.requester).read(["name"])
        with self.assertRaises(AccessError):
            order.action_start()

    def test_requester_gives_only_the_report(self):
        for vals in ({"priority": "3"}, {"technician_id": self.tech.id}, {"team_id": self.team.id}, {"requested_by_id": self.desk.id}, {"contractor_id": self.contractor.id}, {"reported_on": "2020-01-01 00:00:00"}):
            with self.assertRaises(AccessError):
                self.env["cafm.order"].with_user(self.requester).create({"subject": "Cold", "space_id": self.room.id, **vals})

    def test_defaults_in_the_context_are_values_too(self):
        context = {"default_priority": "3", "default_technician_id": self.tech.id, "default_state": "closed", "default_access_token": "x" * 32, "default_requested_by_id": self.desk.id}
        order = self.env["cafm.order"].with_user(self.requester).with_context(**context).create({"subject": "Cold", "space_id": self.room.id})
        self.assertEqual((order.state, order.priority, order.technician_id.id, order.requested_by_id), ("new", "1", False, self.requester))
        self.assertNotEqual(order.sudo().access_token, "x" * 32)
        order = self.env["cafm.order"].with_user(self.desk).with_context(default_state="closed", default_done_on="2020-01-01 00:00:00", default_equipment_id=self.unit.id).create({"subject": "Cold"})
        self.assertEqual((order.state, order.done_on, order.equipment_id), ("new", False, self.unit))

    def test_technician_sees_own_team(self):
        mine, team, foreign = self._order(technician_id=self.tech.id), self._order(team_id=self.team.id), self._order()
        found = self.env["cafm.order"].with_user(self.tech).search([])
        self.assertEqual(found & (mine | team | foreign), mine | team)
        self.assertFalse(self.env["cafm.order"].with_user(self.other_tech).search([("id", "in", (mine | team | foreign).ids)]))
        for record in (mine.with_user(self.other_tech), foreign.with_user(self.tech)):
            with self.assertRaises(AccessError):
                record.action_start()

    def test_technician_changes_work_only(self):
        order = self._order(technician_id=self.tech.id).with_user(self.tech)
        order.write({"work_done": "Cleaned", "cause": "Dust"})
        for vals in ({"priority": "0"}, {"technician_id": False}, {"contractor_id": self.contractor.id}, {"subject": "x"}, {"building_id": self.building.id}):
            with self.assertRaises(AccessError):
                order.write(vals)
        for call in (order.action_cancel, order.action_close, order.action_reopen, order.unlink):
            with self.assertRaises(UserError):
                call()
        for name in ("cost_total", "cost_labour"):
            with self.assertRaises(AccessError):
                order.read([name])
        with self.assertRaises(AccessError):
            self.team.with_user(self.tech).read(["hour_cost"])
        with self.assertRaises(AccessError):
            self.unit.with_user(self.tech).write({"name": "x"})
        with self.assertRaises(AccessError):
            self.worker.with_user(self.tech).read(["id_number"])

    def test_technician_time_and_checks(self):
        order = self._order(technician_id=self.tech.id, check_ids=[(0, 0, {"name": "Filter"})])
        Time = self.env["cafm.order.time"].with_user(self.tech)
        with self.assertRaises(AccessError):
            Time.create({"order_id": order.id, "user_id": self.other_tech.id})
        with self.assertRaises(AccessError):
            Time.create({"order_id": order.id, "rate": 500})
        line = Time.with_context(default_rate=500).create({"order_id": order.id})
        self.assertEqual(line.sudo().rate, 20)
        foreign = self._order(team_id=False)
        with self.assertRaises(AccessError):
            line.order_id = foreign
        check = order.check_ids.with_user(self.tech)
        check.result = "good"
        for vals in ({"name": "x"}, {"required": False}, {"state": "good"}):
            with self.assertRaises(AccessError):
                check.write(vals)

    def test_lists_of_the_message_area(self):
        """Odoo 17 sends them with every new record. Empty ones are fine, a message or follower in them is not."""
        Order = self.env["cafm.order"].with_user(self.requester)
        base = {"subject": "Cold", "site_id": self.site.id}
        order = Order.create({**base, "message_ids": [], "message_follower_ids": [(6, 0, [])], "activity_ids": [(5, 0, 0)]})
        self.assertEqual(order.sudo().requested_by_id, self.requester)
        for extra in ({"message_ids": [(0, 0, {"body": "x"})]}, {"message_follower_ids": [(0, 0, {"partner_id": self.boss.partner_id.id})]}, {"activity_ids": [(4, 1)]}):
            with self.assertRaises(AccessError):
                Order.create({**base, **extra})

    def test_values_nobody_types(self):
        order = self._order()
        for user in (self.tech, self.desk, self.boss):
            order.technician_id = self.tech
            for vals in ({"state": "closed"}, {"name": "X"}, {"done_on": "2020-01-01 00:00:00"}, {"complete_by": "2030-01-01 00:00:00"}, {"access_token": "x" * 32}, {"cost_total": 0},
                         {"completion_result": "met"}, {"answer": "fixed"}, {"hours": 1}):
                with self.assertRaises(AccessError):
                    order.with_user(user).write(vals)
                with self.assertRaises(AccessError):
                    self.env["cafm.order"].with_user(user).create(dict({"subject": "x", "equipment_id": self.unit.id}, **vals))
        part = self.env["cafm.order.part"].with_user(self.boss).create({"order_id": order.id, "product_id": self.filter.id})
        for vals in ({"used": True}, {"unit_cost": 0}, {"cost": 1}):
            with self.assertRaises(AccessError):
                part.write(vals)
        for record in (self.unit, self.room, self.building):
            with self.assertRaises(AccessError):
                record.with_user(self.boss).write({"qr_token": "a" * 32})
        with self.assertRaises(AccessError):
            self.env["cafm.hold"].with_user(self.boss).create({"order_id": order.id, "name": "x", "stops_clock": True})

    def test_new_code(self):
        old = self.unit.qr_token
        with self.assertRaises(AccessError):
            self.unit.with_user(self.tech).action_new_qr()
        self.unit.with_user(self.desk).action_new_qr()
        self.assertNotEqual(self.unit.qr_token, old)

    def test_setup_is_for_the_manager(self):
        for model, vals in (("cafm.target", {"response_hours": 1, "completion_hours": 2}), ("cafm.team", {"name": "x"}), ("cafm.hold.reason", {"name": "x"})):
            with self.assertRaises(AccessError):
                self.env[model].with_user(self.desk).create(vals)
            self.env[model].with_user(self.boss).create(vals)
        with self.assertRaises(AccessError):
            self.env["cafm.example"].with_user(self.desk).create({}).action_load()
