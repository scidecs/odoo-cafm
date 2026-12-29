# -*- coding: utf-8 -*-
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import tagged

from .common import CafmCase


@tagged("post_install", "-at_install")
class TestTwoCompanies(CafmCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        env = cls.env
        cls.second = env["res.company"].create({"name": "Second Estate"})
        cls.calendar2 = cls._calendar(cls.second)
        cls.site2 = env["cafm.site"].create({"name": "Far Park", "code": "FP", "company_id": cls.second.id, "calendar_id": cls.calendar2.id, "tz": "UTC"})
        cls.building2 = env["cafm.building"].create({"name": "Far", "code": "A", "site_id": cls.site2.id})
        cls.unit2 = env["cafm.equipment"].create({"name": "Far pump", "building_id": cls.building2.id})
        cls.desk2 = cls._user("desk2", "coordinator", cls.second)

    def test_each_company_sees_its_own(self):
        first = self._order()
        second = self._order(user=self.desk2, equipment_id=self.unit2.id)
        self.assertEqual((first.company_id, second.company_id), (self.company, self.second))
        for record in (second, self.site2, self.building2, self.unit2):
            with self.assertRaises(AccessError):
                record.with_user(self.boss).read(["display_name"])
        self.assertNotIn(first, self.env["cafm.order"].with_user(self.desk2).search([]))
        with self.assertRaises(AccessError):
            self._order(equipment_id=self.unit2.id)

    def test_nothing_is_mixed(self):
        with self.assertRaises(ValidationError):
            self.env["cafm.order"].create({"subject": "x", "equipment_id": self.unit2.id, "team_id": self.team.id})
        with self.assertRaises(ValidationError):
            self.env["cafm.order"].create({"subject": "x", "equipment_id": self.unit2.id, "contractor_id": self.contractor.id})
        with self.assertRaises(ValidationError):
            self.env["cafm.plan"].create({"name": "x", "company_id": self.second.id, "line_ids": [(0, 0, {"equipment_id": self.unit.id})]})
        order = self.env["cafm.order"].create({"subject": "x", "equipment_id": self.unit2.id})
        with self.assertRaises(ValidationError):
            self.env["purchase.order"].create({"partner_id": self.partner.id, "cafm_order_id": order.id})

    def test_company_of_a_site_with_orders(self):
        self._order()
        with self.assertRaises(ValidationError):
            self.site.company_id = self.second
        with self.assertRaises(ValidationError):
            self.building.site_id = self.site2

    def test_team_and_target_of_the_right_company(self):
        self.air.with_company(self.company).team_id = self.team
        order = self.env["cafm.order"].create({"subject": "x", "equipment_id": self.unit2.id, "service_id": self.air.id})
        self.assertFalse(order.team_id)
        own = self.env["cafm.target"].create({"priority": "1", "company_id": self.company.id, "response_hours": 1, "completion_hours": 2})
        self.assertEqual(self._order().target_id, own)
        self.assertNotEqual(order.target_id, own)

    def test_part_from_the_right_store(self):
        order = self.env["cafm.order"].create({"subject": "x", "equipment_id": self.unit2.id, "part_ids": [(0, 0, {"product_id": self.filter.id})]})
        order.part_ids.action_use()
        self.assertEqual(order.part_ids.move_ids.company_id, self.second)
        self.assertEqual(self._stock(self.filter), 5)

    def test_example_for_each_company(self):
        Example = self.env["cafm.example"].with_user(self._user("boss2", "manager", self.second))
        Example.create({}).action_load()
        self.assertTrue(Example.create({}).loaded)
        self.assertFalse(self.env["cafm.example"].with_user(self.boss).create({}).loaded and not self.env["cafm.site"].search_count([("code", "=", "EX-HP"), ("company_id", "=", self.company.id)]))
        with self.assertRaises(UserError):
            Example.create({}).action_load()
