# -*- coding: utf-8 -*-
from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError

from .cafm_order import COORDINATOR, OPEN
from .cafm_place import MANAGER
from .cafm_setup import POINT_KINDS
from .compat import QTY_DIGITS, check_access, is_stocked, move_uom_field, refuse_values, without_defaults


def order_is_open(records):
    for order in records.order_id:
        if order.state not in OPEN:
            raise UserError(records.env._("%s is done or closed. Open it again to change it.", order.name))


class CafmHold(models.Model):
    """Written by the app only: from when to when a work order waited."""
    _name = "cafm.hold"
    _description = "Waiting time"
    _order = "start, id"

    order_id = fields.Many2one("cafm.order", required=True, ondelete="cascade", index=True)
    name = fields.Char(string="Reason", required=True)
    note = fields.Char()
    start = fields.Datetime(string="From", required=True, default=fields.Datetime.now)
    end = fields.Datetime(string="To")
    stops_clock = fields.Boolean(string="Clock Stopped")


class CafmPhoto(models.Model):
    _name = "cafm.photo"
    _description = "Photo"
    _order = "id"

    order_id = fields.Many2one("cafm.order", required=True, ondelete="cascade", index=True)
    image = fields.Image(string="Photo", required=True, max_width=1600, max_height=1600)
    note = fields.Char()
    moment = fields.Selection([("before", "Before"), ("after", "After")], string="Taken", default="before", required=True)

    @api.model_create_multi
    def create(self, vals_list):
        photos = super().create(vals_list)
        order_is_open(photos)
        return photos

    def write(self, vals):
        if not self.env.su and "order_id" in vals:
            raise AccessError(self.env._("A photo stays with its work order."))
        order_is_open(self)
        return super().write(vals)

    def unlink(self):
        order_is_open(self)
        return super().unlink()


class CafmOrderCheck(models.Model):
    _name = "cafm.order.check"
    _description = "Work order: checklist point"
    _order = "sequence, id"

    order_id = fields.Many2one("cafm.order", required=True, ondelete="cascade", index=True)
    sequence = fields.Integer(default=10)
    name = fields.Char(string="Point", required=True)
    kind = fields.Selection(POINT_KINDS, default="tick", required=True)
    unit = fields.Char()
    limited = fields.Boolean(string="Has Limits")
    low = fields.Float(string="From")
    high = fields.Float(string="To")
    required = fields.Boolean(default=True)
    result = fields.Selection([("good", "Good"), ("bad", "Not Good"), ("na", "Not Applicable")])
    measured = fields.Boolean(string="Measured", help="Needed only when the measured value is exactly zero.")
    value = fields.Float()
    text = fields.Char(string="Remark")
    state = fields.Selection([("open", "Open"), ("good", "Good"), ("bad", "Not Good")], compute="_compute_state", store=True, string="Outcome")

    @api.depends("kind", "result", "measured", "value", "text", "limited", "low", "high")
    def _compute_state(self):
        for check in self:
            if check.kind == "number":
                known = check.measured or check.value or check.result == "na"
                outside = check.limited and check.result != "na" and not check.low <= check.value <= check.high
                check.state = "open" if not known else "bad" if outside else "good"
            elif check.kind == "text":
                check.state = "good" if (check.text or "").strip() or check.result == "na" else "open"
            else:
                check.state = {"bad": "bad", "good": "good", "na": "good"}.get(check.result, "open")

    def _shown(self):
        """The answer as text, for printing and for a follow-up."""
        self.ensure_one()
        if self.result == "na":
            return self.env._("Not applicable")
        if self.kind == "number":
            shown = ("%g %s" % (self.value, self.unit or "")).strip() if self.state != "open" else ""
        else:
            shown = dict(self._fields["result"]._description_selection(self.env)).get(self.result, "") if self.kind == "tick" else ""
        return " - ".join(filter(None, (shown, self.text)))

    def _guard(self, vals):
        if not self.env.su:
            refuse_values(self, vals)
            if not self.env.user.has_group(COORDINATOR) and set(vals) - {"result", "measured", "value", "text"}:
                raise AccessError(self.env._("Only a coordinator can change the points of the checklist."))

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.su:
            for vals in vals_list:
                refuse_values(self, vals)
            if not self.env.user.has_group(COORDINATOR):
                raise AccessError(self.env._("Only a coordinator can change the points of the checklist."))
        checks = super().create(vals_list)
        order_is_open(checks)
        return checks

    def write(self, vals):
        self._guard(vals)
        order_is_open(self)
        return super().write(vals)

    def unlink(self):
        order_is_open(self)
        return super().unlink()


class CafmOrderTime(models.Model):
    _name = "cafm.order.time"
    _description = "Work order: working time"
    _order = "start desc, id desc"

    order_id = fields.Many2one("cafm.order", required=True, ondelete="cascade", index=True)
    company_id = fields.Many2one(related="order_id.company_id", store=True, index=True)
    currency_id = fields.Many2one(related="company_id.currency_id")
    user_id = fields.Many2one("res.users", string="Who", required=True, default=lambda self: self.env.user, domain=[("share", "=", False)], index=True)
    start = fields.Datetime(required=True, default=fields.Datetime.now)
    end = fields.Datetime()
    hours = fields.Float(compute="_compute_hours", store=True)
    rate = fields.Monetary(string="Cost per Hour", groups=MANAGER, readonly=True, help="The cost of the team when the time was entered.")
    cost = fields.Monetary(compute="_compute_cost", groups=MANAGER)
    note = fields.Char()

    @api.depends("start", "end")
    def _compute_hours(self):
        for line in self:
            line.hours = max((line.end - line.start).total_seconds(), 0) / 3600.0 if line.start and line.end else 0.0

    @api.depends("hours", "rate")
    def _compute_cost(self):
        for line in self:
            line.cost = line.hours * line.rate

    @api.constrains("start", "end")
    def _check_times(self):
        for line in self:
            if line.end and line.end < line.start:
                raise ValidationError(self.env._("The work ends before it starts."))
            if line.end and line.hours > 24:
                raise ValidationError(self.env._("One entry of working time is at most 24 hours."))

    @api.model
    def _start(self, order):
        """Start the clock of this person here, and stop it wherever else it runs."""
        running = self.sudo().search([("user_id", "=", self.env.uid), ("end", "=", False)])
        if order in running.order_id:
            return
        running._stop()
        self.create({"order_id": order.id})

    def _stop(self):
        """A clock somebody forgot overnight counts 24 hours at most, to be corrected by hand."""
        now = fields.Datetime.now()
        for line in self:
            line.end = min(now, fields.Datetime.add(line.start, hours=24))

    def _check_own(self):
        if not self.env.su and not self.env.user.has_group(COORDINATOR) and self.user_id - self.env.user:
            raise AccessError(self.env._("Only a coordinator can enter working time for somebody else."))

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.su:
            for vals in vals_list:
                refuse_values(self, vals, {"rate"})
            self = without_defaults(self, {"rate"})
        lines = super().create(vals_list)
        lines._check_own()
        order_is_open(lines)
        lines._set_rate()
        return lines

    def _set_rate(self):
        """What an hour costs: the team of the work order, or else the team of the person."""
        for line in self.sudo():
            order = line.order_id
            team = order.team_id or self.env["cafm.team"].sudo().search([("member_ids", "in", line.user_id.ids), ("company_id", "=", order.company_id.id)], limit=1)
            line.rate = team.hour_cost if not order.contractor_id or order.technician_id else 0.0

    def write(self, vals):
        if not self.env.su:
            refuse_values(self, vals, {"rate", "order_id"})
            order_is_open(self)
        self._check_own()
        result = super().write(vals)
        self._check_own()
        return result

    def unlink(self):
        self._check_own()
        order_is_open(self)
        return super().unlink()


class CafmOrderPart(models.Model):
    _name = "cafm.order.part"
    _description = "Work order: part"
    _order = "id"

    order_id = fields.Many2one("cafm.order", required=True, ondelete="cascade", index=True)
    company_id = fields.Many2one(related="order_id.company_id", store=True, index=True)
    currency_id = fields.Many2one(related="company_id.currency_id")
    building_id = fields.Many2one(related="order_id.building_id", store=True)
    equipment_id = fields.Many2one(related="order_id.equipment_id", store=True)
    product_id = fields.Many2one("product.product", string="Part", required=True, domain="[('type', '!=', 'service'), ('company_id', 'in', (False, company_id))]")
    quantity = fields.Float(default=1, digits=QTY_DIGITS, required=True)
    available = fields.Float(compute="_compute_available", string="In Stock", digits=QTY_DIGITS)
    stocked = fields.Boolean(compute="_compute_available")
    used = fields.Boolean(readonly=True, copy=False)
    used_by_id = fields.Many2one("res.users", readonly=True, copy=False)
    unit_cost = fields.Float(digits="Product Price", readonly=True, copy=False, groups=MANAGER)
    cost = fields.Monetary(compute="_compute_cost", store=True, compute_sudo=True, groups=MANAGER)
    move_ids = fields.One2many("stock.move", "cafm_part_id", string="Stock Moves", groups="stock.group_stock_user")
    purchase_line_id = fields.Many2one("purchase.order.line", string="Ordered in", readonly=True, copy=False, ondelete="set null", groups="purchase.group_purchase_user")
    ordered = fields.Boolean(compute="_compute_ordered", store=True, compute_sudo=True)

    @api.depends("product_id", "order_id.site_id")
    def _compute_available(self):
        for part in self:
            part.stocked = bool(part.product_id) and is_stocked(part.product_id)
            place = part._store() if part.stocked else False
            part.available = part.product_id.sudo().with_company(part.company_id).with_context(location=place.id).qty_available if place else 0.0

    @api.depends("used", "quantity", "unit_cost", "purchase_line_id.order_id.state")
    def _compute_cost(self):
        for part in self:
            # A part that is not kept in stock and was bought for this order already costs what its purchase costs
            bought = part.purchase_line_id.order_id.state in ("purchase", "done") and not is_stocked(part.product_id)
            part.cost = part.quantity * part.unit_cost if part.used and not bought else 0.0

    @api.depends("purchase_line_id.order_id.state")
    def _compute_ordered(self):
        for part in self:
            part.ordered = bool(part.purchase_line_id) and part.purchase_line_id.order_id.state != "cancel"

    @api.constrains("quantity")
    def _check_quantity(self):
        for part in self:
            if part.quantity <= 0:
                raise ValidationError(self.env._("The quantity of %s must be above zero.", part.product_id.display_name))

    # ------------------------------------------------------------------ records
    @api.model_create_multi
    def create(self, vals_list):
        steps = {"used", "used_by_id", "unit_cost", "purchase_line_id", "move_ids"}
        if not self.env.su:
            for vals in vals_list:
                refuse_values(self, vals, steps)
            self = without_defaults(self, steps)
        parts = super().create(vals_list)
        order_is_open(parts)
        return parts

    def write(self, vals):
        if not self.env.su:
            refuse_values(self, vals, {"used", "used_by_id", "unit_cost", "purchase_line_id", "move_ids", "order_id"})
            order_is_open(self)
            if self.filtered("used") and {"product_id", "quantity"} & set(vals):
                raise UserError(self.env._("Give the part back first: it is already used."))
        return super().write(vals)

    def unlink(self):
        if self.filtered("used"):
            raise UserError(self.env._("Give the part back first: it is already used."))
        return super().unlink()

    # ------------------------------------------------------------------ stock
    def _store(self):
        site = self.order_id.site_id.sudo()
        if site.location_id:
            return site.location_id
        return self.env["stock.warehouse"].sudo().search([("company_id", "=", (self.company_id or self.env.company).id)], limit=1).lot_stock_id

    def _move(self, back=False):
        """One finished stock move out of the store, or back. The technician needs no stock role for it."""
        self.ensure_one()
        env, product, store = self.sudo().env, self.product_id.sudo(), self._store()
        if not store:
            raise UserError(self.env._("There is no store for parts at %s.", self.order_id.site_id.name))
        if product.tracking in ("lot", "serial"):
            raise UserError(self.env._("%s is tracked by lot or serial number. Hand it out with a transfer in Inventory.", product.display_name))
        used_up = env.ref("stock.stock_location_customers")
        source, target = (used_up, store) if back else (store, used_up)
        values = {"product_id": product.id, "product_uom_qty": self.quantity, move_uom_field(env): product.uom_id.id, "location_id": source.id,
                  "location_dest_id": target.id, "company_id": self.company_id.id, "origin": self.order_id.name, "cafm_part_id": self.id}
        if "name" in env["stock.move"]._fields:
            values["name"] = "%s %s" % (self.order_id.name, product.display_name)
        move = env["stock.move"].with_company(self.company_id).create(values)
        move._action_confirm(merge=False)
        move._action_assign()
        move.quantity = self.quantity
        move.picked = True
        move._action_done()
        if move.state != "done":
            raise UserError(self.env._("The stock of %s could not be updated.", product.display_name))

    def action_use(self):
        for part in self:
            check_access(part, "write")
            order_is_open(part)
            if part.used:
                raise UserError(self.env._("%s is already used.", part.product_id.display_name))
            cost = part.sudo().product_id.with_company(part.company_id).standard_price
            if is_stocked(part.product_id):
                part._move()
            part.sudo().write({"used": True, "used_by_id": self.env.uid, "unit_cost": cost})
        return True

    def action_give_back(self):
        for part in self:
            check_access(part, "write")
            order_is_open(part)
            if not part.used:
                raise UserError(self.env._("%s is not used yet.", part.product_id.display_name))
            if is_stocked(part.product_id):
                part._move(back=True)
            part.sudo().write({"used": False, "used_by_id": False, "unit_cost": 0})
        return True


class StockMove(models.Model):
    _inherit = "stock.move"

    cafm_part_id = fields.Many2one("cafm.order.part", string="Work Order Part", readonly=True, copy=False, index=True, ondelete="set null")


class PurchaseOrder(models.Model):
    _inherit = "purchase.order"

    cafm_order_id = fields.Many2one("cafm.order", string="Work Order", index=True, ondelete="restrict", copy=False, domain="[('company_id', '=', company_id)]",
                                    groups="scidecs_cafm.group_cafm_technician")

    @api.constrains("cafm_order_id", "company_id")
    def _check_cafm_order(self):
        for buy in self.sudo():
            if buy.cafm_order_id and buy.cafm_order_id.company_id != buy.company_id:
                raise ValidationError(self.env._("The work order belongs to another company."))

    def _cafm_direct_cost(self):
        """What this purchase costs the work order. Parts that go into stock cost when they are used, so they don't count here."""
        self.ensure_one()
        return sum(line.price_subtotal for line in self.order_line if not line.display_type and not (line.product_id and is_stocked(line.product_id)))
