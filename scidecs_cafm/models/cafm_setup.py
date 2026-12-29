# -*- coding: utf-8 -*-
from odoo import _
from odoo import api, fields, models
from odoo.exceptions import ValidationError

from .cafm_target import PRIORITIES


class CafmTeam(models.Model):
    _name = "cafm.team"
    _description = "Maintenance team"
    _order = "name"

    name = fields.Char(string="Team", required=True)
    leader_id = fields.Many2one("res.users", domain=[("share", "=", False)])
    member_ids = fields.Many2many("res.users", "cafm_team_user_rel", "team_id", "user_id", string="Members", domain=[("share", "=", False)],
                                  help="Members see all work orders of the team.")
    hour_cost = fields.Monetary(string="Cost per Hour", groups="scidecs_cafm.group_cafm_manager", help="Used for the labour cost of work orders.")
    company_id = fields.Many2one("res.company", required=True, default=lambda self: self.env.company, index=True)
    currency_id = fields.Many2one(related="company_id.currency_id")
    active = fields.Boolean(default=True)

    @api.constrains("hour_cost")
    def _check_cost(self):
        if any(team.sudo().hour_cost < 0 for team in self):
            raise ValidationError(_("The cost per hour can't be negative."))


class CafmService(models.Model):
    _name = "cafm.service"
    _description = "Kind of work"
    _order = "sequence, name"

    name = fields.Char(string="Kind of Work", required=True, translate=True, help="For example Air conditioning or Plumbing. Occupants choose from this list.")
    sequence = fields.Integer(default=10)
    team_id = fields.Many2one("cafm.team", string="Usual Team", company_dependent=True)
    priority = fields.Selection(PRIORITIES, string="Usual Priority", default="1", required=True)
    public = fields.Boolean(string="On the Request Page", default=True)
    active = fields.Boolean(default=True)


class CafmHoldReason(models.Model):
    _name = "cafm.hold.reason"
    _description = "Reason for waiting"
    _order = "sequence, name"

    name = fields.Char(string="Reason", required=True, translate=True)
    sequence = fields.Integer(default=10)
    stops_clock = fields.Boolean(string="Clock Stops", help="The time of waiting doesn't count for the completion target.")
    active = fields.Boolean(default=True)


class CafmChecklist(models.Model):
    _name = "cafm.checklist"
    _description = "Checklist"
    _order = "name"

    name = fields.Char(string="Checklist", required=True)
    company_id = fields.Many2one("res.company", index=True)
    point_ids = fields.One2many("cafm.checklist.point", "checklist_id", string="Points", copy=True)
    point_count = fields.Integer(compute="_compute_point_count", string="Number of Points")
    active = fields.Boolean(default=True)

    @api.depends("point_ids")
    def _compute_point_count(self):
        for checklist in self:
            checklist.point_count = len(checklist.point_ids)


POINT_KINDS = [("tick", "Good or not"), ("number", "Measure"), ("text", "Write down")]


class CafmChecklistPoint(models.Model):
    _name = "cafm.checklist.point"
    _description = "Checklist point"
    _order = "sequence, id"

    checklist_id = fields.Many2one("cafm.checklist", required=True, ondelete="cascade", index=True)
    sequence = fields.Integer(default=10)
    name = fields.Char(string="Point", required=True)
    kind = fields.Selection(POINT_KINDS, default="tick", required=True)
    unit = fields.Char(help="For example °C or bar.")
    limited = fields.Boolean(string="Has Limits")
    low = fields.Float(string="From")
    high = fields.Float(string="To")
    required = fields.Boolean(default=True, help="The work can't be finished without it.")

    @api.constrains("limited", "low", "high")
    def _check_limits(self):
        for point in self:
            if point.limited and point.low > point.high:
                raise ValidationError(_("%s: the lower limit is above the upper one.", point.name))
