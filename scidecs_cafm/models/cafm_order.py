# -*- coding: utf-8 -*-
import secrets
from datetime import datetime, time

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError

from .cafm_place import MANAGER
from .cafm_target import PRIORITIES
from .compat import add_todo, aggregator, check_access, drop_empty_chatter, refuse_values, to_local, to_utc, use_new_icons, without_defaults, zone

COORDINATOR, TECHNICIAN = "scidecs_cafm.group_cafm_coordinator", "scidecs_cafm.group_cafm_technician"
STATES = [("new", "New"), ("assigned", "Assigned"), ("progress", "In Progress"), ("hold", "On Hold"), ("done", "Done"), ("closed", "Closed"), ("cancelled", "Cancelled")]
OPEN = ("new", "assigned", "progress", "hold")

# Set by the buttons only
OWN_STEPS = {"name", "state", "source", "access_token", "responded_on", "started_on", "done_on", "closed_on", "target_id", "respond_by", "complete_by", "plan_line_id", "hold_ids",
             "duplicate_of_id", "follow_up_of_id", "answer", "answered_on", "reopened", "warned_on", "warned_done_on", "cancelled_on", "contract_id", "on_pause", "purchase_ids"}
# What somebody who is not at the desk may give when reporting, and change while working
REPORT_FIELDS = {"site_id", "building_id", "floor_id", "space_id", "equipment_id", "service_id", "subject", "description", "phone", "photo_ids"}
WORK_FIELDS = {"equipment_id", "space_id", "work_done", "cause", "signature", "signed_by", "photo_ids", "check_ids", "part_ids", "time_ids"}
LISTS = ("photo_ids", "check_ids", "part_ids", "time_ids")
RESULTS = [("met", "Met"), ("missed", "Missed")]


class CafmOrder(models.Model):
    _name = "cafm.order"
    _description = "Work order"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "priority desc, complete_by, id desc"
    _rec_names_search = ["name", "subject"]

    name = fields.Char(string="Number", required=True, readonly=True, copy=False, default="/", index=True)
    subject = fields.Char(string="What Is Wrong", required=True, tracking=True)
    description = fields.Text(string="Details")
    state = fields.Selection(STATES, string="Status", default="new", required=True, readonly=True, copy=False, tracking=True, index=True, group_expand="_expand_states")
    is_open = fields.Boolean(compute="_compute_is_open", store=True, index=True)
    kind = fields.Selection(string="Type", selection=[("breakdown", "Breakdown"), ("request", "Request"), ("planned", "Planned"), ("project", "Improvement")], default="breakdown", required=True, tracking=True, index=True)
    source = fields.Selection([("desk", "Desk"), ("staff", "Staff"), ("qr", "QR Page"), ("plan", "Plan")], string="Came From", default="desk", required=True, readonly=True, copy=False)
    priority = fields.Selection(PRIORITIES, default="1", required=True, tracking=True, index=True)
    service_id = fields.Many2one("cafm.service", string="Kind of Work", index=True, tracking=True)

    # Where
    site_id = fields.Many2one("cafm.site", required=True, index=True, ondelete="restrict", tracking=True)
    company_id = fields.Many2one(related="site_id.company_id", store=True, index=True)
    currency_id = fields.Many2one(related="company_id.currency_id")
    building_id = fields.Many2one("cafm.building", index=True, ondelete="restrict", tracking=True, domain="[('site_id', '=', site_id)]")
    floor_id = fields.Many2one("cafm.floor", ondelete="set null", domain="[('building_id', '=', building_id)]")
    space_id = fields.Many2one("cafm.space", index=True, ondelete="restrict", domain="[('building_id', '=', building_id)]")
    equipment_id = fields.Many2one("cafm.equipment", index=True, ondelete="restrict", tracking=True, domain="[('site_id', '=', site_id), ('state', '!=', 'retired')]")
    in_warranty = fields.Boolean(related="equipment_id.in_warranty", string="Under Warranty")
    supplier_id = fields.Many2one(related="equipment_id.supplier_id", string="Supplier")

    # Who asked
    requested_by_id = fields.Many2one("res.users", string="Reported By (User)", index=True, copy=False)
    requester = fields.Char(string="Reported By")
    phone = fields.Char(string="Phone")
    email = fields.Char(groups=TECHNICIAN)

    # Who does it
    team_id = fields.Many2one("cafm.team", index=True, tracking=True, domain="[('company_id', '=', company_id)]")
    technician_id = fields.Many2one("res.users", string="Technician", index=True, tracking=True, domain=[("share", "=", False)])
    helper_ids = fields.Many2many("res.users", "cafm_order_helper_rel", "order_id", "user_id", string="Helpers", domain=[("share", "=", False)])
    contractor_id = fields.Many2one("cafm.contractor", index=True, tracking=True, ondelete="restrict", domain="[('company_id', '=', company_id)]")
    contract_id = fields.Many2one("cafm.contract", string="Under Contract", readonly=True, copy=False, ondelete="set null")
    contract_cover = fields.Selection(related="contract_id.cover", string="Contract Covers")
    worker_ids = fields.Many2many("cafm.worker", string="Crew", domain="[('contractor_id', '=', contractor_id)]")
    visit_on = fields.Datetime(string="Visit Planned For", tracking=True)

    # When
    reported_on = fields.Datetime(string="Reported", required=True, default=fields.Datetime.now, index=True, copy=False)
    target_id = fields.Many2one("cafm.target", readonly=True, copy=False, ondelete="set null")
    respond_by = fields.Datetime(string="Respond By", readonly=True, copy=False)
    complete_by = fields.Datetime(string="Complete By", readonly=True, copy=False, index=True)
    responded_on = fields.Datetime(string="Responded", readonly=True, copy=False)
    started_on = fields.Datetime(string="Started", readonly=True, copy=False)
    done_on = fields.Datetime(string="Done", readonly=True, copy=False, index=True)
    closed_on = fields.Datetime(string="Closed", readonly=True, copy=False)
    response_result = fields.Selection(RESULTS, compute="_compute_results", store=True, string="Response Target")
    completion_result = fields.Selection(RESULTS, compute="_compute_results", store=True, string="Completion Target")
    completion_met = fields.Float(compute="_compute_results", store=True, string="Completed in Time %", **aggregator("avg"))
    on_pause = fields.Boolean(string="Clock Stopped", readonly=True, copy=False)
    late = fields.Boolean(compute="_compute_late", search="_search_late")
    warned_on = fields.Datetime(readonly=True, copy=False)
    warned_done_on = fields.Datetime(readonly=True, copy=False)
    cancelled_on = fields.Datetime(string="Cancelled", readonly=True, copy=False)
    hold_ids = fields.One2many("cafm.hold", "order_id", string="Waiting Times", copy=False)

    # The work
    photo_ids = fields.One2many("cafm.photo", "order_id", string="Photos", copy=False)
    check_ids = fields.One2many("cafm.order.check", "order_id", string="Checklist", copy=False)
    part_ids = fields.One2many("cafm.order.part", "order_id", string="Parts", copy=False)
    time_ids = fields.One2many("cafm.order.time", "order_id", string="Working Time", copy=False)
    hours = fields.Float(compute="_compute_hours", store=True, string="Hours Worked")
    work_done = fields.Text(string="What Was Done", copy=False)
    cause = fields.Char(copy=False)
    signature = fields.Binary(attachment=True, copy=False)
    signed_by = fields.Char(copy=False)
    plan_line_id = fields.Many2one("cafm.plan.line", string="From Plan", readonly=True, copy=False, ondelete="set null", index=True)
    follow_up_of_id = fields.Many2one("cafm.order", string="Follow-up of", readonly=True, copy=False, ondelete="set null", index=True)
    follow_up_ids = fields.One2many("cafm.order", "follow_up_of_id", string="Follow-ups")
    duplicate_of_id = fields.Many2one("cafm.order", string="Same as", readonly=True, copy=False, ondelete="set null", index=True)
    duplicate_ids = fields.One2many("cafm.order", "duplicate_of_id", string="Also Reported in")

    # The requester's page
    access_token = fields.Char(copy=False, readonly=True, index=True, groups=TECHNICIAN)
    page_url = fields.Char(compute="_compute_page_url", string="Page for the Requester", groups=TECHNICIAN)
    answer = fields.Selection([("fixed", "Fixed"), ("not", "Not Fixed")], string="Requester Says", readonly=True, copy=False, tracking=True)
    answered_on = fields.Datetime(readonly=True, copy=False)
    reopened = fields.Integer(string="Times Reopened", readonly=True, copy=False)

    # Money
    purchase_ids = fields.One2many("purchase.order", "cafm_order_id", string="Purchase Orders", groups="purchase.group_purchase_user")
    purchase_count = fields.Integer(compute="_compute_purchase_count", compute_sudo=True)
    cost_labour = fields.Monetary(compute="_compute_costs", store=True, compute_sudo=True, groups=MANAGER, string="Labour")
    cost_parts = fields.Monetary(compute="_compute_costs", store=True, compute_sudo=True, groups=MANAGER, string="Parts Used")
    cost_bought = fields.Monetary(compute="_compute_costs", store=True, compute_sudo=True, groups=MANAGER, string="Contractors and Purchases")
    cost_total = fields.Monetary(compute="_compute_costs", store=True, compute_sudo=True, groups=MANAGER, string="Total Cost")
    can_plan = fields.Boolean(compute="_compute_can_plan")
    my_timer = fields.Boolean(compute="_compute_my_timer")

    # ------------------------------------------------------------------ computed
    @api.model
    def _expand_states(self, states, domain, *_order):
        return list(OPEN) + ["done"]

    @api.depends("name", "subject")
    def _compute_display_name(self):
        for order in self:
            order.display_name = "%s %s" % (order.name, order.subject or "") if order.name != "/" else order.subject

    @api.depends("state")
    def _compute_is_open(self):
        for order in self:
            order.is_open = order.state in OPEN

    @api.depends("respond_by", "responded_on", "complete_by", "done_on", "state")
    def _compute_results(self):
        for order in self:
            alive = order.state != "cancelled"
            order.response_result = alive and order.respond_by and order.responded_on and ("met" if order.responded_on <= order.respond_by else "missed")
            order.completion_result = alive and order.complete_by and order.done_on and ("met" if order.done_on <= order.complete_by else "missed")
            order.completion_met = 100.0 if order.completion_result == "met" else 0.0

    @api.depends("respond_by", "responded_on", "complete_by", "state", "on_pause")
    def _compute_late(self):
        now = fields.Datetime.now()
        for order in self:
            order.late = order.state in OPEN and not order.on_pause and bool(
                (order.respond_by and not order.responded_on and order.respond_by < now) or (order.complete_by and order.complete_by < now))

    def _search_late(self, operator, value):
        wanted = (operator in ("=", "in")) == bool(any(value) if isinstance(value, (list, tuple, set)) else value)
        now = fields.Datetime.now()
        late = ["&", "&", ("is_open", "=", True), ("on_pause", "=", False), "|", "&", ("responded_on", "=", False), ("respond_by", "<", now), ("complete_by", "<", now)]
        return late if wanted else [("id", "not in", self.sudo().search(late).ids)]

    @api.depends("time_ids.hours")
    def _compute_hours(self):
        for order in self:
            order.hours = sum(order.time_ids.mapped("hours"))

    @api.depends("access_token")
    def _compute_page_url(self):
        for order in self:
            order.page_url = "%s/cafm/request/%s" % (order.get_base_url(), order.access_token) if order.access_token else False

    def _compute_purchase_count(self):
        for order in self:
            order.purchase_count = len(order.purchase_ids)

    @api.depends("time_ids.hours", "time_ids.rate", "part_ids.cost", "purchase_ids.state", "purchase_ids.order_line.price_subtotal", "purchase_ids.order_line.product_id",
                 "purchase_ids.currency_id", "purchase_ids.date_order")
    def _compute_costs(self):
        for order in self:
            currency = order.company_id.currency_id
            order.cost_labour = sum(line.hours * line.rate for line in order.time_ids)
            order.cost_parts = sum(order.part_ids.mapped("cost"))
            order.cost_bought = sum(buy.currency_id._convert(buy._cafm_direct_cost(), currency, order.company_id, buy.date_order or fields.Date.today())
                                    for buy in order.purchase_ids if buy.state in ("purchase", "done"))
            order.cost_total = order.cost_labour + order.cost_parts + order.cost_bought

    @api.depends("state")  # without a field here Odoo 18 leaves it empty on a new form
    @api.depends_context("uid")
    def _compute_can_plan(self):
        self.can_plan = self.env.user.has_group(COORDINATOR)

    @api.depends_context("uid")
    def _compute_my_timer(self):
        running = self.env["cafm.order.time"].sudo().search([("order_id", "in", self.ids), ("user_id", "=", self.env.uid), ("end", "=", False)]).order_id
        for order in self:
            order.my_timer = order._origin in running

    # ------------------------------------------------------------------ the form fills in what it knows
    @api.onchange("equipment_id")
    def _onchange_equipment_id(self):
        item = self.equipment_id
        if item:
            self.site_id, self.building_id, self.floor_id = item.site_id, item.building_id, item.floor_id
            self.space_id = item.space_id or self.space_id
            self.service_id = self.service_id or item.category_id.service_id
            self._onchange_service_id()

    @api.onchange("space_id")
    def _onchange_space_id(self):
        if self.space_id:
            self.site_id, self.building_id, self.floor_id = self.space_id.site_id, self.space_id.building_id, self.space_id.floor_id

    @api.onchange("building_id")
    def _onchange_building_id(self):
        if self.building_id:
            self.site_id = self.building_id.site_id
        for name in ("floor_id", "space_id", "equipment_id"):
            if self[name] and self[name].building_id != self.building_id:
                self[name] = False

    @api.onchange("site_id")
    def _onchange_site_id(self):
        if self.building_id and self.building_id.site_id != self.site_id:
            self.building_id = False

    @api.onchange("service_id")
    def _onchange_service_id(self):
        if (self.service_id or self.equipment_id) and self.env.user.has_group(COORDINATOR):
            self.team_id = self.service_id.with_company(self.company_id or self.env.company).team_id or self.team_id
            self.priority = self._usual_priority(self.service_id, self.equipment_id)

    @api.onchange("contractor_id")
    def _onchange_contractor_id(self):
        if self.env.user.has_group(TECHNICIAN):  # others don't see the crew
            self.worker_ids = self.worker_ids.filtered(lambda worker: worker.contractor_id == self.contractor_id)

    @api.constrains("site_id", "building_id", "floor_id", "space_id", "equipment_id")
    def _check_place(self):
        for order in self:
            if order.building_id and order.building_id.site_id != order.site_id:
                raise ValidationError(self.env._("%(place)s is not in %(building)s.", place=order.building_id.name, building=order.site_id.name))
            for place in (order.floor_id, order.space_id, order.equipment_id):
                if place and place.building_id != order.building_id:
                    raise ValidationError(self.env._("%(place)s is not in %(building)s.", place=place.name, building=order.building_id.name or order.site_id.name))

    @api.constrains("company_id", "team_id", "contractor_id", "worker_ids")
    def _check_people(self):
        for order in self:
            for record in (order.team_id, order.contractor_id):
                if record and record.company_id != order.company_id:
                    raise ValidationError(self.env._("%s belongs to another company.", record.display_name))
            if order.worker_ids.filtered(lambda worker: worker.contractor_id != order.contractor_id):
                raise ValidationError(self.env._("The crew must belong to the chosen contractor."))

    @api.constrains("reported_on")
    def _check_reported(self):
        for order in self:
            if order.reported_on > fields.Datetime.add(fields.Datetime.now(), days=1):
                raise ValidationError(self.env._("A work order can't be reported in the future."))

    # ------------------------------------------------------------------ records
    @api.model
    def _usual_priority(self, service, equipment):
        priority = service.priority or "1"
        return max(priority, "2") if equipment.critical else priority

    @api.model
    def _complete_values(self, vals):
        """Work out the place, the team and the priority from what was given."""
        env = self.sudo().env
        item, space = env["cafm.equipment"].browse(vals.get("equipment_id")).exists(), env["cafm.space"].browse(vals.get("space_id")).exists()
        if item:
            vals.setdefault("building_id", item.building_id.id)
            vals.setdefault("floor_id", item.floor_id.id)
            space = space or item.space_id
            vals["space_id"] = space.id
        if space:
            vals.setdefault("building_id", space.building_id.id)
            vals["floor_id"] = vals.get("floor_id") or space.floor_id.id
        building = env["cafm.building"].browse(vals.get("building_id")).exists()
        if building:
            vals.setdefault("site_id", building.site_id.id)
        site = env["cafm.site"].browse(vals.get("site_id")).exists()
        if not site:
            raise UserError(self.env._("Say where the problem is: choose a site, a building, a space or a piece of equipment."))
        service = env["cafm.service"].browse(vals.get("service_id") or item.category_id.service_id.id).exists()
        vals["service_id"] = service.id
        if not vals.get("priority"):
            vals["priority"] = self._usual_priority(service, item)
        if "team_id" not in vals:
            team = service.with_company(site.company_id).team_id
            vals["team_id"] = team.id if team.company_id == site.company_id else False
        return vals

    @api.model_create_multi
    def create(self, vals_list):
        desk = self.env.su or self.env.user.has_group(COORDINATOR)
        vals_list = [dict(vals) for vals in vals_list]
        if not self.env.su:
            for vals in vals_list:
                drop_empty_chatter(vals)
                refuse_values(self, vals, OWN_STEPS)
                strange = set() if desk else set(vals) - REPORT_FIELDS - {"requested_by_id", "requester"}
                if strange or (not desk and vals.get("requested_by_id", self.env.uid) != self.env.uid):
                    raise AccessError(self.env._("Only a coordinator can fill in: %s.", ", ".join(sorted(strange or {"requested_by_id"}))))
            self = without_defaults(self, OWN_STEPS if desk else set(self._fields) - REPORT_FIELDS)
        lists = []
        for vals in vals_list:
            lists.append({name: vals.pop(name) for name in LISTS if name in vals})
            if not self.env.su:
                for name in REPORT_FIELDS | {"priority", "team_id"} if desk else REPORT_FIELDS:
                    if "default_" + name in self.env.context and name not in vals and name not in LISTS:
                        vals[name] = self.env.context["default_" + name]
                vals["requested_by_id"] = vals.get("requested_by_id") or (False if vals.get("requester") and desk else self.env.uid)
                vals["source"] = "desk" if desk else "staff"
                if not vals.get("requester") and vals["requested_by_id"]:
                    vals["requester"] = self.env["res.users"].sudo().browse(vals["requested_by_id"]).name
            self._complete_values(vals)
            vals["access_token"] = secrets.token_urlsafe(24)
            if vals.get("name", "/") == "/":
                company = self.env["cafm.site"].sudo().browse(vals["site_id"]).company_id
                vals["name"] = self.env["ir.sequence"].sudo().with_company(company).next_by_code("cafm.order") or "/"
        # Made with full rights, because it fills in fields the person can't see. Then the person's own rights decide whether it may stay.
        orders = super(CafmOrder, self.sudo()).create(vals_list).sudo(self.env.su)
        if not self.env.su:
            check_access(orders, "create")
            for order in orders:
                for place in (order.building_id, order.space_id, order.equipment_id):
                    check_access(place, "read")
        for order, values in zip(orders, lists):
            for command in [] if desk else values.pop("photo_ids", []):
                if command[0] == 0:
                    self.env["cafm.photo"].sudo().create({"order_id": order.id, "image": command[2].get("image"), "note": command[2].get("note")})
            if values:
                order.write(values)
            if order.contractor_id:
                order._contractor_chosen()
            order.sudo()._set_targets()
            order.sudo()._follow_assignment()
        return orders

    def write(self, vals):
        if not self.env.su:
            refuse_values(self, vals, OWN_STEPS)
            if not self.env.user.has_group(COORDINATOR):
                strange = {name for name in vals if name not in WORK_FIELDS and not name.startswith(("message_", "activity_"))}
                if strange:
                    raise AccessError(self.env._("Only a coordinator can change: %s.", ", ".join(sorted(self._fields[name].string if name in self._fields else name for name in strange))))
            for order in self:
                if order.state in ("closed", "cancelled") and {name for name in vals if not name.startswith(("message_", "activity_"))}:
                    raise UserError(self.env._("%s is closed. Open it again to change it.", order.name))
                if order.state == "done" and {"signature", "signed_by"} & set(vals):
                    raise UserError(self.env._("%s is done. Open it again to sign it once more.", order.name))
        result = super().write(vals)
        if {"contractor_id", "worker_ids", "visit_on"} & set(vals):
            for order in self.filtered("contractor_id"):
                order._contractor_chosen()
        if "contractor_id" in vals and not vals["contractor_id"]:
            self.sudo().filtered("contract_id").contract_id = False
        if {"priority", "service_id", "site_id", "reported_on"} & set(vals):
            self.sudo()._set_targets()
        if vals.get("team_id"):
            self.sudo().time_ids.filtered(lambda line: not line.rate)._set_rate()
        if {"technician_id", "contractor_id"} & set(vals):
            self.sudo()._follow_assignment()
        return result

    def unlink(self):
        for order in self.sudo():
            if order.part_ids.filtered("used") or order.time_ids or order.purchase_ids:
                raise UserError(self.env._("%s has parts, working time or purchases. Cancel it instead.", order.name))
        return super().unlink()

    @api.model
    def _get_view(self, view_id=None, view_type="form", **options):
        arch, view = super()._get_view(view_id, view_type, **options)
        use_new_icons(arch)
        return arch, view

    # ------------------------------------------------------------------ targets
    def _set_targets(self):
        """Both times are counted from the report. Time on hold with a stopped clock is added, for the response as long as nobody had come."""
        for order in self:
            if order.source == "plan":  # those have a planned date, see _wait_planned
                continue
            target = self.env["cafm.target"]._find(order.site_id, order.service_id, order.priority)
            stops = order.hold_ids.filtered(lambda hold: hold.stops_clock and hold.end)
            values = {"target_id": target.id, "respond_by": False, "complete_by": False}
            if target.response_hours:
                values["respond_by"] = target._after(order.site_id, order.reported_on, target.response_hours + sum(
                    target._between(order.site_id, hold.start, hold.end) for hold in stops if not order.responded_on or hold.start < order.responded_on))
            if target.completion_hours:
                waited = sum(target._between(order.site_id, hold.start, hold.end) for hold in stops)
                values["complete_by"] = target._after(order.site_id, order.reported_on, target.completion_hours + waited)
            if any(order[name] != value for name, value in values.items() if name != "target_id"):
                values.update({"warned_on": False, "warned_done_on": False})
            order.write(values)

    def _wait_planned(self, since):
        """A planned visit has a date and no target. Time that doesn't count moves this date."""
        for order in self:
            if order.source == "plan" and order.complete_by and since:
                moved = order.complete_by + (fields.Datetime.now() - since)
                order.write({"complete_by": self._end_of_day(order.site_id, to_local(moved, order.site_id.tz).date()), "warned_on": False, "warned_done_on": False})

    def _follow_assignment(self):
        """New and Assigned follow the people on the order."""
        now = fields.Datetime.now()
        for order in self:
            who = order.technician_id or order.contractor_id
            if order.state == "new" and who:
                order.state = "assigned"
            elif order.state == "assigned" and not who:
                order.state = "new"
            if who and not order.responded_on and order.target_id.response_by == "assigned":
                order.responded_on = now
            if order.technician_id and order.state in OPEN and order.technician_id not in order.message_partner_ids.user_ids:
                order.message_subscribe(partner_ids=order.technician_id.partner_id.ids)

    def _contractor_chosen(self):
        """Nobody comes with expired papers, unless a manager says so. That is written down."""
        self.ensure_one()
        order = self.sudo()
        day = self._today(order.site_id)
        if order.visit_on:
            day = max(day, to_local(order.visit_on, order.site_id.tz).date())
        order.contract_id = self.env["cafm.contract"].sudo()._for_order(order.contractor_id, order.site_id, order.service_id, order.equipment_id, day)
        papers = (order.contractor_id.document_ids | order.worker_ids.document_ids)._expired(day)
        if not papers:
            return
        names = ", ".join("%s (%s)" % (paper.name, paper.owner) for paper in papers)
        if not self.env.su and not self.env.user.has_group(MANAGER):
            raise UserError(self.env._("These papers are not valid on the day of the work: %s. Only a manager can still give the job.", names))
        order.message_post(body=self.env._("%(user)s gave the job although these papers are not valid on the day of the work: %(papers)s", user=self.env.user.name, papers=names), subtype_xmlid="mail.mt_note")

    # ------------------------------------------------------------------ steps
    def _step(self, **vals):
        """Statuses change only here, after the checks of the button that was pressed."""
        check_access(self, "write")
        self.sudo().write(vals)

    def _check_desk(self):
        if not self.env.su and not self.env.user.has_group(COORDINATOR):
            raise AccessError(self.env._("Only a coordinator can do this."))

    def _check_state(self, *states):
        for order in self:
            if order.state not in states:
                raise UserError(self.env._("%(order)s is %(state)s: this step is not possible now.", order=order.name,
                                           state=dict(self._fields["state"]._description_selection(self.env))[order.state]))

    def action_take(self):
        """A technician takes a job of the team that nobody has yet."""
        for order in self:
            order._check_state("new", "assigned")
            if order.technician_id and order.technician_id != self.env.user:
                raise UserError(self.env._("%s already has this job.", order.technician_id.name))
            order._step(technician_id=self.env.uid)
        return True

    def action_start(self):
        """Work begins, goes on after waiting, or a second person joins. The clock of this person starts."""
        now = fields.Datetime.now()
        for order in self:
            order._check_state(*OPEN)
            check_access(order, "write")
            if order.state == "hold":
                order.action_resume()
            if not order.technician_id and not order.contractor_id:
                order._step(technician_id=self.env.uid)
            elif not order.contractor_id and self.env.user not in (order.technician_id | order.helper_ids):
                order._step(helper_ids=[(4, self.env.uid)])
            order._step(state="progress", started_on=order.started_on or now, responded_on=order.responded_on or now)
            if not order.contractor_id or self.env.user in (order.technician_id | order.helper_ids):
                self.env["cafm.order.time"]._start(order)
        return True

    def action_stop(self):
        """Stop the clock of this person. The work order stays in progress."""
        for order in self:
            check_access(order, "write")
            order.sudo().time_ids.filtered(lambda line: not line.end and line.user_id == self.env.user)._stop()
        return True

    def action_ask_hold(self):
        self.ensure_one()
        self._check_state("new", "assigned", "progress")
        return {"type": "ir.actions.act_window", "name": self.env._("Put on Hold"), "res_model": "cafm.hold.ask", "view_mode": "form", "views": [(False, "form")],
                "target": "new", "context": {"default_order_id": self.id}}

    def _hold(self, reason, note=False):
        self.ensure_one()
        self._check_state("new", "assigned", "progress")
        check_access(self, "write")
        order = self.sudo()
        order.time_ids.filtered(lambda line: not line.end)._stop()
        self.env["cafm.hold"].sudo().create({"order_id": order.id, "name": reason.name, "stops_clock": reason.stops_clock, "note": note, "start": fields.Datetime.now()})
        self._step(state="hold", on_pause=reason.stops_clock)
        order.message_post(body=self.env._("On hold: %s", " - ".join(filter(None, (reason.name, note)))), subtype_xmlid="mail.mt_note")

    def action_resume(self):
        for order in self:
            order._check_state("hold")
            check_access(order, "write")
            waited = order.sudo().hold_ids.filtered(lambda hold: not hold.end)
            waited.end = fields.Datetime.now()
            order.sudo()._wait_planned(waited.filtered("stops_clock")[:1].start)
            order._step(state="progress" if order.started_on else "assigned" if order.technician_id or order.contractor_id else "new", on_pause=False)
            order.sudo()._set_targets()
        return True

    def action_done(self):
        now = fields.Datetime.now()
        for order in self:
            order._check_state("assigned", "progress")
            check_access(order, "write")
            missing = order.sudo().check_ids.filtered(lambda check: check.required and check.state == "open")
            if missing:
                raise UserError(self.env._("These points of the checklist are still open: %s.", ", ".join(missing[:5].mapped("name"))))
            order.sudo().time_ids.filtered(lambda line: not line.end)._stop()
            order._step(state="done", done_on=now, started_on=order.started_on or now, responded_on=order.responded_on or now, answer=False, answered_on=False)
            order.sudo().plan_line_id._order_done(order.sudo())
            (order | order.duplicate_ids).sudo()._mail_requester("done")
        return True

    def action_close(self):
        self._check_desk()
        self._check_state("done")
        self._step(state="closed", closed_on=fields.Datetime.now())
        return True

    def action_reopen(self):
        self._check_desk()
        self._check_state("done", "closed", "cancelled")
        self._reopen()
        return True

    def _reopen(self):
        """Work goes on. The time in which everybody thought it was finished doesn't count."""
        now = fields.Datetime.now()
        for order in self.sudo():
            since = order.done_on or order.cancelled_on
            if since:
                self.env["cafm.hold"].sudo().create({"order_id": order.id, "name": self.env._("Reported as done") if order.done_on else self.env._("Cancelled"), "stops_clock": True, "start": since, "end": now})
            order.write({"state": "assigned" if order.technician_id or order.contractor_id else "new", "done_on": False, "closed_on": False, "cancelled_on": False, "duplicate_of_id": False,
                         "reopened": order.reopened + (1 if order.done_on else 0), "warned_on": False, "warned_done_on": False})
            order._set_targets()
            order._wait_planned(since)

    def action_cancel(self):
        self._check_desk()
        for order in self:
            order._check_state(*OPEN)
            if order.part_ids.filtered("used"):
                raise UserError(self.env._("Give the used parts of %s back first.", order.name))
            order.sudo().time_ids.filtered(lambda line: not line.end)._stop()
            order.sudo().hold_ids.filtered(lambda hold: not hold.end).end = fields.Datetime.now()
            order._step(state="cancelled", on_pause=False, cancelled_on=fields.Datetime.now())
            order.sudo().plan_line_id._order_done(order.sudo())
        return True

    def action_ask_join(self):
        self.ensure_one()
        self._check_desk()
        self._check_state("new", "assigned")
        return {"type": "ir.actions.act_window", "name": self.env._("Same Problem as Another Order"), "res_model": "cafm.join", "view_mode": "form", "views": [(False, "form")],
                "target": "new", "context": {"default_order_id": self.id}}

    def _join(self, other):
        """Reported twice: this one is cancelled, and its page shows how the other one gets on."""
        self.ensure_one()
        self._check_desk()
        self._check_state("new", "assigned")
        check_access(other, "write")
        if other == self or other.duplicate_of_id or other.company_id != self.company_id or not other.is_open:
            raise UserError(self.env._("Choose another open work order that is not joined itself."))
        self.duplicate_ids.sudo().write({"duplicate_of_id": other.id})
        self.action_cancel()
        self._step(duplicate_of_id=other.id)
        other.message_post(body=self.env._("Also reported in %(order)s by %(who)s.", order=self.name, who=self.requester or "-"), subtype_xmlid="mail.mt_note")

    def action_follow_up(self):
        """More to do than fits here: a new order for the same place."""
        self.ensure_one()
        check_access(self, "write")
        failed = self.check_ids.filtered(lambda check: check.state == "bad")
        subject = self.env._("Follow-up: %s", ", ".join(failed[:3].mapped("name")) or self.subject)
        new = self.sudo().create({
            "subject": subject, "description": "\n".join("%s: %s" % (check.name, check._shown()) for check in failed) or False, "kind": "breakdown" if failed else "request",
            "site_id": self.site_id.id, "building_id": self.building_id.id, "floor_id": self.floor_id.id, "space_id": self.space_id.id, "equipment_id": self.equipment_id.id,
            "service_id": self.service_id.id, "team_id": self.team_id.id, "requested_by_id": self.env.uid, "requester": self.env.user.name, "source": "staff", "follow_up_of_id": self.id})
        return {"type": "ir.actions.act_window", "res_model": "cafm.order", "res_id": new.id, "view_mode": "form", "views": [(False, "form")]}

    def action_all_good(self):
        """The rest of the checklist is fine."""
        self.check_ids.filtered(lambda check: check.kind == "tick" and not check.result).write({"result": "good"})
        return True

    def action_open_purchases(self):
        self.ensure_one()
        return {"type": "ir.actions.act_window", "name": self.env._("Purchase Orders"), "res_model": "purchase.order", "view_mode": "list,form",
                "views": [(False, "list"), (False, "form")], "domain": [("cafm_order_id", "=", self.id)], "context": {"create": False}}

    def action_buy(self):
        self.ensure_one()
        self._check_state(*OPEN)
        return {"type": "ir.actions.act_window", "name": self.env._("Buy for This Work Order"), "res_model": "cafm.buy", "view_mode": "form", "views": [(False, "form")],
                "target": "new", "context": {"default_order_id": self.id}}

    def action_phone_page(self):
        self.ensure_one()
        return {"type": "ir.actions.act_url", "url": "/cafm/my/%s" % self.id, "target": "new"}

    # ------------------------------------------------------------------ the requester
    def _requester_answers(self, fixed):
        """From the page of the request."""
        self.ensure_one()
        order = self.sudo()
        if order.state not in ("done", "closed") or order.answer == "fixed":
            return False
        if not fixed and not order._can_say_not_fixed():
            return False
        if fixed:
            order.write({"answer": "fixed", "answered_on": fields.Datetime.now()})
        else:
            order._reopen()
            order.write({"answer": "not", "answered_on": fields.Datetime.now()})
            order.message_post(body=self.env._("The requester says that it is not fixed. The work order is open again."), subtype_xmlid="mail.mt_note")
            order._tell_desk(self.env._("Not fixed: %s", order.subject))
        return True

    def _can_say_not_fixed(self):
        days = self.site_id.reopen_days
        return bool(days and self.done_on and fields.Datetime.now() <= fields.Datetime.add(self.done_on, days=days))

    def _tell_desk(self, summary):
        for order in self.sudo():
            people = [*order.site_id.manager_id, *order.team_id.leader_id, *self.env["cafm.document"]._managers()]
            add_todo(order, people, summary, fields.Date.context_today(order))

    def _mail_requester(self, what):
        """A private mail, not through the message log, so that the link stays with the requester. It holds nothing the requester typed."""
        for order in self.sudo():
            address = order.email or (order.requested_by_id.email if order.source == "staff" else False)
            if not address or not order.site_id.email_updates:
                continue
            order = order.with_context(lang=order.company_id.partner_id.lang or self.env.lang)
            env = order.env
            subject = env._("%s: we have received your request", order.name) if what == "new" else env._("%s: the work is done", order.name)
            text = (env._("We have received your request for %s.", order._place_name()) if what == "new"
                    else env._("The work for %s is reported as done.", order._place_name()) if order.duplicate_of_id
                    else env._("The work for %s is reported as done. Please tell us on the page if it is not fixed.", order._place_name()))
            body = env["ir.qweb"]._render("scidecs_cafm.requester_mail", {"order": order, "text": text, "button": env._("See the request")})
            env["mail.mail"].create({"subject": subject, "email_to": address, "email_from": order.company_id.email_formatted or env.user.email_formatted,
                                     "body_html": body, "auto_delete": True})

    def _place_name(self):
        self.ensure_one()
        return ", ".join(filter(None, (self.equipment_id.name, self.space_id.display_name if self.space_id else False, self.building_id.name or self.site_id.name)))

    # ------------------------------------------------------------------ every hour and every day
    @api.model
    def _cron_late(self):
        """Tell the desk once for each target that is missed."""
        now = fields.Datetime.now()
        for order in self.search([("late", "=", True), "|", ("warned_on", "=", False), "&", ("warned_done_on", "=", False), ("complete_by", "<", now)]):
            overdue = bool(order.complete_by and order.complete_by < now)
            if order.warned_on and not overdue:
                continue
            order._tell_desk(self.env._("Not completed in time: %s", order.subject) if overdue else self.env._("Nobody has started in time: %s", order.subject))
            order.write({"warned_on": order.warned_on or now, "warned_done_on": now if overdue else False})

    @api.model
    def _cron_close(self):
        """Done work is closed when the requester can no longer say that it is not fixed."""
        now = fields.Datetime.now()
        for order in self.search([("state", "=", "done")]):
            if order.done_on and now > fields.Datetime.add(order.done_on, days=max(order.site_id.reopen_days, 1)):
                order.write({"state": "closed", "closed_on": now})

    # ------------------------------------------------------------------ dates of the site
    @api.model
    def _clock_time(self, site, day, clock):
        """``clock`` on ``day`` at the site, as Odoo stores it."""
        tz, local = zone(site.tz), datetime.combine(day, clock)
        return to_utc(tz.localize(local) if hasattr(tz, "localize") else local.replace(tzinfo=tz))

    @api.model
    def _today(self, site):
        """The date at the site, which can differ from the date of the server."""
        return fields.Date.context_today(self.with_context(tz=str(zone(site.tz))))

    def _start_of_day(self, site, day):
        return self._clock_time(site, day, time(0, 0))

    def _end_of_day(self, site, day):
        return self._clock_time(site, day, time(23, 59, 59))

    def _local(self, moment):
        """For the web pages: a time on the clock of the site."""
        return to_local(moment, self.site_id.tz).strftime("%d %b %Y, %H:%M") if moment else ""
