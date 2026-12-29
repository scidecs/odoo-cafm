# -*- coding: utf-8 -*-
"""How fast somebody comes and how fast it is done, counted in the working hours of the site."""
from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import ValidationError
from odoo.addons.base.models.res_partner import _tz_get

from .compat import OLD_ZONES, add_working_hours, working_hours_between

PRIORITIES = [("0", "Low"), ("1", "Normal"), ("2", "High"), ("3", "Emergency")]


def timezones(records):
    """The list users choose from too, with old names such as Asia/Calcutta that browsers still report."""
    return _tz_get(records)


def usual_timezone(records):
    """Of the user or else of the company, under a name that this server lists."""
    known = dict(timezones(records))
    for name in (records.env.user.tz, records.env.company.partner_id.tz):
        for candidate in (name, OLD_ZONES.get(name)):
            if candidate in known:
                return candidate
    return "UTC"


class CafmTarget(models.Model):
    _name = "cafm.target"
    _description = "Response and completion target"
    _order = "priority desc, site_id, service_id, id"

    priority = fields.Selection(PRIORITIES, required=True, default="1")
    site_id = fields.Many2one("cafm.site", string="Only for Site", index=True, ondelete="cascade")
    service_id = fields.Many2one("cafm.service", string="Only for Service", ondelete="cascade")
    response_hours = fields.Float(string="Response (h)", required=True, help="0: no target.")
    completion_hours = fields.Float(string="Completion (h)", required=True, help="0: no target.")
    clock = fields.Selection([("work", "Working hours of the site"), ("always", "Day and night")], string="Hours Counted", default="work", required=True)
    response_by = fields.Selection([("assigned", "Somebody is assigned"), ("started", "Work is started")], string="Response Is Reached When", default="started", required=True)
    company_id = fields.Many2one("res.company", index=True, default=lambda self: self.env.company)
    active = fields.Boolean(default=True)

    @api.depends("priority", "response_hours", "completion_hours")
    def _compute_display_name(self):
        names = dict(self._fields["priority"]._description_selection(self.env))
        for target in self:
            target.display_name = "%s: %g h / %g h" % (names.get(target.priority, ""), target.response_hours, target.completion_hours)

    @api.constrains("response_hours", "completion_hours")
    def _check_hours(self):
        for target in self:
            if not (0 <= target.response_hours <= 2000 and 0 <= target.completion_hours <= 2000):
                raise ValidationError(self.env._("Target hours are between 0 and 2000."))
            if target.completion_hours and target.response_hours > target.completion_hours:
                raise ValidationError(self.env._("The work can't be completed before the response."))

    @api.constrains("site_id", "company_id")
    def _check_site(self):
        for target in self:
            if target.site_id and target.company_id != target.site_id.company_id:
                raise ValidationError(self.env._("The target and its site must belong to the same company."))

    @api.model
    def _find(self, site, service, priority):
        """The closest target: site and service, then site, then service, then the general one."""
        found = self.sudo().search([("priority", "=", priority), ("company_id", "in", (False, site.company_id.id)),
                                    ("site_id", "in", (False, site.id)), ("service_id", "in", (False, service.id))])
        return found.sorted(lambda t: (not t.site_id, not t.service_id, not t.company_id, t.id))[:1]

    def _after(self, site, start, hours):
        """The moment ``hours`` after ``start`` on this target's clock."""
        if self.clock == "always":
            return start + timedelta(hours=hours)
        return add_working_hours(site.calendar_id.with_company(site.company_id), start, hours, site.tz) or start + timedelta(hours=hours)

    def _between(self, site, start, end):
        if self.clock == "always":
            return (end - start).total_seconds() / 3600.0
        return working_hours_between(site.calendar_id.with_company(site.company_id), start, end, site.tz)
