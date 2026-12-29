# -*- coding: utf-8 -*-
from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError

from .cafm_place import MANAGER, count_by, open_orders
from .compat import refuse_values, sql_constraints, use_new_icons, without_defaults


class CafmEquipmentCategory(models.Model):
    _name = "cafm.equipment.category"
    _description = "Equipment category"
    _order = "name"

    name = fields.Char(string="Category", required=True, translate=True)
    service_id = fields.Many2one("cafm.service", string="Kind of Work", help="Suggested for work orders on this equipment.")
    active = fields.Boolean(default=True)


class CafmEquipment(models.Model):
    _name = "cafm.equipment"
    _description = "Equipment"
    _inherit = ["mail.thread", "mail.activity.mixin", "cafm.code"]
    _order = "building_id, code, name"
    _rec_names_search = ["name", "code", "serial"]

    name = fields.Char(string="Equipment", required=True, tracking=True)
    code = fields.Char(string="Number", required=True, copy=False, default="/", help="Leave / for the next number.")
    category_id = fields.Many2one("cafm.equipment.category", index=True)
    company_id = fields.Many2one(related="building_id.company_id", store=True, index=True)
    currency_id = fields.Many2one(related="company_id.currency_id")
    building_id = fields.Many2one("cafm.building", required=True, ondelete="restrict", index=True, tracking=True)
    site_id = fields.Many2one(related="building_id.site_id", store=True, index=True)
    floor_id = fields.Many2one("cafm.floor", domain="[('building_id', '=', building_id)]")
    space_id = fields.Many2one("cafm.space", domain="[('building_id', '=', building_id)]", index=True, tracking=True)
    parent_id = fields.Many2one("cafm.equipment", string="Part of", index=True, domain="[('building_id', '=', building_id), ('id', '!=', id)]")
    child_ids = fields.One2many("cafm.equipment", "parent_id", string="Components")
    state = fields.Selection([("ok", "Working"), ("limited", "Works with Limits"), ("down", "Out of Order"), ("retired", "Retired")], string="Condition", default="ok",
                             required=True, tracking=True, index=True)
    critical = fields.Boolean(help="Requests for critical equipment start with high priority.")
    image = fields.Image(string="Photo", max_width=1280, max_height=1280)
    maker = fields.Char(string="Maker")
    model = fields.Char()
    serial = fields.Char(string="Serial Number")
    supplier_id = fields.Many2one("res.partner", string="Supplier")
    installed_on = fields.Date(string="Installed")
    warranty_until = fields.Date(tracking=True)
    in_warranty = fields.Boolean(compute="_compute_in_warranty", search="_search_in_warranty", string="Under Warranty")
    price = fields.Monetary(string="Purchase Price", groups=MANAGER)
    expected_years = fields.Integer(string="Expected Life (Years)")
    replace_on = fields.Date(compute="_compute_replace_on", store=True, string="Expected Replacement")
    contract_ids = fields.Many2many("cafm.contract", "cafm_contract_equipment_rel", "equipment_id", "contract_id", string="Contracts")
    document_ids = fields.One2many("cafm.document", "equipment_id", string="Papers")
    has_meter = fields.Boolean(string="Has a Meter")
    meter_unit = fields.Char(default="h", help="For example h, km or cycles.")
    meter_ids = fields.One2many("cafm.meter", "equipment_id", string="Readings")
    meter_value = fields.Float(compute="_compute_meter", store=True, string="Last Reading")
    meter_on = fields.Datetime(compute="_compute_meter", store=True, string="Read On")
    plan_line_ids = fields.One2many("cafm.plan.line", "equipment_id", string="Planned Maintenance")
    order_count = fields.Integer(compute="_compute_orders", string="Work Orders")
    open_count = fields.Integer(compute="_compute_orders", string="Open Work Orders")
    breakdown_count = fields.Integer(compute="_compute_orders", string="Breakdowns, 12 Months")
    cost_total = fields.Monetary(compute="_compute_cost_total", string="Cost So Far", groups=MANAGER)
    note = fields.Text(string="Notes")
    active = fields.Boolean(default=True)

    sql_constraints(locals(), ("code_uniq", "UNIQUE(code, company_id)", "Another piece of equipment already has this number."))

    # ------------------------------------------------------------------ computed
    @api.depends("name", "code")
    def _compute_display_name(self):
        for item in self:
            item.display_name = "%s (%s)" % (item.name, item.code) if item.code and item.code != "/" else item.name

    @api.depends("warranty_until")
    def _compute_in_warranty(self):
        today = fields.Date.context_today(self)
        for item in self:
            item.in_warranty = bool(item.warranty_until and item.warranty_until >= today)

    def _search_in_warranty(self, operator, value):
        wanted = (operator in ("=", "in")) == bool(value if not isinstance(value, (list, tuple, set)) else any(value))
        today = fields.Date.context_today(self)
        return [("warranty_until", ">=", today)] if wanted else ["|", ("warranty_until", "=", False), ("warranty_until", "<", today)]

    @api.depends("installed_on", "expected_years")
    def _compute_replace_on(self):
        for item in self:
            item.replace_on = fields.Date.add(item.installed_on, years=item.expected_years) if item.installed_on and item.expected_years > 0 else False

    @api.depends("meter_ids.value", "meter_ids.read_on")
    def _compute_meter(self):
        for item in self:
            last = item.meter_ids.sorted(lambda m: (m.read_on or fields.Datetime.now(), m._origin.id or 0))[-1:]
            item.meter_value, item.meter_on = last.value, last.read_on

    def _compute_orders(self):
        every, still = count_by(self, "cafm.order", "equipment_id"), count_by(self, "cafm.order", "equipment_id", [("is_open", "=", True)])
        year = fields.Datetime.subtract(fields.Datetime.now(), years=1)
        broken = count_by(self, "cafm.order", "equipment_id", [("kind", "=", "breakdown"), ("state", "!=", "cancelled"), ("reported_on", ">=", year)])
        for item in self:
            item.order_count, item.open_count, item.breakdown_count = every.get(item.id, 0), still.get(item.id, 0), broken.get(item.id, 0)

    def _compute_cost_total(self):
        costs = {e.id: cost for e, cost in self.env["cafm.order"]._read_group([("equipment_id", "in", self.ids)], ["equipment_id"], ["cost_total:sum"])}
        for item in self:
            item.cost_total = costs.get(item.id, 0.0)

    # ------------------------------------------------------------------ checks
    @api.onchange("space_id")
    def _onchange_space_id(self):
        if self.space_id.floor_id:
            self.floor_id = self.space_id.floor_id

    @api.onchange("building_id")
    def _onchange_building_id(self):
        if self.space_id.building_id != self.building_id:
            self.space_id = False
        if self.floor_id.building_id != self.building_id:
            self.floor_id = False

    @api.constrains("building_id", "floor_id", "space_id", "parent_id")
    def _check_place(self):
        for item in self:
            for place in (item.floor_id, item.space_id):
                if place and place.building_id != item.building_id:
                    raise ValidationError(self.env._("%(place)s is not in %(building)s.", place=place.name, building=item.building_id.name))
            above, seen = item.parent_id, item
            while above:
                if above in seen:
                    raise ValidationError(self.env._("%s can't be a part of itself.", item.name))
                seen |= above
                above = above.parent_id

    @api.constrains("expected_years")
    def _check_years(self):
        if any(not 0 <= item.expected_years <= 200 for item in self):
            raise ValidationError(self.env._("The expected life is between 0 and 200 years."))

    # ------------------------------------------------------------------ records
    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.su:
            for vals in vals_list:
                refuse_values(self, vals, {"qr_token"})
            self = without_defaults(self, {"qr_token"})
        for vals in vals_list:
            if vals.get("code", "/") in ("/", False, ""):
                company = self.env["cafm.building"].browse(vals.get("building_id")).company_id or self.env.company
                vals["code"] = self.env["ir.sequence"].sudo().with_company(company).next_by_code("cafm.equipment") or "/"
        return super().create(vals_list)

    def write(self, vals):
        if not self.env.su:
            refuse_values(self, vals, {"qr_token"})
        result = super().write(vals)
        if vals.get("has_meter"):
            self.sudo().plan_line_ids._first_values()
        return result

    @api.model
    def _get_view(self, view_id=None, view_type="form", **options):
        arch, view = super()._get_view(view_id, view_type, **options)
        use_new_icons(arch)
        return arch, view

    def _last_reading(self):
        return self.env["cafm.meter"].sudo().search([("equipment_id", "=", self.id)], limit=1) if self.id else self.env["cafm.meter"]

    def action_orders(self):
        return open_orders(self, "equipment_id", self.env._("Work Orders of %s", self.name))


class CafmMeter(models.Model):
    _name = "cafm.meter"
    _description = "Meter reading"
    _order = "read_on desc, id desc"

    equipment_id = fields.Many2one("cafm.equipment", required=True, ondelete="cascade", index=True)
    company_id = fields.Many2one(related="equipment_id.company_id", store=True, index=True)
    read_on = fields.Datetime(required=True, default=fields.Datetime.now)
    value = fields.Float(string="Reading", required=True)
    new_meter = fields.Boolean(help="The meter was replaced or set back. Planned maintenance keeps the amount that was left.")
    user_id = fields.Many2one("res.users", string="Read By", default=lambda self: self.env.user, readonly=True)
    order_id = fields.Many2one("cafm.order", string="Work Order", readonly=True, ondelete="set null", index=True)

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.su:
            for vals in vals_list:
                refuse_values(self, vals, {"user_id", "order_id"})
            self = without_defaults(self, {"user_id", "order_id"})
        readings = self.browse()
        for vals in vals_list:  # one by one: every reading is compared with the one before it
            item = self.env["cafm.equipment"].browse(vals.get("equipment_id")).exists()
            before = item._last_reading()
            reading = super().create([vals])
            if not item.has_meter:
                raise UserError(self.env._("%s has no meter. Switch it on in the equipment first.", item.name))
            if reading.value < 0:
                raise ValidationError(self.env._("A reading can't be negative."))
            if reading.read_on > fields.Datetime.add(fields.Datetime.now(), days=1):
                raise ValidationError(self.env._("A reading can't be in the future."))
            if before and reading.read_on < before.read_on:
                raise ValidationError(self.env._("There is already a later reading of %s.", item.name))
            if before and not reading.new_meter and reading.value < before.value:
                raise ValidationError(self.env._("The last reading of %(name)s was %(value)g. A lower one is possible only with New Meter.", name=item.name, value=before.value))
            if before and reading.new_meter:
                item.sudo().plan_line_ids._meter_replaced(before.value, reading.value)
            readings |= reading
        return readings

    def write(self, vals):
        if self.env.su and set(vals) == {"order_id"}:  # from the page of the technician
            return super().write(vals)
        raise UserError(self.env._("Readings can't be changed. Delete the last one and enter it again."))

    def unlink(self):
        for reading in self:
            if reading != reading.equipment_id._last_reading():
                raise UserError(self.env._("Only the last reading can be deleted, one at a time."))
            if reading.new_meter:
                before = self.sudo().search([("equipment_id", "=", reading.equipment_id.id), ("id", "!=", reading.id)], limit=1)
                reading.equipment_id.sudo().plan_line_ids._meter_replaced(reading.value, before.value)
        return super().unlink()
