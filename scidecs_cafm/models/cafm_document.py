# -*- coding: utf-8 -*-
"""Papers with an expiry date: certificates, insurance, permits, manuals."""
from odoo import api, fields, models
from odoo.exceptions import ValidationError

from .compat import add_todo

OWNERS = ("building_id", "equipment_id", "contractor_id", "worker_id")


class CafmDocument(models.Model):
    _name = "cafm.document"
    _description = "Paper"
    _order = "expires_on, name"

    name = fields.Char(string="Paper", required=True, help="For example Lift certificate, Insurance or Manual.")
    number = fields.Char()
    building_id = fields.Many2one("cafm.building", ondelete="cascade", index=True)
    equipment_id = fields.Many2one("cafm.equipment", ondelete="cascade", index=True)
    contractor_id = fields.Many2one("cafm.contractor", ondelete="cascade", index=True)
    worker_id = fields.Many2one("cafm.worker", string="Crew Member", ondelete="cascade", index=True)
    owner = fields.Char(compute="_compute_owner", string="Belongs to")
    company_id = fields.Many2one("res.company", compute="_compute_company_id", store=True, index=True)
    issued_on = fields.Date(string="Issued")
    expires_on = fields.Date(string="Valid Until")
    remind_days = fields.Integer(string="Remind Before (Days)", default=30)
    remind_on = fields.Date(compute="_compute_remind_on", store=True)
    needed = fields.Boolean(string="Needed for Work", default=True, help="A contractor or crew member with an expired paper of this kind can't be put on a job.")
    file = fields.Binary(attachment=True)
    file_name = fields.Char()
    state = fields.Selection([("valid", "Valid"), ("soon", "Expires Soon"), ("expired", "Expired"), ("none", "No Date")], compute="_compute_state", string="Status")
    reminded_on = fields.Date(readonly=True, copy=False)

    @api.depends(*OWNERS)
    def _compute_owner(self):
        for paper in self:
            paper.owner = next((paper[name].display_name for name in OWNERS if paper[name]), False)

    @api.depends("building_id.company_id", "equipment_id.company_id", "contractor_id.company_id", "worker_id.company_id")
    def _compute_company_id(self):
        for paper in self:
            paper.company_id = next((paper[name].company_id for name in OWNERS if paper[name]), False)

    @api.depends("expires_on", "remind_days")
    def _compute_remind_on(self):
        for paper in self:
            paper.remind_on = fields.Date.subtract(paper.expires_on, days=paper.remind_days) if paper.expires_on else False

    @api.depends("expires_on", "remind_on")
    def _compute_state(self):
        today = fields.Date.context_today(self)
        for paper in self:
            paper.state = ("none" if not paper.expires_on else "expired" if paper.expires_on < today
                           else "soon" if paper.remind_on and paper.remind_on <= today else "valid")

    @api.constrains("name", *OWNERS)  # the name is always given, so that a paper without any owner is found too
    def _check_owner(self):
        for paper in self:
            if sum(bool(paper[name]) for name in OWNERS) != 1:
                raise ValidationError(self.env._("A paper belongs to one building, one piece of equipment, one contractor or one crew member."))

    @api.constrains("issued_on", "expires_on", "remind_days")
    def _check_dates(self):
        for paper in self:
            if paper.issued_on and paper.expires_on and paper.expires_on < paper.issued_on:
                raise ValidationError(self.env._("%s expires before it was issued.", paper.name))
            if paper.remind_days < 0:
                raise ValidationError(self.env._("The number of days can't be negative."))

    def write(self, vals):
        if "expires_on" in vals:
            vals = dict(vals, reminded_on=False)
        return super().write(vals)

    def _expired(self, day=None):
        """Needed papers that are no longer valid on ``day``, today if none is given."""
        today = day or fields.Date.context_today(self)
        return self.filtered(lambda paper: paper.needed and paper.expires_on and paper.expires_on < today)

    def _holder(self):
        """The record that carries the reminder, and the person who gets it."""
        self.ensure_one()
        record = self.equipment_id or self.contractor_id or self.worker_id.contractor_id or self.building_id.site_id
        site = self.building_id.site_id or self.equipment_id.site_id
        return record, site.manager_id

    @api.model
    def _managers(self):
        group = self.env.ref("scidecs_cafm.group_cafm_manager").sudo()
        name = next(name for name in ("all_user_ids", "users", "user_ids") if name in group._fields)
        return group[name].sorted("id")

    @api.model
    def _cron_reminders(self):
        """Once a day: papers and contracts that end soon. One to-do each."""
        today = fields.Date.context_today(self)
        for paper in self.search([("remind_on", "<=", today), ("reminded_on", "=", False)]):
            record, user = paper._holder()
            made = add_todo(record, [*user, *self._managers()], self.env._("%(paper)s of %(owner)s is valid until %(date)s", paper=paper.name, owner=paper.owner,
                                                                           date=fields.Date.to_string(paper.expires_on)), max(today, paper.expires_on))
            if made:
                paper.reminded_on = today
        for contract in self.env["cafm.contract"].search([("notice_on", "<=", today), ("reminded_on", "=", False)]):
            made = add_todo(contract, [*contract.site_ids.manager_id, *self._managers()], self.env._(
                "%(contract)s ends on %(date)s: renew or end it", contract=contract.name, date=fields.Date.to_string(contract.end_on)), max(today, contract.notice_on))
            if made:
                contract.reminded_on = today
