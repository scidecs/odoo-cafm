# -*- coding: utf-8 -*-
from odoo import api, fields, models
from odoo.exceptions import ValidationError

from .cafm_place import MANAGER, count_by, open_orders
from .compat import sql_constraints, use_new_icons


class CafmContractor(models.Model):
    _name = "cafm.contractor"
    _description = "Contractor"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "name"

    partner_id = fields.Many2one("res.partner", string="Company", required=True, ondelete="restrict", index=True)
    name = fields.Char(related="partner_id.name", store=True)
    phone = fields.Char(related="partner_id.phone")
    email = fields.Char(related="partner_id.email")
    company_id = fields.Many2one("res.company", required=True, default=lambda self: self.env.company, index=True, string="For Company")
    service_ids = fields.Many2many("cafm.service", string="Kinds of Work")
    emergency_phone = fields.Char(string="Phone Day and Night")
    contract_ids = fields.One2many("cafm.contract", "contractor_id", string="Contracts")
    worker_ids = fields.One2many("cafm.worker", "contractor_id", string="Crew")
    document_ids = fields.One2many("cafm.document", "contractor_id", string="Papers")
    papers_ok = fields.Boolean(compute="_compute_papers_ok", string="Papers Valid", help="No paper that is needed for work has expired.")
    order_count = fields.Integer(compute="_compute_counts", string="Open Work Orders")
    note = fields.Text(string="Notes")
    active = fields.Boolean(default=True)

    sql_constraints(locals(), ("partner_uniq", "UNIQUE(partner_id, company_id)", "This company is already in the list of contractors."))

    @api.depends("document_ids.expires_on", "document_ids.needed")
    def _compute_papers_ok(self):
        for contractor in self:
            contractor.papers_ok = not contractor.document_ids._expired()

    def _compute_counts(self):
        orders = count_by(self, "cafm.order", "contractor_id", [("is_open", "=", True)])
        for contractor in self:
            contractor.order_count = orders.get(contractor.id, 0)

    @api.model
    def _get_view(self, view_id=None, view_type="form", **options):
        arch, view = super()._get_view(view_id, view_type, **options)
        use_new_icons(arch)
        return arch, view

    def action_orders(self):
        return open_orders(self, "contractor_id", self.env._("Work Orders of %s", self.name))


class CafmWorker(models.Model):
    _name = "cafm.worker"
    _description = "Contractor crew"
    _order = "contractor_id, name"

    name = fields.Char(required=True)
    contractor_id = fields.Many2one("cafm.contractor", required=True, ondelete="cascade", index=True)
    company_id = fields.Many2one(related="contractor_id.company_id", store=True, index=True)
    trade = fields.Char()
    phone = fields.Char()
    id_number = fields.Char(string="ID Number", groups="scidecs_cafm.group_cafm_coordinator")
    document_ids = fields.One2many("cafm.document", "worker_id", string="Papers")
    papers_ok = fields.Boolean(compute="_compute_papers_ok", string="Papers Valid")
    active = fields.Boolean(default=True)

    @api.depends("document_ids.expires_on", "document_ids.needed")
    def _compute_papers_ok(self):
        for worker in self:
            worker.papers_ok = not worker.document_ids._expired()


class CafmContract(models.Model):
    _name = "cafm.contract"
    _description = "Maintenance contract"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "end_on, id"

    name = fields.Char(string="Contract", required=True)
    contractor_id = fields.Many2one("cafm.contractor", required=True, ondelete="restrict", index=True)
    company_id = fields.Many2one(related="contractor_id.company_id", store=True, index=True)
    currency_id = fields.Many2one(related="company_id.currency_id")
    start_on = fields.Date(string="Start", required=True, default=fields.Date.context_today)
    end_on = fields.Date(string="End", required=True, tracking=True)
    notice_days = fields.Integer(string="Notice (Days)", default=60, help="The site manager is reminded so many days before the end.")
    notice_on = fields.Date(compute="_compute_notice_on", store=True, string="Decide Before")
    cover = fields.Selection([("labour", "Work Only, Parts Charged"), ("full", "Comprehensive, Parts Included")], string="Covers", help="An AMC often covers the visits and the work only. A comprehensive one covers the parts too.")
    value = fields.Monetary(string="Value per Year", groups=MANAGER)
    site_ids = fields.Many2many("cafm.site", string="Sites", domain="[('company_id', '=', company_id)]")
    service_ids = fields.Many2many("cafm.service", string="Kinds of Work")
    equipment_ids = fields.Many2many("cafm.equipment", "cafm_contract_equipment_rel", "contract_id", "equipment_id", string="Equipment", domain="[('company_id', '=', company_id)]")
    visits = fields.Integer(string="Visits per Year")
    visits_done = fields.Integer(compute="_compute_visits_done", string="Planned Visits Done")
    includes = fields.Text(string="What Is Included")
    file = fields.Binary(string="Signed Contract", attachment=True)
    file_name = fields.Char()
    state = fields.Selection([("future", "Not Started"), ("running", "Running"), ("ending", "Ends Soon"), ("ended", "Ended")], compute="_compute_state", string="Status")
    reminded_on = fields.Date(readonly=True, copy=False)
    active = fields.Boolean(default=True)

    @api.depends("end_on", "notice_days")
    def _compute_notice_on(self):
        for contract in self:
            contract.notice_on = fields.Date.subtract(contract.end_on, days=contract.notice_days) if contract.end_on else False

    @api.depends("start_on", "end_on", "notice_days")
    def _compute_state(self):
        today = fields.Date.context_today(self)
        for contract in self:
            contract.state = ("ended" if contract.end_on and contract.end_on < today else "future" if contract.start_on and contract.start_on > today
                              else "ending" if contract.notice_on and contract.notice_on <= today else "running")

    def _compute_visits_done(self):
        for contract in self:
            contract.visits_done = self.env["cafm.order"].search_count([
                ("contract_id", "=", contract.id), ("kind", "=", "planned"), ("state", "in", ("done", "closed")),
                ("done_on", ">=", fields.Datetime.subtract(fields.Datetime.now(), years=1))]) if contract._origin else 0

    @api.constrains("start_on", "end_on", "notice_days")
    def _check_dates(self):
        for contract in self:
            if contract.end_on < contract.start_on:
                raise ValidationError(self.env._("The contract ends before it starts."))
            if contract.notice_days < 0:
                raise ValidationError(self.env._("The number of days can't be negative."))

    def write(self, vals):
        if "end_on" in vals:
            vals = dict(vals, reminded_on=False)
        return super().write(vals)

    @api.model
    def _for_order(self, contractor, site, service, equipment, day):
        """The running contract that covers a job, the one that names the machine first."""
        found = self.search([("contractor_id", "=", contractor.id), ("start_on", "<=", day), ("end_on", ">=", day)])
        found = found.filtered(lambda c: (not c.site_ids or site in c.site_ids) and (not c.service_ids or service in c.service_ids)
                               and (not c.equipment_ids or equipment in c.equipment_ids))
        return found.sorted(lambda c: (not c.equipment_ids, not c.site_ids, c.id))[:1]
