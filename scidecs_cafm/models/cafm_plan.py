# -*- coding: utf-8 -*-
"""Planned maintenance by date, by meter, or whichever comes first."""
import logging

from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError

from .compat import add_todo, refuse_values, without_defaults

_logger = logging.getLogger(__name__)

UNITS = [("days", "Days"), ("weeks", "Weeks"), ("months", "Months"), ("years", "Years")]


class CafmPlan(models.Model):
    _name = "cafm.plan"
    _description = "Maintenance plan"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "name"

    name = fields.Char(string="Plan", required=True, tracking=True, help="Becomes the title of the work orders, for example Clean the filters.")
    company_id = fields.Many2one("res.company", required=True, default=lambda self: self.env.company, index=True)
    active = fields.Boolean(default=True)
    by_date = fields.Boolean(default=True, tracking=True)
    every = fields.Integer(default=3, tracking=True)
    unit = fields.Selection(UNITS, default="months", required=True, tracking=True)
    basis = fields.Selection([("fixed", "The planned date"), ("done", "The day the work was done")], string="Next Date Counts From", default="fixed", required=True)
    lead_days = fields.Integer(string="Make Order Before (Days)", default=7)
    by_meter = fields.Boolean(string="By Meter")
    every_meter = fields.Float(string="Every (Meter)")
    service_id = fields.Many2one("cafm.service", string="Kind of Work")
    priority = fields.Selection([("0", "Low"), ("1", "Normal"), ("2", "High")], default="1", required=True)
    team_id = fields.Many2one("cafm.team", domain="[('company_id', '=', company_id)]")
    technician_id = fields.Many2one("res.users", domain=[("share", "=", False)])
    contractor_id = fields.Many2one("cafm.contractor", domain="[('company_id', '=', company_id)]")
    checklist_id = fields.Many2one("cafm.checklist", domain="[('company_id', 'in', (False, company_id))]")
    instructions = fields.Text()
    line_ids = fields.One2many("cafm.plan.line", "plan_id", string="Equipment and Places", copy=True)
    part_ids = fields.One2many("cafm.plan.part", "plan_id", string="Parts", copy=True)
    next_date = fields.Date(compute="_compute_next_date", string="Next")

    @api.depends("line_ids.next_date")
    def _compute_next_date(self):
        for plan in self:
            plan.next_date = min([line.next_date for line in plan.line_ids if line.next_date], default=False)

    @api.constrains("by_date", "every", "by_meter", "every_meter", "lead_days")
    def _check_rhythm(self):
        for plan in self:
            if not plan.by_date and not plan.by_meter:
                raise ValidationError(self.env._("Choose a date, a meter or both for %s.", plan.name))
            if plan.by_date and plan.every < 1:
                raise ValidationError(self.env._("The interval must be at least 1."))
            if plan.by_meter and plan.every_meter <= 0:
                raise ValidationError(self.env._("The meter interval must be above zero."))
            if plan.lead_days < 0:
                raise ValidationError(self.env._("The number of days can't be negative."))

    @api.constrains("company_id", "team_id", "contractor_id")
    def _check_people(self):
        for plan in self:
            for record in (plan.team_id, plan.contractor_id):
                if record and record.company_id != plan.company_id:
                    raise ValidationError(self.env._("%s belongs to another company.", record.display_name))

    def write(self, vals):
        result = super().write(vals)
        if vals.get("by_meter") or vals.get("by_date") or "every_meter" in vals:
            self.line_ids._first_values()
        return result

    def _step(self):
        return {self.unit: self.every}

    def action_make_orders(self):
        """Make the orders that are due now, without waiting for the night."""
        made = self.line_ids._make_due()
        if not made:
            raise UserError(self.env._("Nothing is due yet, or the work order of the last visit is still open."))
        return dict(self.env["ir.actions.act_window"]._for_xml_id("scidecs_cafm.action_cafm_order"), domain=[("id", "in", made.ids)], context={})

    @api.model
    def _cron_make_orders(self):
        """One line that can't be done must not stop the others: the desk is told about it."""
        for line in self.env["cafm.plan.line"].search([("plan_id.active", "=", True)]):
            try:
                with self.env.cr.savepoint():
                    line._make_due()
                    self.env.flush_all()
            except UserError as problem:
                self.env.invalidate_all()
                _logger.warning("Maintenance plan %s, line %s: %s", line.plan_id.name, line.id, problem.args[0])
                line._tell_problem()


class CafmPlanPart(models.Model):
    _name = "cafm.plan.part"
    _description = "Maintenance plan: part"

    plan_id = fields.Many2one("cafm.plan", required=True, ondelete="cascade", index=True)
    product_id = fields.Many2one("product.product", string="Part", required=True, domain=[("type", "!=", "service")])
    quantity = fields.Float(default=1, required=True)

    @api.constrains("quantity")
    def _check_quantity(self):
        if any(part.quantity <= 0 for part in self):
            raise ValidationError(self.env._("The quantity of a part must be above zero."))


class CafmPlanLine(models.Model):
    _name = "cafm.plan.line"
    _description = "Maintenance plan: equipment or place"
    _order = "next_date, id"

    plan_id = fields.Many2one("cafm.plan", required=True, ondelete="cascade", index=True)
    company_id = fields.Many2one(related="plan_id.company_id", store=True, index=True)
    equipment_id = fields.Many2one("cafm.equipment", ondelete="cascade", index=True, domain="[('company_id', '=', company_id), ('state', '!=', 'retired')]")
    building_id = fields.Many2one("cafm.building", compute="_compute_building_id", store=True, readonly=False, index=True, ondelete="cascade", domain="[('company_id', '=', company_id)]")
    space_id = fields.Many2one("cafm.space", domain="[('building_id', '=', building_id)]", ondelete="cascade")
    next_date = fields.Date(string="Next Date")
    next_meter = fields.Float(string="At Reading")
    meter_value = fields.Float(related="equipment_id.meter_value", string="Reading Now")
    order_id = fields.Many2one("cafm.order", string="Last Work Order", readonly=True, copy=False, ondelete="set null")
    waiting = fields.Boolean(compute="_compute_waiting", string="Order Still Open")
    done_on = fields.Date(string="Last Done", readonly=True, copy=False)

    @api.depends("equipment_id.building_id", "space_id.building_id")
    def _compute_building_id(self):
        for line in self:
            line.building_id = line.equipment_id.building_id or line.space_id.building_id or line.building_id

    @api.depends("order_id.is_open")
    def _compute_waiting(self):
        for line in self:
            line.waiting = line.order_id.is_open

    @api.depends("plan_id.name", "equipment_id", "space_id", "building_id")
    def _compute_display_name(self):
        for line in self:
            line.display_name = "%s: %s" % (line.plan_id.name, (line.equipment_id or line.space_id or line.building_id).display_name)

    @api.constrains("equipment_id", "space_id", "building_id", "plan_id")
    def _check_place(self):
        for line in self:
            if not line.building_id:
                raise ValidationError(self.env._("Choose equipment, a space or a building for %s.", line.plan_id.name))
            if line.building_id.company_id != line.company_id:
                raise ValidationError(self.env._("%s belongs to another company.", line.building_id.name))
            if (line.equipment_id and line.equipment_id.building_id != line.building_id) or (line.space_id and line.space_id.building_id != line.building_id):
                raise ValidationError(self.env._("%(place)s is not in %(building)s.", place=(line.equipment_id or line.space_id).name, building=line.building_id.name))
            if line.plan_id.by_meter and not line.plan_id.by_date and not line.equipment_id.has_meter:
                raise ValidationError(self.env._("%s goes by meter only. Choose equipment with a meter.", line.plan_id.name))

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.su:
            for vals in vals_list:
                refuse_values(self, vals, {"order_id", "done_on"})
            self = without_defaults(self, {"order_id", "done_on"})
        lines = super().create(vals_list)
        lines._first_values()
        return lines

    def write(self, vals):
        if not self.env.su:
            refuse_values(self, vals, {"order_id", "done_on"})
        return super().write(vals)

    def _first_values(self):
        for line in self:
            plan = line.plan_id
            if plan.by_date and not line.next_date:
                line.next_date = fields.Date.add(fields.Date.context_today(line), **plan._step())
            if plan.by_meter and line.equipment_id.has_meter and not line.next_meter:
                line.next_meter = line.equipment_id.meter_value + plan.every_meter

    # ------------------------------------------------------------------ is it time?
    def _reason(self, today):
        plan = self.plan_id
        if plan.by_date and self.next_date and self.next_date <= fields.Date.add(today, days=plan.lead_days):
            return "date"
        if plan.by_meter and self.equipment_id.has_meter and self.next_meter and self.equipment_id.meter_value >= self.next_meter:
            return "meter"
        return False

    def _make_due(self):
        """One work order for each line that is due. None while the last one is open, and one only if several dates were missed."""
        made = self.env["cafm.order"]
        for line in self:
            if line.order_id.is_open or line.equipment_id.state == "retired" or (line.equipment_id and not line.equipment_id.active) or not line.building_id.active or not line.plan_id.active:
                continue
            today = made._today(line.building_id.site_id)
            reason = line._reason(today)
            if reason:
                made |= line._make_order(today, reason)
        return made

    def _make_order(self, today, reason):
        self.ensure_one()
        plan, item = self.plan_id, self.equipment_id
        site = self.building_id.site_id
        due = max(self.next_date, today) if reason == "date" else today
        order = self.env["cafm.order"].sudo().create({
            "subject": plan.name, "description": plan.instructions, "kind": "planned", "source": "plan", "priority": plan.priority, "site_id": site.id, "building_id": self.building_id.id,
            "equipment_id": item.id, "space_id": self.space_id.id or item.space_id.id, "service_id": plan.service_id.id or item.category_id.service_id.id, "requester": self.env._("Maintenance plan"),
            **({"team_id": plan.team_id.id} if plan.team_id else {}), "plan_line_id": self.id, "complete_by": self.env["cafm.order"]._end_of_day(site, due),
            "check_ids": [(0, 0, {"name": point.name, "sequence": index, "kind": point.kind, "unit": point.unit, "limited": point.limited, "low": point.low, "high": point.high,
                                  "required": point.required}) for index, point in enumerate(plan.checklist_id.point_ids)],
            "part_ids": [(0, 0, {"product_id": part.product_id.id, "quantity": part.quantity}) for part in plan.part_ids]})
        if plan.technician_id:
            order.technician_id = plan.technician_id
        if plan.contractor_id:
            if plan.contractor_id.document_ids._expired(due):
                order.message_post(body=self.env._("%s was not put on this job: some papers have expired.", plan.contractor_id.name), subtype_xmlid="mail.mt_note")
                order._tell_desk(self.env._("Expired papers: %s", plan.contractor_id.name))
            else:
                order.contractor_id = plan.contractor_id
        values = {"order_id": order.id}
        if plan.by_date and plan.basis == "fixed" and self.next_date:
            day, steps = self.next_date, 0
            while day <= due:  # several missed dates make one order; months are counted from the first day, so that the 31st stays the 31st
                steps += 1
                day = fields.Date.add(self.next_date, **{plan.unit: plan.every * steps})
            values["next_date"] = max(day, fields.Date.add(today, **plan._step())) if reason == "meter" else day  # this visit counts for the date too
        self.sudo().write(values)
        return order

    def _order_done(self, order):
        """The visit is over: count the next one from here."""
        for line in self.sudo():
            if line.order_id != order:
                continue
            plan, today, values = line.plan_id, order._today(order.site_id), {}
            if order.state != "cancelled":
                values["done_on"] = today
            if plan.by_date and plan.basis == "done":
                values["next_date"] = fields.Date.add(today, **plan._step())
            if plan.by_meter and line.equipment_id.has_meter:
                values["next_meter"] = line.equipment_id.meter_value + plan.every_meter
            line.write(values)

    def _tell_problem(self):
        """One to-do for each plan, until somebody has dealt with it."""
        plan = self.plan_id.sudo()
        summary = self.env._("No work order could be made for %s", (self.equipment_id or self.space_id or self.building_id).display_name)
        if summary not in plan.activity_ids.mapped("summary"):
            add_todo(plan, [*self.building_id.site_id.manager_id, *plan.team_id.leader_id, *self.env["cafm.document"]._managers()], summary, fields.Date.context_today(plan))

    def _meter_replaced(self, before, after):
        """Keep what was left until the next visit."""
        for line in self:
            if line.next_meter:
                line.next_meter = max(after + line.next_meter - before, 0.01)
