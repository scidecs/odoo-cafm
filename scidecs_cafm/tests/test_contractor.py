# -*- coding: utf-8 -*-
from odoo import fields
from odoo.exceptions import UserError, ValidationError
from odoo.tests import tagged

from .common import CafmCase


@tagged("post_install", "-at_install")
class TestContractor(CafmCase):

    def _day(self, days):
        return fields.Date.add(self.env["cafm.order"]._today(self.site), days=days)

    def _paper(self, days, **vals):
        return self.env["cafm.document"].create({"name": "Insurance", "expires_on": self._day(days), **(vals or {"contractor_id": self.contractor.id})})

    def test_valid_papers(self):
        self._paper(0)  # still valid today
        order = self._order(contractor_id=self.contractor.id, worker_ids=[(6, 0, self.worker.ids)])
        self.assertEqual(order.state, "assigned")
        self.assertTrue(self.contractor.papers_ok)

    def test_expired_papers(self):
        self._paper(-1)
        self.assertFalse(self.contractor.papers_ok)
        with self.assertRaises(UserError):
            self._order(contractor_id=self.contractor.id)
        order = self._order(user=self.boss, contractor_id=self.contractor.id)
        self.assertIn("Insurance", " ".join(order.message_ids.mapped("body")))

    def test_expired_paper_of_the_crew(self):
        self._paper(-1, worker_id=self.worker.id)
        order = self._order(contractor_id=self.contractor.id)
        with self.assertRaises(UserError):
            order.worker_ids = self.worker

    def test_manual_without_date_is_fine(self):
        self.env["cafm.document"].create({"name": "Old brochure", "contractor_id": self.contractor.id, "needed": False, "expires_on": self._day(-50)})
        self.env["cafm.document"].create({"name": "Manual", "contractor_id": self.contractor.id})
        self.assertTrue(self.contractor.papers_ok)

    def test_crew_of_another_contractor(self):
        other = self.env["cafm.contractor"].create({"partner_id": self.env["res.partner"].create({"name": "Others"}).id})
        with self.assertRaises(ValidationError):
            self._order(contractor_id=other.id, worker_ids=[(6, 0, self.worker.ids)])

    def test_contract_is_found(self):
        Contract = self.env["cafm.contract"]
        wide = Contract.create({"name": "All", "contractor_id": self.contractor.id, "start_on": self._day(-10), "end_on": self._day(100)})
        order = self._order(contractor_id=self.contractor.id)
        self.assertEqual(order.contract_id, wide)
        self.assertFalse(order.contract_cover)
        wide.cover = "full"
        self.assertEqual(order.with_user(self.tech).contract_cover, "full")
        exact = Contract.create({"name": "Cooler", "contractor_id": self.contractor.id, "start_on": self._day(-10), "end_on": self._day(100), "equipment_ids": [(6, 0, self.unit.ids)]})
        self.assertEqual(self._order(contractor_id=self.contractor.id).contract_id, exact)
        self.assertEqual(self._order(contractor_id=self.contractor.id, equipment_id=self.generator.id).contract_id, wide)
        (wide | exact).write({"start_on": self._day(-20), "end_on": self._day(-1)})
        self.assertFalse(self._order(contractor_id=self.contractor.id).contract_id)
        order.contractor_id = False
        self.assertFalse(order.contract_id)

    def test_reminders_once(self):
        paper, far = self._paper(20, equipment_id=self.unit.id), self._paper(200, equipment_id=self.unit.id)
        contract = self.env["cafm.contract"].create({"name": "Ends", "contractor_id": self.contractor.id, "start_on": self._day(-300), "end_on": self._day(30), "site_ids": [(6, 0, self.site.ids)]})
        self.assertEqual((paper.state, far.state, contract.state), ("soon", "valid", "ending"))
        for _turn in range(2):
            self.env["cafm.document"]._cron_reminders()
        self.assertEqual((len(self._todos(self.unit)), len(self._todos(contract))), (1, 1))
        self.assertEqual(self._todos(self.unit).user_id, self.boss)
        paper.expires_on = self._day(10)  # a new date is watched again
        self.env["cafm.document"]._cron_reminders()
        self.assertEqual(len(self._todos(self.unit)), 2)

    def test_one_owner(self):
        for owner in ({}, {"contractor_id": self.contractor.id, "worker_id": self.worker.id}):
            with self.assertRaises(ValidationError), self.env.cr.savepoint():
                self.env["cafm.document"].create({"name": "Paper", **owner})

    def test_dates(self):
        with self.assertRaises(ValidationError):
            self.env["cafm.contract"].create({"name": "X", "contractor_id": self.contractor.id, "start_on": self._day(1), "end_on": self._day(0)})
        with self.assertRaises(ValidationError):
            self._paper(1).issued_on = self._day(3)
