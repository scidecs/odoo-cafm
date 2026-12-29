# -*- coding: utf-8 -*-
from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestExample(TransactionCase):
    """Also the first look at an empty database: nothing but what the app itself brings."""

    def setUp(self):
        super().setUp()
        self.example = self.env["cafm.example"].create({})
        if self.example.loaded:
            self.skipTest("The example is already here.")

    def test_load_and_remove(self):
        models = ("cafm.site", "cafm.building", "cafm.space", "cafm.equipment", "cafm.order", "cafm.plan", "cafm.contractor", "cafm.contract", "cafm.document", "cafm.meter")
        every = lambda: {model: self.env[model].with_context(active_test=False).search_count([]) for model in models}
        before = every()
        self.example.action_load()
        orders = self.env["cafm.order"].search([("site_id.code", "=", "EX-TL")])
        self.assertGreater(len(orders), 40)
        self.assertEqual(set(orders.mapped("state")), {"new", "assigned", "progress", "hold", "done", "closed"})
        self.assertEqual({"met", "missed"}, set(orders.filtered("completion_result").mapped("completion_result")))
        self.assertGreater(sum(orders.mapped("cost_total")), 0)
        self.assertFalse(self.env["mail.mail"].search_count([("email_to", "!=", False), ("body_html", "ilike", "/cafm/request/")]))
        # Something added by hand on the example site goes with it
        part = self.env["cafm.order.part"].create({"order_id": orders.filtered(lambda order: order.state == "new")[0].id, "product_id": self.env["product.product"].create({"name": "Own"}).id})
        part.action_use()
        self.env["cafm.example"].create({}).action_remove()
        self.assertEqual(every(), before)
        with self.assertRaises(UserError):
            self.env["cafm.example"].create({}).action_remove()
        self.env["cafm.example"].create({}).action_load()

    def test_demo_data(self):
        from odoo.tools.convert import convert_file
        convert_file(self.env, "scidecs_cafm", "demo/cafm_demo.xml", {}, "init", noupdate=True)
        self.assertTrue(self.env["cafm.example"].create({}).loaded)

    def test_scheduled_actions(self):
        self.env["cafm.plan"]._cron_make_orders()
        self.env["cafm.order"]._cron_late()
        self.env["cafm.order"]._cron_close()
        self.env["cafm.document"]._cron_reminders()
        for name in ("plan", "late", "daily"):
            cron = self.env.ref("scidecs_cafm.cron_cafm_" + name)
            self.assertTrue(cron.active)
            if "numbercall" in cron._fields:
                self.assertEqual(cron.numbercall, -1)
