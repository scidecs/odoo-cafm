# -*- coding: utf-8 -*-
from odoo.exceptions import UserError, ValidationError
from odoo.tests import Form, tagged

from .common import CafmCase


@tagged("post_install", "-at_install")
class TestParts(CafmCase):

    def _part(self, order, product=None, quantity=1, user=None):
        return self.env["cafm.order.part"].with_user(user or self.tech).create({"order_id": order.id, "product_id": (product or self.filter).id, "quantity": quantity})

    def test_out_of_the_store_and_back(self):
        """The technician has no stock role and still takes the part out."""
        order = self._order(technician_id=self.tech.id)
        part = self._part(order, quantity=2)
        self.assertEqual((part.available, part.stocked), (5, True))
        part.action_use()
        self.assertEqual((self._stock(self.filter), part.sudo().cost, order.sudo().cost_parts), (3, 24, 24))
        move = part.sudo().move_ids
        self.assertEqual((move.state, move.origin), ("done", order.name))
        for call in (part.action_use, part.unlink, lambda: part.write({"quantity": 1})):
            with self.assertRaises(UserError):
                call()
        part.action_give_back()
        self.assertEqual((self._stock(self.filter), order.sudo().cost_parts), (5, 0))

    def test_cost_stays_as_it_was(self):
        order = self._order(technician_id=self.tech.id)
        part = self._part(order)
        part.action_use()
        self.filter.standard_price = 99
        self.assertEqual(part.sudo().cost, 12)

    def test_part_that_is_not_stocked(self):
        order = self._order(technician_id=self.tech.id)
        part = self._part(order, self.rag, 3)
        part.action_use()
        self.assertFalse(part.sudo().move_ids)
        self.assertEqual(order.sudo().cost_total, 6)

    def test_store_of_the_site(self):
        store = self.env["stock.location"].create({"name": "Site store", "usage": "internal", "location_id": self.warehouse.lot_stock_id.location_id.id, "company_id": self.company.id})
        self.site.location_id = store
        order = self._order(technician_id=self.tech.id)
        part = self._part(order)
        self.assertEqual(part.available, 0)
        part.action_use()
        self.assertEqual(part.sudo().move_ids.location_id, store)
        self.assertEqual(self._stock(self.filter), 5)

    def test_lots_are_refused(self):
        self.filter.tracking = "lot"
        part = self._part(self._order(technician_id=self.tech.id))
        with self.assertRaises(UserError):
            part.action_use()

    def test_quantity(self):
        with self.assertRaises(ValidationError):
            self._part(self._order(technician_id=self.tech.id), quantity=0)

    def test_buy(self):
        buyer = self._user("buyer", "coordinator", extra=("purchase.group_purchase_user",))
        order = self._order(contractor_id=self.contractor.id)
        self._part(order, quantity=8, user=self.desk)
        with Form(self.env["cafm.buy"].with_user(buyer).with_context(default_order_id=order.id)) as form:
            self.assertEqual((form.partner_id, len(form.part_ids)), (self.partner, 1))
            form.service_id = self.work
            form.service_price = 150
        form.record.action_buy()
        buy = order.sudo().purchase_ids
        self.assertEqual((buy.cafm_order_id, buy.partner_id, len(buy.order_line), buy.state), (order, self.partner, 2, "draft"))
        self.assertTrue(order.part_ids.ordered)
        self.assertEqual(order.sudo().cost_bought, 0)
        buy.order_line.write({"tax_ids" if "tax_ids" in buy.order_line._fields else "taxes_id": False})
        buy.button_confirm()
        self.assertEqual(order.sudo().cost_bought, 150)  # the filters cost when they are used
        with self.assertRaises(UserError):
            self.env["cafm.buy"].with_user(buyer).create({"order_id": order.id, "partner_id": self.partner.id, "part_ids": [(6, 0, order.part_ids.ids)]}).action_buy()

    def test_costs_of_places(self):
        order = self._order(technician_id=self.tech.id)
        self._part(order).action_use()
        self.assertEqual((self.building.cost_year, self.unit.cost_total), (12, 12))
