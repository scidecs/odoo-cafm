# -*- coding: utf-8 -*-
from odoo import api, models

from .compat import OWN_GROUPS_FIELD

ROLES = ("requester", "technician", "coordinator", "manager")


class ResGroups(models.Model):
    _inherit = "res.groups"

    @api.model
    def _cafm_group_heading(self):
        """Show the roles under one heading: a category up to Odoo 18, a privilege from 19."""
        roles = self.browse([self.env.ref("scidecs_cafm.group_cafm_" + role).id for role in ROLES])
        field, model = (("privilege_id", "res.groups.privilege") if "privilege_id" in self._fields
                        else ("category_id", "ir.module.category"))
        if roles[0][field]:
            return
        # First install: the administrator runs the app until roles are given out.
        self.env.ref("base.user_admin").write({OWN_GROUPS_FIELD: [(4, roles[-1].id)]})
        heading = self.env[model].create({"name": "Facilities"})
        self.env["ir.model.data"].create({"module": "scidecs_cafm", "name": "cafm_role_heading", "model": model,
                                          "res_id": heading.id, "noupdate": True})
        roles.write({field: heading.id})
