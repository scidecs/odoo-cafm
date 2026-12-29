# -*- coding: utf-8 -*-
from odoo import fields
from odoo.tests import Form, tagged

from .common import CafmCase


@tagged("post_install", "-at_install")
class TestScreens(CafmCase):

    def test_all_views_load(self):
        """Every menu opens for the people who see it, with and without records."""
        root = self.env.ref("scidecs_cafm.menu_scidecs_cafm_root")
        self.env["cafm.example"].create({})._load()
        for user in (self.requester, self.tech, self.desk, self.boss):
            env = self.env(user=user)
            menus = env["ir.ui.menu"].search([("id", "child_of", root.id), ("id", "in", list(env["ir.ui.menu"]._visible_menu_ids()))])
            self.assertGreater(len(menus), 1)
            for menu in menus:
                action = menu.sudo().action
                if not action or action._name != "ir.actions.act_window" or not action.res_model.startswith("cafm."):
                    continue
                views = [(view.view_id.id, view.view_mode) for view in action.view_ids] or [(False, mode) for mode in action.view_mode.split(",")]
                with self.subTest(user=user.login, menu=menu.name):
                    shown = env[action.res_model].get_views(views + [(False, "search")])
                    if action.target != "new":
                        known = shown["models"][action.res_model]
                        names = list(known.get("fields", known))  # Odoo 17 gives the fields without this step in between
                        self.assertTrue(names)
                        domain = eval(action.domain, {"uid": user.id}) if action.domain else []
                        env[action.res_model].search(domain, limit=5).read(names)
                        env[action.res_model].with_context(active_test=False).search([], limit=3).read(names)

    def test_menus_by_role(self):
        def sees(user, name):
            return self.env.ref("scidecs_cafm." + name).id in self.env["ir.ui.menu"].with_user(user)._visible_menu_ids()
        self.assertFalse(sees(self.outsider, "menu_scidecs_cafm_root"))
        self.assertTrue(sees(self.requester, "menu_cafm_mine"))
        self.assertFalse(sees(self.requester, "menu_cafm_board") or sees(self.tech, "menu_cafm_reports") or sees(self.desk, "menu_cafm_cost") or sees(self.desk, "menu_cafm_config"))
        self.assertTrue(sees(self.tech, "menu_cafm_order") and sees(self.desk, "menu_cafm_plan") and sees(self.boss, "menu_cafm_config"))

    def test_forms_by_role(self):
        with Form(self.env["cafm.order"].with_user(self.requester)) as form:
            form.subject = "Cold"
            form.space_id = self.room
            self.assertEqual((form.building_id, form.site_id), (self.building, self.site))
        self.assertEqual(form.record.state, "new")
        with Form(form.record) as form:  # and look at it again, without the right to change it
            self.assertEqual(form.subject, "Cold")
        with Form(self.env["cafm.order"].with_user(self.desk)) as form:
            form.subject = "Warm"
            form.equipment_id = self.generator
            self.assertEqual((form.building_id, form.priority), (self.building, "2"))
            form.technician_id = self.tech
        order = form.record
        with Form(order.with_user(self.tech)) as form:
            form.work_done = "Tested"
            with form.part_ids.new() as part:
                part.product_id = self.filter
            with form.time_ids.new() as line:
                line.end = fields.Datetime.add(line.start, hours=1)
        self.assertEqual((order.part_ids.product_id, order.hours), (self.filter, 1))
        with Form(order.with_user(self.boss)) as form:
            form.priority = "1"

    def test_forms_of_the_setup(self):
        with Form(self.env["cafm.site"].with_user(self.boss)) as form:
            form.name, form.code = "New", "NEW"
        with Form(self.env["cafm.building"].with_user(self.desk)) as form:
            form.name, form.code, form.site_id = "North", "N", self.site
            with form.floor_ids.new() as floor:
                floor.name = "Ground"
        with Form(self.env["cafm.equipment"].with_user(self.desk)) as form:
            form.name, form.building_id = "Pump", self.building
            form.space_id = self.room
            self.assertEqual(form.floor_id, self.floor)
        self.assertTrue(form.record.code.startswith("EQ-"))
        with Form(self.env["cafm.plan"].with_user(self.desk)) as form:
            form.name = "Service"
            with form.line_ids.new() as line:
                line.equipment_id = self.unit
                self.assertEqual(line.building_id, self.building)
        self.assertTrue(form.record.next_date)
        with Form(self.env["cafm.contractor"].with_user(self.desk)) as form:
            form.partner_id = self.env["res.partner"].create({"name": "Fresh"})
            with form.worker_ids.new() as worker:
                worker.name = "Bo"
        with Form(self.env["cafm.contract"].with_user(self.desk)) as form:
            form.name, form.contractor_id, form.end_on = "Year", self.contractor, fields.Date.add(fields.Date.today(), years=1)
        with Form(self.env["cafm.target"].with_user(self.boss)) as form:
            form.response_hours, form.completion_hours = 1, 2

    def test_dialogs(self):
        order, other = self._order(), self._order()
        with Form(self.env["cafm.hold.ask"].with_user(self.desk).with_context(default_order_id=order.id)) as form:
            form.reason_id = self.env.ref("scidecs_cafm.hold_part")
        form.record.action_hold()
        self.assertEqual(order.state, "hold")
        with Form(self.env["cafm.join"].with_user(self.desk).with_context(default_order_id=other.id)) as form:
            form.other_id = order
        form.record.action_join()
        self.assertEqual(other.duplicate_of_id, order)

    def test_reports_render(self):
        order = self._order(technician_id=self.tech.id, check_ids=[(0, 0, {"name": "Filter in place"})], part_ids=[(0, 0, {"product_id": self.filter.id})])
        order.with_user(self.tech).action_start()
        order.part_ids.action_use()
        order.action_all_good()
        order.with_user(self.tech).action_done()
        today = fields.Date.context_today(order)
        Report = self.env["ir.actions.report"]
        for user, money in ((self.desk, False), (self.boss, True)):
            month = self.env["cafm.month.report"].with_user(user).create({"site_id": self.site.id, "date_from": today, "date_to": fields.Date.add(today, days=1)})
            month.action_print()
            html = Report.with_user(user)._render_qweb_html("scidecs_cafm.report_month", month.ids)[0].decode()
            self.assertIn("Test Park", html)
            self.assertEqual("Cost of the work done" in html, money)
            self.assertEqual(month._figures()["done"], 1)
        html = Report._render_qweb_html("scidecs_cafm.report_order", order.ids)[0].decode()
        for text in (order.name, "Filter in place", "Tech"):
            self.assertIn(text, html)
        for name, records in (("equipment", self.unit | self.generator), ("space", self.room), ("building", self.building)):
            html = Report.with_user(self.desk)._render_qweb_html("scidecs_cafm.report_label_" + name, records.ids)[0].decode()
            self.assertIn(records[0].name, html)
            self.assertEqual(html.count("data:image/svg+xml;base64"), len(records))
            self.assertTrue(records.action_print_labels())

    def test_buttons_open_lists(self):
        self._order()
        for record in (self.site, self.building, self.room, self.unit, self.contractor):
            action = record.with_user(self.desk).action_orders()
            self.env[action["res_model"]].with_user(self.desk).search(action["domain"])
        self.assertTrue(self.building.action_spaces()["domain"] and self.building.action_equipment()["domain"])
