# -*- coding: utf-8 -*-
import io
from datetime import datetime

from PIL import Image

from odoo import fields
from odoo.fields import Command
from odoo.tests import TransactionCase

from ..models.compat import OWN_GROUPS_FIELD, file_value, storable_values

MONDAY = datetime(2026, 6, 1)  # a Monday; the test site is in Kolkata, 5:30 hours before UTC


def picture(color="red", size=(60, 40)):
    out = io.BytesIO()
    Image.new("RGB", size, color).save(out, "PNG")
    return out.getvalue()


PHOTO = file_value(picture())


class CafmMixin:
    """A site with a building, two rooms, two machines, a team, a contractor and one person for each role."""

    @classmethod
    def _set_up_site(cls):
        env = cls.env
        cls.company = env.company
        cls.requester = cls._user("requester", "requester")
        cls.tech = cls._user("tech", "technician")
        cls.other_tech = cls._user("other", "technician")
        cls.desk = cls._user("desk", "coordinator")
        cls.boss = cls._user("boss", "manager")
        cls.outsider = cls._user("outsider")
        cls.calendar = cls._calendar(cls.company)
        cls.site = env["cafm.site"].create({"name": "Test Park", "code": "TP", "calendar_id": cls.calendar.id, "tz": "Asia/Kolkata", "manager_id": cls.boss.id, "phone": "555 0100"})
        cls.building = env["cafm.building"].create({"name": "Block A", "code": "A", "site_id": cls.site.id})
        cls.floor = env["cafm.floor"].create({"name": "First", "level": 1, "building_id": cls.building.id})
        cls.room = env["cafm.space"].create({"name": "Room One", "code": "101", "building_id": cls.building.id, "floor_id": cls.floor.id})
        cls.room2 = env["cafm.space"].create({"name": "Room Two", "code": "102", "building_id": cls.building.id})
        cls.team = env["cafm.team"].create({"name": "Team", "member_ids": [Command.set([cls.tech.id])], "leader_id": cls.desk.id, "hour_cost": 20})
        cls.air = env.ref("scidecs_cafm.service_air")
        cls.water = env.ref("scidecs_cafm.service_water")
        cls.unit = env["cafm.equipment"].create({"name": "Cooler", "building_id": cls.building.id, "floor_id": cls.floor.id, "space_id": cls.room.id, "category_id": env.ref("scidecs_cafm.category_air").id})
        cls.generator = env["cafm.equipment"].create({"name": "Generator", "building_id": cls.building.id, "has_meter": True, "critical": True, "category_id": env.ref("scidecs_cafm.category_generator").id})
        cls.partner = env["res.partner"].create({"name": "Lift People", "is_company": True})
        cls.contractor = env["cafm.contractor"].create({"partner_id": cls.partner.id})
        cls.worker = env["cafm.worker"].create({"name": "Ada", "contractor_id": cls.contractor.id})
        cls.warehouse = env["stock.warehouse"].search([("company_id", "=", cls.company.id)], limit=1)
        cls.filter = env["product.product"].create(dict(storable_values(env), name="Filter", standard_price=12))
        env["stock.quant"]._update_available_quantity(cls.filter, cls.warehouse.lot_stock_id, 5)
        cls.rag = env["product.product"].create({"name": "Cloth", "standard_price": 2})
        cls.work = env["product.product"].create({"name": "Call-out", "type": "service"})

    @classmethod
    def _calendar(cls, company):
        Attendance = cls.env["resource.calendar.attendance"]
        lines = []
        for day in "01234":
            for start, end, period in ((8, 12, "morning"), (13, 17, "afternoon")):
                values = {"name": "Work", "dayofweek": day, "hour_from": start, "hour_to": end, "day_period": period}
                lines.append(Command.create({name: value for name, value in values.items() if name in Attendance._fields}))
        return cls.env["resource.calendar"].create({"name": "Eight to five", "company_id": company.id, "attendance_ids": [Command.clear(), *lines]})

    @classmethod
    def _user(cls, name, role=None, companies=None, extra=()):
        companies = companies or cls.env.company
        groups = ["base.group_user", *(["scidecs_cafm.group_cafm_" + role] if role else []), *extra]
        return cls.env["res.users"].with_context(no_reset_password=True).create({
            "name": name.title(), "login": "cafm_%s" % name, "password": "cafm_%s_long" % name, "email": "%s@example.com" % name,
            "company_id": companies[0].id, "company_ids": [Command.set(companies.ids)], OWN_GROUPS_FIELD: [Command.set([cls.env.ref(group).id for group in groups])]})

    def _order(self, user=None, **vals):
        values = {"subject": "Too warm", **vals}
        if not {"equipment_id", "space_id", "building_id", "site_id"} & set(vals):
            values["equipment_id"] = self.unit.id
        return self.env["cafm.order"].with_user(user or self.desk).create(values)

    def _at(self, day, hour, minute=0):
        """That time on the clock of the site, ``day`` days after the Monday, as Odoo stores it."""
        local = fields.Datetime.add(MONDAY, days=day, hours=hour, minutes=minute)
        return fields.Datetime.subtract(local, hours=5, minutes=30)

    def _stock(self, product):
        product.invalidate_recordset()
        return product.with_context(location=self.warehouse.lot_stock_id.id).qty_available

    def _todos(self, record):
        return self.env["mail.activity"].search([("res_model", "=", record._name), ("res_id", "in", record.ids)])


class CafmCase(CafmMixin, TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._set_up_site()
