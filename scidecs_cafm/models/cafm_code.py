# -*- coding: utf-8 -*-
"""What places and equipment have in common: a QR code that opens the request page."""
from odoo import _
import base64
import secrets

from reportlab.graphics.barcode.qr import QrCodeWidget

from odoo import fields, models
from odoo.exceptions import AccessError

from .compat import check_access


def qr_picture(text):
    """A QR code as an SVG inside the page, so that nothing has to be fetched while printing."""
    code = QrCodeWidget(text, barLevel="M").qr
    code.make()
    size = code.getModuleCount()
    dots = "".join("M%d %dh1v1h-1z" % (x + 4, y + 4) for y in range(size) for x in range(size) if code.isDark(y, x))
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %(s)d %(s)d" width="300" height="300" shape-rendering="crispEdges">'
           '<rect width="%(s)d" height="%(s)d" fill="#fff"/><path d="%(d)s" fill="#000"/></svg>') % {"s": size + 8, "d": dots}
    return "data:image/svg+xml;base64," + base64.b64encode(svg.encode()).decode()


class CafmCode(models.AbstractModel):
    _name = "cafm.code"
    _description = "Something with a QR code"

    qr_token = fields.Char(string="QR Code", copy=False, readonly=True, index=True, default=lambda self: secrets.token_urlsafe(16),
                           groups="scidecs_cafm.group_cafm_technician")
    qr_url = fields.Char(compute="_compute_qr_url", string="Request Page", groups="scidecs_cafm.group_cafm_technician")

    def _compute_qr_url(self):
        for record in self:
            record.qr_url = "%s/cafm/at/%s" % (record.get_base_url(), record.qr_token) if record.qr_token else False

    def _qr_picture(self):
        self.ensure_one()
        return qr_picture(self.sudo().qr_url)

    def action_new_qr(self):
        """The old label stops working at once."""
        if not self.env.su and not self.env.user.has_group("scidecs_cafm.group_cafm_coordinator"):
            raise AccessError(_("Only a coordinator can replace a QR code."))
        check_access(self, "write")
        for record in self:
            record.sudo().qr_token = secrets.token_urlsafe(16)
        return True

    def action_print_labels(self):
        return self.env.ref("scidecs_cafm.action_report_label_%s" % self._name.split(".")[1]).report_action(self)
