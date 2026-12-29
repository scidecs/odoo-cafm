# -*- coding: utf-8 -*-
from odoo import _
from odoo import api, fields, models
from odoo.exceptions import UserError


class CafmBuy(models.TransientModel):
    """A draft purchase order for a work order, made with the rights of the person who asks for it."""
    _name = "cafm.buy"
    _description = "Buy for a work order"

    order_id = fields.Many2one("cafm.order", required=True, ondelete="cascade")
    company_id = fields.Many2one(related="order_id.company_id")
    currency_id = fields.Many2one(related="order_id.currency_id")
    partner_id = fields.Many2one("res.partner", string="Vendor", required=True)
    part_ids = fields.Many2many("cafm.order.part", string="Parts", domain="[('order_id', '=', order_id), ('used', '=', False), ('ordered', '=', False)]")
    service_id = fields.Many2one("product.product", string="Service", domain=[("type", "=", "service")], help="For work of a contractor.")
    service_text = fields.Char(string="What to Do")
    service_price = fields.Monetary(string="Agreed Price")

    @api.model
    def default_get(self, names):
        values = super().default_get(names)
        order = self.env["cafm.order"].browse(values.get("order_id")).exists()
        if order:
            missing = order.part_ids.filtered(lambda part: not part.used and not part.ordered and (not part.stocked or part.available < part.quantity))
            values.setdefault("part_ids", [(6, 0, missing.ids)])
            vendor = order.contractor_id.partner_id or missing.product_id.sudo().seller_ids.partner_id[:1]
            values.setdefault("partner_id", vendor.id)
            values.setdefault("service_text", order.subject)
        return values

    def action_buy(self):
        self.ensure_one()
        order = self.order_id
        order._check_state("new", "assigned", "progress", "hold")
        if not self.part_ids and not self.service_id:
            raise UserError(_("Choose a part or a service."))
        if self.part_ids.filtered(lambda part: part.order_id != order or part.used or part.ordered):
            raise UserError(_("A chosen part is already used or ordered."))
        buy = self.env["purchase.order"].with_company(order.company_id).create({"partner_id": self.partner_id.id, "company_id": order.company_id.id, "origin": order.name, "cafm_order_id": order.id})
        Line = self.env["purchase.order.line"].with_company(order.company_id)
        uom = next(name for name in ("product_uom_id", "product_uom", "uom_id") if name in Line._fields)
        for part in self.part_ids:
            line = Line.create({"order_id": buy.id, "product_id": part.product_id.id, "product_qty": part.quantity, uom: part.product_id.uom_id.id})
            part.sudo().purchase_line_id = line
        if self.service_id:
            Line.create({"order_id": buy.id, "product_id": self.service_id.id, "name": self.service_text or self.service_id.display_name, "product_qty": 1,
                         uom: self.service_id.uom_id.id, "price_unit": self.service_price})
        return {"type": "ir.actions.act_window", "res_model": "purchase.order", "res_id": buy.id, "view_mode": "form", "views": [(False, "form")]}
