# -*- coding: utf-8 -*-
"""The technician's day on the phone. Plain pages, with the rights of the person who is signed in."""
import base64

from odoo import fields, http
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.http import request

from ..models.cafm_order import OPEN
from ..models.compat import file_value
from .request_page import TECHNICIAN, one_line, private, read_photo


def number(text):
    """A number as people type it on a phone, with a comma or a point."""
    try:
        value = float((text or "").strip().replace(",", "."))
    except ValueError:
        raise UserError(request.env._("Please type a number."))
    if value != value or abs(value) > 1e12:
        raise UserError(request.env._("Please type a number."))
    return value


class CafmTechnicianPage(http.Controller):

    def _order(self, order_id):
        """An order this technician may see, through the normal access rules."""
        return request.env["cafm.order"].search([("id", "=", order_id)])

    @http.route("/cafm/my", type="http", auth="user", methods=["GET"], sitemap=False)
    def day(self, **_kw):
        if not request.env.user.has_group(TECHNICIAN):
            return request.not_found()
        Order, uid = request.env["cafm.order"], request.env.uid
        mine = Order.search([("is_open", "=", True), "|", ("technician_id", "=", uid), ("helper_ids", "in", uid)])
        free = Order.search([("is_open", "=", True), ("technician_id", "=", False), ("contractor_id", "=", False), ("team_id.member_ids", "in", uid)]) - mine
        far = fields.Datetime.add(fields.Datetime.now(), years=9)
        rank = lambda order: (not order.my_timer, not order.late, order.state == "hold", order.visit_on or order.complete_by or far, -int(order.priority))
        user = request.env.user
        today = Order._start_of_day(user, fields.Date.context_today(user))
        done = Order.search_count([("done_on", ">=", today), "|", ("technician_id", "=", uid), ("helper_ids", "in", uid)])
        return private(request.render("scidecs_cafm.day_page", {"mine": mine.sorted(rank), "free": free.sorted(rank), "done": done, "company": request.env.company}))

    def _page(self, order, problem=None):
        store = order.part_ids.new({"order_id": order.id})._store() if order.site_id else None
        quants = request.env["stock.quant"].sudo().search([("location_id", "child_of", store.id), ("quantity", ">", 0)], limit=500) if store else request.env["stock.quant"]
        products = sorted({(quant.product_id.display_name, quant.product_id.id) for quant in quants if quant.product_id.active and quant.product_id.tracking not in ("lot", "serial")})
        return private(request.render("scidecs_cafm.job_page", {
            "order": order, "company": order.company_id, "problem": problem, "products": products, "reasons": request.env["cafm.hold.reason"].search([]), "open": order.state in OPEN,
            "mine": request.env.user in (order.technician_id | order.helper_ids), "follow_ups": order.sudo().follow_up_ids, "waiting": order.sudo().hold_ids.filtered(lambda hold: not hold.end)[:1]}))

    @http.route("/cafm/my/<int:order_id>", type="http", auth="user", methods=["GET"], sitemap=False)
    def job(self, order_id, **_kw):
        order = self._order(order_id)
        return self._page(order) if order and request.env.user.has_group(TECHNICIAN) else request.not_found()

    @http.route("/cafm/my/<int:order_id>/<string:step>", type="http", auth="user", methods=["POST"], sitemap=False)
    def act(self, order_id, step, **post):
        order, action = self._order(order_id), getattr(self, "_do_" + step, None)
        if not order or not action or not request.env.user.has_group(TECHNICIAN):
            return request.not_found()
        try:
            with request.env.cr.savepoint():
                action(order, post)
                request.env.flush_all()
        except (AccessError, UserError, ValidationError) as problem:
            request.env.invalidate_all()
            return self._page(self._order(order_id), problem.args[0])
        return request.redirect("/cafm/my/%s" % order_id)

    # ------------------------------------------------------------------ steps
    def _do_take(self, order, _post):
        order.action_take()

    def _do_start(self, order, _post):
        order.action_start()

    def _do_stop(self, order, _post):
        order.action_stop()

    def _do_hold(self, order, post):
        reason = request.env["cafm.hold.reason"].search([("id", "=", int(number(post.get("reason_id") or "0")))])
        if not reason:
            raise UserError(request.env._("Choose why the work waits."))
        order._hold(reason, one_line(post.get("note"), 200))

    def _do_resume(self, order, _post):
        order.action_resume()

    def _do_photo(self, order, post):
        photo = read_photo(post.get("photo"))
        if not photo:
            raise UserError(request.env._("Choose a photo (JPEG, PNG or WebP, up to 12 MB)."))
        request.env["cafm.photo"].create({"order_id": order.id, "image": photo, "moment": "before" if order.state in ("new", "assigned") else "after"})

    def _do_checks(self, order, post):
        for check in order.check_ids:
            values, result = {}, post.get("result_%s" % check.id)
            if result in ("good", "bad", "na", ""):
                values["result"] = result or False
            typed = (post.get("value_%s" % check.id) or "").strip()
            if check.kind == "number" and "value_%s" % check.id in post:
                values.update({"value": number(typed), "measured": True} if typed else {"value": 0, "measured": False})
            if "text_%s" % check.id in post:
                values["text"] = one_line(post["text_%s" % check.id], 300) or False
            changed = {name: value for name, value in values.items() if check[name] != value}
            if changed:
                check.write(changed)

    def _do_part(self, order, post):
        product = request.env["product.product"].search([("id", "=", int(number(post.get("product_id") or "0"))), ("type", "!=", "service")])
        if not product:
            raise UserError(request.env._("Choose a part."))
        request.env["cafm.order.part"].create({"order_id": order.id, "product_id": product.id, "quantity": number(post.get("quantity") or "1")}).action_use()

    def _one_part(self, order, post):
        part = order.part_ids.filtered(lambda part: str(part.id) == post.get("part_id"))
        if not part:
            raise UserError(request.env._("Choose a part."))
        return part

    def _do_use(self, order, post):
        self._one_part(order, post).action_use()

    def _do_back(self, order, post):
        self._one_part(order, post).action_give_back()

    def _do_meter(self, order, post):
        if not order.equipment_id:
            raise UserError(request.env._("This work order has no equipment."))
        reading = request.env["cafm.meter"].create({"equipment_id": order.equipment_id.id, "value": number(post.get("value")), "new_meter": bool(post.get("new_meter"))})
        reading.sudo().order_id = order

    def _do_follow(self, order, _post):
        if not order.sudo().follow_up_ids:
            order.action_follow_up()

    def _do_done(self, order, post):
        """What was done, who signed, and the end of the work, in one go."""
        values = {"work_done": (post.get("work_done") or "").strip()[:5000] or False, "signed_by": one_line(post.get("signed_by"), 80) or False}
        drawn = post.get("signature") or ""
        if drawn:
            head, _comma, data = drawn.partition(",")
            if head != "data:image/png;base64" or len(data) > 700_000:
                raise UserError(request.env._("The signature could not be read. Please sign again."))
            try:
                raw = base64.b64decode(data, validate=True)
            except ValueError:
                raw = b""
            if not raw.startswith(b"\x89PNG\r\n\x1a\n"):
                raise UserError(request.env._("The signature could not be read. Please sign again."))
            if not values["signed_by"]:
                raise UserError(request.env._("Please type the name of the person who signs."))
            values["signature"] = file_value(raw)
        order.write(values)
        order.action_done()
