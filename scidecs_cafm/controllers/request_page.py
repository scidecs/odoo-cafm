# -*- coding: utf-8 -*-
"""The pages behind the QR codes. No login: they show the place, the kind of problem and the status, and never names, notes or costs."""
import hmac
import io
import re

from PIL import Image, WebPImagePlugin  # noqa: F401 - Odoo loads only a few formats, WebP is not one of them

from odoo import fields, http
from odoo.http import request

from ..models.compat import file_value

TECHNICIAN = "scidecs_cafm.group_cafm_technician"
PHOTO_BYTES = 12 * 1024 * 1024
# Requests an hour from people who are not signed in
PER_CODE, PER_SITE = 10, 60


def private(response):
    response.headers["Cache-Control"] = "no-store"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Robots-Tag"] = "noindex"
    return response


def read_photo(upload):
    """The picture as a field value. Many phones write MPO: a JPEG with a second picture behind it. ``False`` without one, ``None`` when it is too large or not a photo."""
    if not upload or not getattr(upload, "filename", ""):
        return False
    data = upload.read(PHOTO_BYTES + 1)
    if not data:
        return False
    if len(data) > PHOTO_BYTES:
        return None
    try:
        with Image.open(io.BytesIO(data)) as picture:
            if picture.format not in ("JPEG", "MPO", "PNG", "WEBP") or picture.width * picture.height > 50_000_000:
                return None
            picture.load()
    except Exception:  # whatever the library says about a broken file: it is not a photo
        return None
    return file_value(data)


def one_line(text, size):
    return " ".join((text or "").split())[:size]


class CafmRequestPage(http.Controller):

    def _find(self, token, models, field):
        if not isinstance(token, str) or not 16 <= len(token) <= 64:
            return None
        for model in models:
            record = request.env[model].sudo().search([(field, "=", token)], limit=1)
            if record and hmac.compare_digest(record[field], token):
                return record.with_company(record.company_id)
        return None

    def _place(self, token):
        """(where, values for a work order) of the label that was scanned."""
        place = self._find(token, ("cafm.equipment", "cafm.space", "cafm.building"), "qr_token")
        if not place or not place.active or (place._name == "cafm.equipment" and place.state == "retired"):
            return None, {}
        return place, {{"cafm.equipment": "equipment_id", "cafm.space": "space_id", "cafm.building": "building_id"}[place._name]: place.id}

    def _staff(self):
        return request.env.user.has_group(TECHNICIAN)

    def _may_ask(self, place):
        return place.site_id.public_requests or request.env.user._is_internal()

    def _form(self, token, place, values, problem=None, typed=None):
        orders = request.env["cafm.order"].sudo().search([*[(name, "=", value) for name, value in values.items()], ("is_open", "=", True), ("kind", "!=", "planned")], limit=5, order="id desc")
        history = mine = None
        if self._staff():
            mine = request.env["cafm.order"].search([*[(name, "=", value) for name, value in values.items()], ("is_open", "=", True)], limit=20)
            History = request.env["cafm.order"]
            if place.company_id in request.env.user.company_ids:  # what other teams did here helps too
                History = History.sudo()
            history = History.search([*[(name, "=", value) for name, value in values.items()], ("state", "in", ("done", "closed"))], limit=5, order="done_on desc")
        return private(request.render("scidecs_cafm.report_page", {
            "place": place, "company": place.company_id, "site": place.site_id, "token": token, "orders": orders, "problem": problem, "typed": typed or {}, "staff": self._staff(), "mine": mine, "history": history,
            "is_equipment": place._name == "cafm.equipment", "services": request.env["cafm.service"].sudo().search([("public", "=", True)]),
            "service_id": place.category_id.service_id.id if place._name == "cafm.equipment" else False, "signed_in": not request.env.user._is_public()}))

    @http.route("/cafm/at/<string:token>", type="http", auth="public", methods=["GET"], sitemap=False)
    def show(self, token, **_kw):
        place, values = self._place(token)
        if not place:
            return request.not_found()
        if not self._may_ask(place):
            return request.redirect("/web/login?redirect=/cafm/at/%s" % token)
        return self._form(token, place, values)

    @http.route("/cafm/at/<string:token>", type="http", auth="public", methods=["POST"], sitemap=False)
    def send(self, token, **post):
        place, values = self._place(token)
        if not place or not self._may_ask(place):
            return request.not_found()
        if post.get("website"):  # a field people don't see: only programs fill it in
            return request.redirect("/cafm/at/%s" % token)
        typed = {name: one_line(post.get(name), 120) for name in ("subject", "requester", "phone", "email")}
        typed["description"] = (post.get("description") or "").strip()[:3000]
        service = post.get("service_id") or ""
        service = request.env["cafm.service"].sudo().search([("id", "=", int(service) if service.isdecimal() and len(service) < 10 else 0), ("public", "=", True)])
        typed["service_id"] = service.id
        public, outside = request.env.user._is_public(), not request.env.user._is_internal()
        if not typed["subject"]:
            return self._form(token, place, values, "subject", typed)
        if public and not typed["requester"]:
            return self._form(token, place, values, "requester", typed)
        if typed["email"] and not re.fullmatch(r"[^@\s,;<>]+@[^@\s,;<>]+\.[^@\s,;<>]+", typed["email"]):
            return self._form(token, place, values, "email", typed)
        if outside and self._too_many(place, values):
            return self._form(token, place, values, "many", typed)
        photo = read_photo(post.get("photo"))
        if photo is None:
            return self._form(token, place, values, "photo", typed)
        order = place.env["cafm.order"].create({
            **values, "subject": typed["subject"], "description": typed["description"] or False, "service_id": service.id, "requester": typed["requester"] or request.env.user.name,
            "phone": typed["phone"] or False, "email": typed["email"] or (False if public else request.env.user.email), "source": "qr", "kind": "breakdown" if place._name == "cafm.equipment" else "request",
            "requested_by_id": False if public else request.env.uid, "photo_ids": [(0, 0, {"image": photo})] if photo else []})
        order._mail_requester("new")
        return request.redirect("/cafm/request/%s" % order.access_token)

    def _too_many(self, place, values):
        # One at a time for each site. The row is written, not only locked: a second request then starts again and sees the first one
        request.env.cr.execute("UPDATE cafm_site SET write_date = write_date WHERE id = %s", (place.site_id.id,))
        Order = request.env["cafm.order"].sudo()
        recent = [("source", "=", "qr"), "|", ("requested_by_id", "=", False), ("requested_by_id.share", "=", True), ("create_date", ">", fields.Datetime.subtract(fields.Datetime.now(), hours=1))]
        here = [(name, "=", value) for name, value in values.items()]
        if place._name == "cafm.building":
            here += [("space_id", "=", False), ("equipment_id", "=", False)]  # requests from the rooms have their own code
        return (Order.search_count(recent + here) >= PER_CODE or Order.search_count(recent + [("site_id", "=", place.site_id.id)]) >= PER_SITE)

    # ------------------------------------------------------------------ one request
    @http.route("/cafm/request/<string:token>", type="http", auth="public", methods=["GET"], sitemap=False)
    def status(self, token, **_kw):
        order = self._find(token, ("cafm.order",), "access_token")
        if not order:
            return request.not_found()
        work = order.duplicate_of_id or order
        waiting = work.hold_ids.filtered(lambda hold: not hold.end)[:1]
        return private(request.render("scidecs_cafm.status_page", {
            "order": order, "work": work, "company": order.company_id, "site": order.site_id, "token": token, "waiting": waiting,
            "can_answer": work == order and order.state in ("done", "closed") and order.answer != "fixed", "can_reopen": order._can_say_not_fixed()}))

    @http.route("/cafm/request/<string:token>/answer", type="http", auth="public", methods=["POST"], sitemap=False)
    def answer(self, token, fixed="", **_kw):
        order = self._find(token, ("cafm.order",), "access_token")
        if not order or fixed not in ("yes", "no"):
            return request.not_found()
        request.env.cr.execute("SELECT id FROM cafm_order WHERE id = %s FOR UPDATE", (order.id,))
        order.invalidate_recordset()
        if not order.duplicate_of_id:
            order._requester_answers(fixed == "yes")
        return request.redirect("/cafm/request/%s" % token)
