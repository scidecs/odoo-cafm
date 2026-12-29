# -*- coding: utf-8 -*-
from odoo import api, fields, models
from odoo.exceptions import ValidationError

from .compat import refuse_values, sql_constraints, use_new_icons, without_defaults
from .cafm_target import timezones

MANAGER = "scidecs_cafm.group_cafm_manager"


def open_orders(records, field, name):
    """The work orders of a place or a machine, from its form."""
    records.ensure_one()
    action = records.env["ir.actions.act_window"]._for_xml_id("scidecs_cafm.action_cafm_order")
    return dict(action, name=name, domain=[(field, "=", records.id)], context={"default_" + field: records.id})


def count_by(records, model, field, domain=()):
    groups = records.env[model]._read_group([(field, "in", records.ids), *domain], [field], ["__count"])
    return {record.id: count for record, count in groups}


class CafmSite(models.Model):
    _name = "cafm.site"
    _description = "Site"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "code, name"
    _rec_names_search = ["name", "code"]

    name = fields.Char(string="Site", required=True, tracking=True)
    code = fields.Char(required=True, tracking=True, help="Short code, for example HQ.")
    company_id = fields.Many2one("res.company", required=True, default=lambda self: self.env.company, index=True)
    active = fields.Boolean(default=True)
    street = fields.Char()
    city = fields.Char()
    phone = fields.Char(string="Emergency Phone", help="Shown on the request page, for things that can't wait.")
    manager_id = fields.Many2one("res.users", string="Site Manager", tracking=True, domain=[("share", "=", False)],
                                 help="Gets the reminders for papers and contracts, and the to-do when a target is missed.")
    calendar_id = fields.Many2one("resource.calendar", string="Working Hours", required=True, default=lambda self: self.env.company.resource_calendar_id,
                                  domain="['|', ('company_id', '=', False), ('company_id', '=', company_id)]",
                                  help="Targets count these hours. Public holidays entered there are left out.")
    tz = fields.Selection(timezones, string="Time Zone", required=True, default=lambda self: self.env.user.tz or self.env.company.partner_id.tz or "UTC")
    location_id = fields.Many2one("stock.location", string="Store for Parts", domain="[('usage', '=', 'internal'), ('company_id', 'in', (False, company_id))]",
                                  help="Parts for work orders leave this place. Empty: the stock of the first warehouse.")
    email_updates = fields.Boolean(string="Email the Requester", default=True, help="When a request arrives and when the work is done, if an email address was given.")
    reopen_days = fields.Integer(string="Days for \"Not Fixed\"", default=7, help="So long after the work is done the requester can say on the page that it is not fixed.")
    public_requests = fields.Boolean(string="Requests by QR Code", default=True, help="Without this, the codes work only for signed-in staff.")
    note = fields.Text(string="Notes")
    building_ids = fields.One2many("cafm.building", "site_id", string="Buildings")
    building_count = fields.Integer(compute="_compute_counts")
    order_count = fields.Integer(compute="_compute_counts", string="Open Work Orders")

    sql_constraints(locals(), ("code_uniq", "UNIQUE(code, company_id)", "Another site already has this code."))

    def _compute_counts(self):
        buildings, orders = count_by(self, "cafm.building", "site_id"), count_by(self, "cafm.order", "site_id", [("is_open", "=", True)])
        for site in self:
            site.building_count, site.order_count = buildings.get(site.id, 0), orders.get(site.id, 0)

    @api.constrains("reopen_days")
    def _check_days(self):
        if any(site.reopen_days < 0 for site in self):
            raise ValidationError(self.env._("The number of days can't be negative."))

    def write(self, vals):
        moving = self.filtered(lambda site: site.company_id.id != vals["company_id"]) if "company_id" in vals else self.browse()
        for site in moving:
            if self.env["cafm.order"].sudo().search_count([("site_id", "=", site.id)], limit=1):
                raise ValidationError(self.env._("%s has work orders. Its company can't be changed.", site.name))
        return super().write(vals)

    @api.model
    def _get_view(self, view_id=None, view_type="form", **options):
        arch, view = super()._get_view(view_id, view_type, **options)
        use_new_icons(arch)
        return arch, view

    def action_orders(self):
        return open_orders(self, "site_id", self.env._("Work Orders of %s", self.name))


class CafmBuilding(models.Model):
    _name = "cafm.building"
    _description = "Building"
    _inherit = ["mail.thread", "mail.activity.mixin", "cafm.code"]
    _order = "site_id, code"
    _rec_names_search = ["name", "code"]

    name = fields.Char(string="Building", required=True)
    code = fields.Char(required=True)
    site_id = fields.Many2one("cafm.site", required=True, ondelete="restrict", index=True)
    company_id = fields.Many2one(related="site_id.company_id", store=True, index=True)
    currency_id = fields.Many2one(related="company_id.currency_id")
    active = fields.Boolean(default=True)
    usage = fields.Selection([("office", "Offices"), ("shop", "Shops"), ("home", "Homes"), ("mixed", "Mixed Use"), ("hotel", "Hotel"), ("school", "School"),
                              ("health", "Health"), ("industry", "Industry"), ("other", "Other")], default="office")
    area = fields.Float(string="Area (m²)")
    year_built = fields.Char(string="Built In")
    note = fields.Text(string="Notes")
    floor_ids = fields.One2many("cafm.floor", "building_id", string="Floors")
    space_ids = fields.One2many("cafm.space", "building_id", string="Spaces")
    document_ids = fields.One2many("cafm.document", "building_id", string="Papers")
    space_count = fields.Integer(compute="_compute_counts")
    equipment_count = fields.Integer(compute="_compute_counts")
    order_count = fields.Integer(compute="_compute_counts", string="Open Work Orders")
    cost_year = fields.Monetary(compute="_compute_cost_year", string="Cost, 12 Months", groups=MANAGER)

    sql_constraints(locals(), ("code_uniq", "UNIQUE(code, site_id)", "Another building of this site already has this code."))

    def _compute_counts(self):
        spaces, machines = count_by(self, "cafm.space", "building_id"), count_by(self, "cafm.equipment", "building_id")
        orders = count_by(self, "cafm.order", "building_id", [("is_open", "=", True)])
        for building in self:
            building.space_count, building.equipment_count = spaces.get(building.id, 0), machines.get(building.id, 0)
            building.order_count = orders.get(building.id, 0)

    def _compute_cost_year(self):
        since = fields.Datetime.subtract(fields.Datetime.now(), years=1)
        costs = {b.id: cost for b, cost in self.env["cafm.order"]._read_group(
            [("building_id", "in", self.ids), ("reported_on", ">=", since)], ["building_id"], ["cost_total:sum"])}
        for building in self:
            building.cost_year = costs.get(building.id, 0.0)

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.su:
            for vals in vals_list:
                refuse_values(self, vals, {"qr_token"})
            self = without_defaults(self, {"qr_token"})
        return super().create(vals_list)

    def write(self, vals):
        if not self.env.su:
            refuse_values(self, vals, {"qr_token"})
        if "site_id" in vals and self.env["cafm.order"].sudo().search_count([("building_id", "in", self.ids), ("site_id", "!=", vals["site_id"])], limit=1):
            raise ValidationError(self.env._("A building with work orders can't move to another site."))
        return super().write(vals)

    @api.model
    def _get_view(self, view_id=None, view_type="form", **options):
        arch, view = super()._get_view(view_id, view_type, **options)
        use_new_icons(arch)
        return arch, view

    def action_orders(self):
        return open_orders(self, "building_id", self.env._("Work Orders of %s", self.name))

    def _children_action(self, action):
        self.ensure_one()
        return dict(self.env["ir.actions.act_window"]._for_xml_id("scidecs_cafm." + action), domain=[("building_id", "=", self.id)],
                    context={"default_building_id": self.id})

    def action_spaces(self):
        return self._children_action("action_cafm_space")

    def action_equipment(self):
        return self._children_action("action_cafm_equipment")


class CafmFloor(models.Model):
    _name = "cafm.floor"
    _description = "Floor"
    _order = "building_id, level"

    name = fields.Char(string="Floor", required=True)
    level = fields.Integer(help="0 is the ground floor, basements are below zero.")
    building_id = fields.Many2one("cafm.building", required=True, ondelete="cascade", index=True)
    company_id = fields.Many2one(related="building_id.company_id", store=True, index=True)
    space_ids = fields.One2many("cafm.space", "floor_id", string="Spaces")


class CafmSpaceType(models.Model):
    _name = "cafm.space.type"
    _description = "Space type"
    _order = "name"

    name = fields.Char(required=True, translate=True)
    active = fields.Boolean(default=True)


class CafmSpace(models.Model):
    _name = "cafm.space"
    _description = "Space"
    _inherit = ["mail.thread", "mail.activity.mixin", "cafm.code"]
    _order = "building_id, code"
    _rec_names_search = ["name", "code"]

    name = fields.Char(string="Space", required=True, help="For example Meeting Room 2 or Apartment 12.")
    code = fields.Char(required=True)
    building_id = fields.Many2one("cafm.building", required=True, ondelete="restrict", index=True)
    site_id = fields.Many2one(related="building_id.site_id", store=True, index=True)
    company_id = fields.Many2one(related="building_id.company_id", store=True, index=True)
    floor_id = fields.Many2one("cafm.floor", domain="[('building_id', '=', building_id)]", index=True)
    type_id = fields.Many2one("cafm.space.type", string="Type")
    state = fields.Selection([("used", "In Use"), ("empty", "Empty"), ("closed", "Closed")], string="Status", default="used", required=True)
    area = fields.Float(string="Area (m²)")
    seats = fields.Integer()
    contact_id = fields.Many2one("res.partner", string="Used By", help="Person, department or company that uses the space.")
    active = fields.Boolean(default=True)
    note = fields.Text(string="Notes")
    equipment_ids = fields.One2many("cafm.equipment", "space_id", string="Equipment")
    order_count = fields.Integer(compute="_compute_order_count", string="Work Orders")

    sql_constraints(locals(), ("code_uniq", "UNIQUE(code, building_id)", "Another space of this building already has this code."))

    @api.depends("name", "code")
    def _compute_display_name(self):
        for space in self:
            space.display_name = space.name if space.name == space.code or not space.code else "%s %s" % (space.code, space.name or "")

    def _compute_order_count(self):
        orders = count_by(self, "cafm.order", "space_id")
        for space in self:
            space.order_count = orders.get(space.id, 0)

    @api.constrains("floor_id", "building_id")
    def _check_floor(self):
        for space in self:
            if space.floor_id and space.floor_id.building_id != space.building_id:
                raise ValidationError(self.env._("%(floor)s is not a floor of %(building)s.", floor=space.floor_id.name, building=space.building_id.name))

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.su:
            for vals in vals_list:
                refuse_values(self, vals, {"qr_token"})
            self = without_defaults(self, {"qr_token"})
        return super().create(vals_list)

    def write(self, vals):
        if not self.env.su:
            refuse_values(self, vals, {"qr_token"})
        result = super().write(vals)
        if "building_id" in vals and self.sudo().equipment_ids:
            self.sudo().equipment_ids.write({"building_id": vals["building_id"], "floor_id": False})
        return result

    @api.model
    def _get_view(self, view_id=None, view_type="form", **options):
        arch, view = super()._get_view(view_id, view_type, **options)
        use_new_icons(arch)
        return arch, view

    def action_orders(self):
        return open_orders(self, "space_id", self.env._("Work Orders of %s", self.display_name))
