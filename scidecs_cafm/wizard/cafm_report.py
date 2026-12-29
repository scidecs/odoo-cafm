# -*- coding: utf-8 -*-
"""One page about a month, for the owner of the building."""
from odoo import _
from odoo import api, fields, models
from odoo.exceptions import ValidationError


class CafmMonthReport(models.TransientModel):
    _name = "cafm.month.report"
    _description = "Building report"

    site_id = fields.Many2one("cafm.site", required=True, default=lambda self: self.env["cafm.site"].search([], limit=1))
    building_id = fields.Many2one("cafm.building", domain="[('site_id', '=', site_id)]", help="Empty: the whole site.")
    date_from = fields.Date(string="From", required=True, default=lambda self: fields.Date.start_of(fields.Date.subtract(fields.Date.context_today(self), months=1), "month"))
    date_to = fields.Date(string="To", required=True, default=lambda self: fields.Date.end_of(fields.Date.subtract(fields.Date.context_today(self), months=1), "month"))
    with_costs = fields.Boolean(string="Show Costs", default=True)

    @api.constrains("date_from", "date_to", "building_id", "site_id")
    def _check_values(self):
        for report in self:
            if report.date_to < report.date_from:
                raise ValidationError(_("The period ends before it starts."))
            if report.building_id and report.building_id.site_id != report.site_id:
                raise ValidationError(_("%(place)s is not in %(building)s.", place=report.building_id.name, building=report.site_id.name))

    def action_print(self):
        return self.env.ref("scidecs_cafm.action_report_month").report_action(self)

    def _figures(self):
        """Everything on the page. Read with the rights of the person who prints it."""
        self.ensure_one()
        Order = self.env["cafm.order"]
        start = Order._start_of_day(self.site_id, self.date_from)
        end = Order._end_of_day(self.site_id, self.date_to)
        where = [("building_id", "=", self.building_id.id)] if self.building_id else [("site_id", "=", self.site_id.id)]
        where += [("state", "!=", "cancelled")]
        came = Order.search(where + [("reported_on", ">=", start), ("reported_on", "<=", end)])
        done = Order.search(where + [("done_on", ">=", start), ("done_on", "<=", end)])
        still = Order.search(where + [("is_open", "=", True)])

        def share(orders, name):
            counted = orders.filtered(name)
            return (len(counted.filtered(lambda order: order[name] == "met")), len(counted))
        planned = done.filtered(lambda order: order.kind == "planned")
        figures = {"came": len(came), "done": len(done), "open": len(still), "late": still.filtered("late").sorted("complete_by"), "response": share(done, "response_result"),
                   "completion": share(done, "completion_result"), "planned": len(planned), "breakdown": len(done.filtered(lambda order: order.kind == "breakdown")),
                   "planned_in_time": share(planned, "completion_result"), "reopened": len(done.filtered("reopened")), "hours": sum(done.mapped("hours")), "services": [], "machines": [], "costs": False}
        for service in done.service_id:
            orders = done.filtered(lambda order: order.service_id == service)
            figures["services"].append((service.name, len(orders), share(orders, "completion_result")))
        figures["services"].sort(key=lambda row: -row[1])
        money = self.with_costs and self.env.user.has_group("scidecs_cafm.group_cafm_manager")
        broken = came.filtered(lambda order: order.kind == "breakdown" and order.equipment_id)
        for item in broken.equipment_id:
            orders = broken.filtered(lambda order: order.equipment_id == item)
            figures["machines"].append((item.display_name, len(orders), sum(orders.mapped("cost_total")) if money else 0))
        figures["machines"] = sorted(figures["machines"], key=lambda row: (-row[1], -row[2]))[:5]
        if money:
            figures["costs"] = {name: sum(done.mapped("cost_" + name)) for name in ("labour", "parts", "bought", "total")}
        return figures
