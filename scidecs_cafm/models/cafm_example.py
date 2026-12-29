# -*- coding: utf-8 -*-
"""An invented site to look around in. Every name, number and price here is made up."""
from datetime import time, timedelta

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError

from .cafm_place import MANAGER

MARK = "__cafm_example__"
QUIET = {"tracking_disable": True, "mail_create_nolog": True, "mail_create_nosubscribe": True, "mail_auto_subscribe_no_notify": True}

SPACES = [  # building, floor, code, name, type, seats, m2
    ("NT", 0, "001", "Reception", "type_shared", 8, 64), ("NT", 0, "002", "Coffee Corner", "type_shared", 24, 80), ("NT", 1, "101", "Open Office East", "type_office", 32, 210),
    ("NT", 1, "102", "Meeting Room Heron", "type_meeting", 10, 34), ("NT", 1, "103", "Toilets, First Floor", "type_toilet", 0, 22), ("NT", 2, "201", "Open Office West", "type_office", 28, 190),
    ("NT", 2, "202", "Meeting Room Otter", "type_meeting", 6, 21), ("NT", -1, "B01", "Plant Room", "type_plant", 0, 95), ("SC", 0, "G01", "Entrance Hall", "type_shared", 0, 40),
    ("SC", 0, "G02", "Corner Shop", "type_shop", 0, 72), ("SC", 1, "11", "Apartment 11", "type_home", 0, 68), ("SC", 1, "12", "Apartment 12", "type_home", 0, 74),
    ("SC", 2, "21", "Apartment 21", "type_home", 0, 68), ("SC", 2, "22", "Apartment 22", "type_home", 0, 74),
]
MACHINES = [  # key, name, category, space, maker, model, years ago, warranty until in days, expected years, price, critical, meter
    ("air1", "Air conditioner, open office east", "category_air", "NT101", "Brisa", "BR-35", 3, -400, 12, 2400, False, 0),
    ("air2", "Air conditioner, meeting rooms", "category_air", "NT102", "Brisa", "BR-20", 1, 260, 12, 1700, False, 0),
    ("air3", "Air handling unit, tower", "category_air", "NTB01", "Brisa", "AHU-800", 6, -1800, 18, 19500, True, 0),
    ("lift1", "Passenger lift, North Tower", "category_lift", "NT001", "Altomar", "P-630", 6, -1500, 25, 48000, True, 0),
    ("lift2", "Passenger lift, South Court", "category_lift", "SCG01", "Altomar", "P-450", 4, -800, 25, 39000, True, 0),
    ("gen", "Standby generator", "category_generator", "NTB01", "Voltera", "VG-120", 6, -1400, 20, 31000, True, 1236),
    ("pump1", "Water booster pump", "category_pump", "NTB01", "Rivo", "RP-4", 5, -1000, 10, 3600, True, 0),
    ("pump2", "Drain pump, South Court", "category_pump", "SCG01", "Rivo", "RD-2", 2, 90, 10, 1300, False, 0),
    ("fire", "Fire alarm panel", "category_fire", "NT001", "Sentero", "FA-16", 6, -1500, 15, 8200, True, 0),
]
PAST = [  # days ago, what, machine or space, kind of work, breakdown, priority, in time, hours, part, contractor, who asked
    (170, "Lift stops between floors", "lift1", "service_lift", "2", True, 0, None, "lift", "Nadia Frost"), (164, "Cold air is weak", "air1", "service_air", "1", True, 1.5, "filter", None, "Omar Lindqvist"),
    (158, "Light flickers above the desks", "NT201", "service_electric", "1", True, 0.75, "lamp", None, "Priya Holm"), (151, "Tap drips in the kitchen", "SC12", "service_water", "1", False, 1, "seal", None, "J. Marlowe"),
    (143, "Water pressure is low", "pump1", "service_water", "2", True, 2.5, "seal", None, "Reception"), (138, "Door does not lock", "SC21", "service_door", "1", True, 0.5, None, None, "T. Aldana"),
    (129, "Air conditioner drips on the carpet", "air1", "service_air", "2", True, 2, None, None, "Omar Lindqvist"), (121, "Lift door closes too fast", "lift2", "service_lift", "2", False, 0, None, "lift", "J. Marlowe"),
    (114, "Two lamps are out in the hall", "SCG01", "service_electric", "1", True, 0.5, "lamp", None, "Corner Shop"), (108, "Toilet does not stop running", "NT103", "service_water", "1", True, 1, "seal", None, "Priya Holm"),
    (99, "Unit does not start", "air2", "service_air", "1", True, 1.25, None, None, "Reception"), (92, "Socket without power", "NT101", "service_electric", "2", True, 1.5, None, None, "Omar Lindqvist"),
    (85, "Pump is loud", "pump1", "service_water", "2", False, 3, "seal", None, "Reception"), (77, "Window does not close", "SC22", "service_door", "1", True, 1, None, None, "R. Okafor"),
    (70, "Cold air is weak again", "air1", "service_air", "1", True, 2, "filter", None, "Omar Lindqvist"), (62, "Lift makes a grinding noise", "lift1", "service_lift", "2", True, 0, None, "lift", "Nadia Frost"),
    (55, "Light switch is loose", "NT102", "service_electric", "1", True, 0.5, None, None, "Priya Holm"), (48, "Water on the floor at the entrance", "pump2", "service_water", "2", True, 1.5, None, None, "Corner Shop"),
    (41, "Fault light on the alarm panel", "fire", "service_fire", "2", True, 1, None, None, "Reception"), (35, "Air conditioner smells", "air1", "service_air", "1", False, 1.75, "filter", None, "Omar Lindqvist"),
    (28, "Bell does not ring", "SC11", "service_electric", "1", True, 0.75, None, None, "L. Vance"), (21, "Sink is blocked", "NT002", "service_water", "1", True, 1, None, None, "Coffee Corner"),
]


class CafmExample(models.TransientModel):
    _name = "cafm.example"
    _description = "Example building"

    loaded = fields.Boolean(compute="_compute_loaded")

    def _compute_loaded(self):
        self.loaded = bool(self._marked("site"))

    @api.model
    def _marked(self, key=None):
        """What the example made for this company: ``{model: records}``, or one record by its key."""
        prefix = "c%s_" % self.env.company.id
        marks = self.env["ir.model.data"].sudo().search([("module", "=", MARK), ("name", "=like", prefix.replace("_", "\\_") + (key or "") + ("" if key else "%"))])
        found = {}
        for mark in marks:
            record = self.env[mark.model].sudo().with_context(active_test=False).browse(mark.res_id).exists()
            if record:
                found[mark.model] = found.get(mark.model, record.browse()) | record
        return next(iter(found.values()), None) if key else found

    def _check_manager(self):
        if not self.env.su and not self.env.user.has_group(MANAGER):
            raise AccessError(self.env._("Only a manager can load or remove the example."))

    def action_load(self):
        self._check_manager()
        if self._marked("site"):
            raise UserError(self.env._("The example is already loaded."))
        self._load()
        return self.env["ir.actions.act_window"]._for_xml_id("scidecs_cafm.action_cafm_order_board")

    def action_remove(self):
        """Takes away the example site with everything that was added to it since. Contacts and parts are archived, because other records may use them."""
        self._check_manager()
        found = self._marked()
        site = found.get("cafm.site")
        if not site:
            raise UserError(self.env._("The example is not loaded."))
        every = {"active_test": False}
        orders = self.env["cafm.order"].sudo().search([("site_id", "in", site.ids)])
        orders.purchase_ids.write({"cafm_order_id": False})
        orders.write({"state": "assigned"})
        orders.part_ids.filtered("used").action_give_back()
        orders.time_ids.unlink()
        orders.unlink()
        buildings = self.env["cafm.building"].sudo().with_context(**every).search([("site_id", "in", site.ids)])
        for model in ("cafm.plan", "cafm.contract"):
            found.get(model, self.env[model].sudo()).unlink()
        for model, field in (("cafm.equipment", "building_id"), ("cafm.space", "building_id"), ("cafm.building", "id")):
            self.env[model].sudo().with_context(**every).search([(field, "in", buildings.ids)]).unlink()
        site.unlink()
        contractors = found.get("cafm.contractor", self.env["cafm.contractor"].sudo())
        used = self.env["cafm.order"].sudo().search([("contractor_id", "in", contractors.ids)]).contractor_id | self.env["cafm.contract"].sudo().with_context(**every).search(
            [("contractor_id", "in", contractors.ids)]).contractor_id
        used.write({"active": False})
        (contractors - used).unlink()
        found.get("cafm.team", self.env["cafm.team"]).write({"active": False})
        for model in ("res.partner", "product.product"):
            found.get(model, self.env[model]).write({"active": False})
        self.env["ir.model.data"].sudo().search([("module", "=", MARK), ("name", "=like", "c%s\\_%%" % self.env.company.id)]).unlink()
        return {"type": "ir.actions.act_window_close"}

    # ------------------------------------------------------------------ build it
    @api.model
    def _load(self, people=None):
        """``people``: the users who do the work, the current user if nobody is given."""
        env = self.sudo().with_context(**QUIET).env
        company = self.env.company
        people = people or self.env.user
        today, now = fields.Date.context_today(self), fields.Datetime.now()

        def ref(name):
            return env.ref("scidecs_cafm." + name).id

        def make(key, model, **values):
            record = env[model].create(values)
            env["ir.model.data"].create({"module": MARK, "name": "c%s_%s" % (company.id, key), "model": model, "res_id": record.id, "noupdate": True})
            return record

        site = make("site", "cafm.site", name="Harbour Park", code="EX-HP", company_id=company.id, street="12 Quay Lane", city="Port Ellery", manager_id=self.env.user.id)
        team = make("team", "cafm.team", name="House Technicians", company_id=company.id, leader_id=people[:1].id, member_ids=[(6, 0, people.ids)], hour_cost=28)
        buildings, floors, spaces = {}, {}, {}
        for code, name, usage, area, year, levels in (("NT", "North Tower", "office", 5400, "2018", (-1, 0, 1, 2)), ("SC", "South Court", "home", 2900, "2021", (0, 1, 2))):
            buildings[code] = env["cafm.building"].create({"name": name, "code": code, "site_id": site.id, "usage": usage, "area": area, "year_built": year})
            for level in levels:
                floors[code, level] = env["cafm.floor"].create({"building_id": buildings[code].id, "level": level, "name": {-1: "Basement", 0: "Ground Floor"}.get(level, "Floor %s" % level)})
        for building, level, code, name, kind, seats, area in SPACES:
            spaces[building + code] = env["cafm.space"].create({"name": name, "code": code, "building_id": buildings[building].id, "floor_id": floors[building, level].id,
                                                                "type_id": ref(kind), "seats": seats, "area": area, "state": "empty" if code == "22" else "used"})
        maker = make("supplier", "res.partner", name="Brisa Climate Supplies", is_company=True, city="Port Ellery")
        machines = {}
        for key, name, category, space, brand, model, years, warranty, life, price, critical, meter in MACHINES:
            place = spaces[space]
            machines[key] = env["cafm.equipment"].create({
                "name": name, "category_id": ref(category), "building_id": place.building_id.id, "floor_id": place.floor_id.id, "space_id": place.id, "maker": brand, "model": model,
                "serial": "%s-%04d" % (model.replace("-", ""), 1000 + 37 * len(machines)), "supplier_id": maker.id if brand == "Brisa" else False, "critical": critical,
                "installed_on": fields.Date.subtract(today, years=years), "warranty_until": fields.Date.add(today, days=warranty), "expected_years": life, "price": price, "has_meter": bool(meter)})
        for days, value in ((60, 1098), (30, 1171), (2, 1236)):
            env["cafm.meter"].create({"equipment_id": machines["gen"].id, "read_on": now - timedelta(days=days), "value": value})

        parts = {}
        for key, name, cost in (("filter", "Air filter 60 x 60", 14.5), ("lamp", "LED tube 120 cm", 6.2), ("seal", "Seal set for taps and pumps", 9.8), ("oil", "Generator oil, 10 l", 46)):
            parts[key] = make("part_" + key, "product.product", name=name, standard_price=cost, company_id=company.id, purchase_ok=True, sale_ok=False)
        contractors, workers = {}, {}
        for key, name, phone, service, papers, crew in (
                ("lift", "Altomar Lift Service", "+00 555 0142", "service_lift", (("Liability insurance", 190), ("Lift technician licence", 420)), (("Ines Calder", "Lift technician", 420), ("Marek Dunn", "Lift technician", 210))),
                ("fire", "Sentero Fire Safety", "+00 555 0177", "service_fire", (("Liability insurance", 18),), (("Yara Bloom", "Fire alarm technician", 300),)),
                ("clean", "Clearwater Cleaning", "+00 555 0119", "service_clean", (("Liability insurance", -6),), (("Sol Everett", "Team lead", 90),))):
            partner = make("contact_" + key, "res.partner", name=name, is_company=True, phone=phone, city="Port Ellery")
            contractors[key] = make("contractor_" + key, "cafm.contractor", partner_id=partner.id, company_id=company.id, service_ids=[(6, 0, [ref(service)])], emergency_phone=phone,
                                    document_ids=[(0, 0, {"name": paper, "issued_on": fields.Date.subtract(today, days=300), "expires_on": fields.Date.add(today, days=days)}) for paper, days in papers],
                                    worker_ids=[(0, 0, {"name": who, "trade": trade, "document_ids": [(0, 0, {"name": "Site safety card", "expires_on": fields.Date.add(today, days=days)})]}) for who, trade, days in crew])
        make("contract_lift", "cafm.contract", name="Lift maintenance", contractor_id=contractors["lift"].id, start_on=fields.Date.subtract(today, days=200), end_on=fields.Date.add(today, days=165),
             value=5200, visits=4, site_ids=[(6, 0, site.ids)], service_ids=[(6, 0, [ref("service_lift")])], equipment_ids=[(6, 0, (machines["lift1"] | machines["lift2"]).ids)],
             includes="Four visits a year, calls day and night, small parts.")
        make("contract_fire", "cafm.contract", name="Fire alarm inspection", contractor_id=contractors["fire"].id, start_on=fields.Date.subtract(today, days=320), end_on=fields.Date.add(today, days=45),
             value=1800, visits=2, site_ids=[(6, 0, site.ids)], equipment_ids=[(6, 0, machines["fire"].ids)])
        for owner, name, days in (("lift1", "Lift certificate", 24), ("lift2", "Lift certificate", 210), ("gen", "Operating permit", 330)):
            env["cafm.document"].create({"equipment_id": machines[owner].id, "name": name, "number": "C-%s" % (4100 + days), "expires_on": fields.Date.add(today, days=days)})
        env["cafm.document"].create({"building_id": buildings["NT"].id, "name": "Fire safety certificate", "expires_on": fields.Date.add(today, days=140)})

        def at(days, index=0):
            """A moment in the working hours of that day, moved to the Friday before when it is a weekend."""
            day = fields.Date.subtract(today, days=days)
            day = fields.Date.subtract(day, days=max(day.weekday() - 4, 0))
            return env["cafm.order"]._clock_time(site, day, time(8 + index % 8, index * 7 % 60))

        def order(what, where, service, priority, days=0, hours=0, reported=None, **values):
            place = {"equipment_id": machines[where].id} if where in machines else {"space_id": spaces[where].id}
            return env["cafm.order"].create({"subject": what, "service_id": ref(service), "priority": priority, "reported_on": reported or now - timedelta(days=days, hours=hours), "team_id": team.id, **place, **values})

        # The past half year
        for index, (days, what, where, service, priority, in_time, hours, part, company_key, who) in enumerate(PAST):
            job = order(what, where, service, priority, reported=at(days, index), requester=who, source="qr" if index % 3 else "desk", **(
                {"contractor_id": contractors[company_key].id, "worker_ids": [(6, 0, contractors[company_key].worker_ids[:1].ids)]} if company_key else {"technician_id": people[index % len(people)].id}))
            end = job.complete_by - timedelta(minutes=25 + index * 4) if in_time else job.complete_by + timedelta(hours=20)
            if in_time and end <= job.reported_on:
                end = job.complete_by
            if hours:
                env["cafm.order.time"].create({"order_id": job.id, "user_id": job.technician_id.id, "start": end - timedelta(hours=hours), "end": end})
            if part:
                env["cafm.order.part"].create({"order_id": job.id, "product_id": parts[part].id, "quantity": 2 if part == "lamp" else 1}).action_use()
            start = max(job.reported_on, min(end - timedelta(hours=max(hours, 1)), job.respond_by - timedelta(minutes=20)))
            job.write({"state": "closed", "started_on": start, "responded_on": start, "done_on": end, "closed_on": end + timedelta(days=1), "work_done": "Checked, repaired and tested.", "answer": "fixed"})

        # Plans, with some visits already done
        me = people[:1]
        plans = {}
        for key, name, every, unit, service, checklist, lines, extra in (
                ("air", "Clean the filters", 3, "months", "service_air", "checklist_air", (("air1", 4), ("air2", 25), ("air3", 40)), {"part_ids": [(0, 0, {"product_id": parts["filter"].id, "quantity": 1})]}),
                ("gen", "Generator service", 6, "months", "service_electric", "checklist_generator", (("gen", 75),), {"by_meter": True, "every_meter": 250, "part_ids": [(0, 0, {"product_id": parts["oil"].id, "quantity": 1})]}),
                ("lift", "Lift visit", 3, "months", "service_lift", False, (("lift1", 33), ("lift2", 34)), {"contractor_id": contractors["lift"].id}),
                ("round", "Walk through the building", 2, "weeks", "service_fire", "checklist_round", (("NT", 9), ("SC", 12)), {})):
            plans[key] = make("plan_" + key, "cafm.plan", name=name, company_id=company.id, every=every, unit=unit, service_id=ref(service), checklist_id=ref(checklist) if checklist else False,
                              team_id=team.id, line_ids=[(0, 0, dict({"next_date": fields.Date.add(today, days=days)}, **({"equipment_id": machines[where].id} if where in machines else {"building_id": buildings[where].id})))
                                                         for where, days in lines], **extra)
        plans["gen"].line_ids.write({"next_meter": 1250})
        for key, days in (("air", 86), ("gen", 60), ("round", 47), ("round", 33), ("round", 19), ("round", 5), ("lift", 57)):
            for line in plans[key].line_ids:
                end = at(days, 3)
                visit = env["cafm.order"].create({
                    "subject": plans[key].name, "kind": "planned", "source": "plan", "requester": "Maintenance plan", "reported_on": end - timedelta(days=5), "service_id": plans[key].service_id.id,
                    "building_id": line.building_id.id, "equipment_id": line.equipment_id.id, "team_id": team.id, "plan_line_id": line.id, "complete_by": end + timedelta(days=-1 if days == 33 else 2),
                    **({"contractor_id": plans[key].contractor_id.id} if plans[key].contractor_id else {"technician_id": people[days % len(people)].id})})
                if visit.technician_id:
                    env["cafm.order.time"].create({"order_id": visit.id, "user_id": visit.technician_id.id, "start": end - timedelta(hours=1), "end": end})
                visit.write({"state": "closed", "started_on": end - timedelta(hours=1), "responded_on": end - timedelta(hours=1), "done_on": end, "closed_on": end, "work_done": "Checklist done, nothing special."})
                line.write({"done_on": end.date(), "order_id": visit.id})
        filters = plans["air"].line_ids._make_due()
        filters.write({"technician_id": me.id})

        # Today
        order("Meeting room is too warm", "air2", "service_air", "2", hours=2, requester="Priya Holm", phone="+00 555 0160", source="qr", description="It is 27 degrees in Meeting Room Heron. We have visitors at two.")
        order("No hot water", "SC12", "service_water", "2", hours=1, requester="J. Marlowe", phone="+00 555 0163", source="qr")
        order("Lamp above the stairs is out", "SCG01", "service_electric", "1", hours=5, requester="Corner Shop", source="qr", technician_id=people[-1:].id)
        order("Chair rail is loose", "NT201", "service_door", "0", days=1, requester="Priya Holm", technician_id=me.id)
        order("Water pressure drops in the morning", "pump1", "service_water", "2", days=1, requester="Reception", technician_id=me.id, part_ids=[(0, 0, {"product_id": parts["seal"].id, "quantity": 1})])
        busy = order("Air conditioner drips again", "air1", "service_air", "1", hours=6, requester="Omar Lindqvist", technician_id=people[-1:].id)
        env["cafm.order.time"].create({"order_id": busy.id, "user_id": people[-1:].id, "start": now - timedelta(minutes=50), "end": now - timedelta(minutes=10)})
        busy.write({"state": "progress", "started_on": now - timedelta(minutes=50), "responded_on": now - timedelta(minutes=50)})
        wait = order("Lift is slow to open", "lift2", "service_lift", "1", days=1, requester="T. Aldana", source="qr", contractor_id=contractors["lift"].id)
        wait._hold(env.ref("scidecs_cafm.hold_part"), "Door sensor ordered")
        wait.write({"started_on": now - timedelta(hours=3), "responded_on": now - timedelta(hours=3)})
        done = order("Tap in the kitchen drips", "SC21", "service_water", "1", hours=5, requester="T. Aldana", source="qr", technician_id=me.id)
        done.write({"state": "done", "started_on": now - timedelta(hours=3), "responded_on": now - timedelta(hours=3), "done_on": now - timedelta(hours=2), "work_done": "New seal, no more drips."})
        return site
