# -*- coding: utf-8 -*-
from odoo import fields, models


class CafmHoldAsk(models.TransientModel):
    _name = "cafm.hold.ask"
    _description = "Put a work order on hold"

    order_id = fields.Many2one("cafm.order", required=True, ondelete="cascade")
    reason_id = fields.Many2one("cafm.hold.reason", required=True)
    stops_clock = fields.Boolean(related="reason_id.stops_clock")
    note = fields.Char()

    def action_hold(self):
        self.ensure_one()
        self.order_id._hold(self.reason_id, self.note)
        return {"type": "ir.actions.act_window_close"}


class CafmJoin(models.TransientModel):
    _name = "cafm.join"
    _description = "Join two reports of one problem"

    order_id = fields.Many2one("cafm.order", required=True, ondelete="cascade")
    site_id = fields.Many2one(related="order_id.site_id")
    other_id = fields.Many2one("cafm.order", string="Same Problem as", required=True, ondelete="cascade",
                               domain="[('site_id', '=', site_id), ('is_open', '=', True), ('id', '!=', order_id), ('duplicate_of_id', '=', False)]")

    def action_join(self):
        self.ensure_one()
        self.order_id._join(self.other_id)
        return {"type": "ir.actions.act_window", "res_model": "cafm.order", "res_id": self.other_id.id, "view_mode": "form", "views": [(False, "form")]}
