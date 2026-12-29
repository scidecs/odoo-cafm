# -*- coding: utf-8 -*-
"""An invented site in India to look around in. Every name, number, date and price here is made up. Prices are rupees, shown in the currency of the company."""
from datetime import time, timedelta

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError

from .cafm_place import MANAGER

MARK = "__cafm_example__"
QUIET = {"tracking_disable": True, "mail_create_nolog": True, "mail_create_nosubscribe": True, "mail_auto_subscribe_no_notify": True}

SPACES = [  # building, floor, code, name, type, seats, m2
    ("TA", 0, "001", "Reception", "type_shared", 8, 110), ("TA", 0, "002", "Cafeteria", "type_shared", 90, 240), ("TA", 1, "101", "Open Office East", "type_office", 64, 420),
    ("TA", 1, "102", "Meeting Room Neem", "type_meeting", 12, 36), ("TA", 1, "103", "Washroom, First Floor", "type_toilet", 0, 28), ("TA", 2, "201", "Open Office West", "type_office", 58, 390),
    ("TA", 2, "202", "Meeting Room Peepal", "type_meeting", 6, 22), ("TA", -1, "B01", "Plant Room", "type_plant", 0, 260), ("TA", -1, "B02", "Basement Parking", "type_parking", 0, 1900),
    ("RH", 0, "G01", "Entrance Lobby", "type_shared", 0, 60), ("RH", 0, "G02", "Clubhouse", "type_shared", 40, 150), ("RH", 0, "G03", "STP Room", "type_plant", 0, 85),
    ("RH", 1, "101", "Flat, 2 BHK", "type_home", 0, 78), ("RH", 1, "102", "Flat, 3 BHK", "type_home", 0, 92), ("RH", 2, "201", "Flat, 2 BHK", "type_home", 0, 78), ("RH", 2, "202", "Flat, 3 BHK", "type_home", 0, 92),
    ("AR", 0, "S01", "Bookshop", "type_shop", 0, 64), ("AR", 0, "S02", "Pharmacy", "type_shop", 0, 58), ("AR", 1, "F01", "Food Court", "type_shared", 120, 380),
]
MACHINES = [  # key, name, category, space, maker, model, years ago, warranty until in days, expected years, price, critical, meter
    ("air1", "Ductable AC, open office east", "category_air", "TA101", "Himvaya", "HV-11", 3, -400, 12, 265000, False, 0),
    ("air2", "Split AC, meeting rooms", "category_air", "TA102", "Himvaya", "HV-2", 1, 260, 10, 48000, False, 0),
    ("air3", "Air handling unit, Tower A", "category_air", "TAB01", "Himvaya", "AHU-80", 6, -1800, 18, 780000, True, 0),
    ("lift1", "Passenger lift, Tower A", "category_lift", "TA001", "Urdhvika", "UP-13", 6, -1500, 25, 2650000, True, 0),
    ("lift2", "Passenger lift, Residency", "category_lift", "RHG01", "Urdhvika", "UP-8", 4, -800, 25, 1980000, True, 0),
    ("gen", "DG set 250 kVA", "category_generator", "TAB01", "Urjavya", "UG-250", 6, -1400, 20, 2150000, True, 1236),
    ("pump1", "Water booster pump", "category_pump", "TAB01", "Jalnitya", "JP-4", 5, -1000, 10, 92000, True, 0),
    ("stp", "STP, Residency", "category_treatment", "RHG03", "Jalnitya", "STP-60", 4, -700, 15, 1850000, True, 0),
    ("wtp", "WTP with softener", "category_treatment", "TAB01", "Jalnitya", "WTP-10", 2, 90, 12, 640000, False, 0),
    ("fire", "Fire alarm panel", "category_fire", "TA001", "Agnisetu", "FA-16", 6, -1500, 15, 310000, True, 0),
    ("hydrant", "Fire pump and hydrants", "category_fire", "TAB01", "Agnisetu", "FP-55", 6, -1500, 20, 890000, True, 0),
]
PAST = [  # days ago, what, machine or space, kind of work, priority, in time, hours, part, contractor, who asked
    (170, "Lift stops between floors", "lift1", "service_lift", "2", True, 0, None, "lift", "Nikhil Rane"), (164, "AC is not cooling enough", "air1", "service_air", "1", True, 1.5, "filter", None, "Farah Siddiqui"),
    (158, "Light flickers above the desks", "TA201", "service_electric", "1", True, 0.75, "lamp", None, "Priya Nair"), (151, "Tap drips in the kitchen", "RH102", "service_water", "1", False, 1, "seal", None, "Flat 102"),
    (143, "Water pressure is low", "pump1", "service_water", "2", True, 2.5, "seal", None, "Reception"), (138, "Main door does not lock", "RH201", "service_door", "1", True, 0.5, None, None, "Flat 201"),
    (129, "AC drips on the carpet", "air1", "service_air", "2", True, 2, None, None, "Farah Siddiqui"), (121, "Lift door closes too fast", "lift2", "service_lift", "2", False, 0, None, "lift", "Flat 102"),
    (114, "Two lights are out in the lobby", "RHG01", "service_electric", "1", True, 0.5, "lamp", None, "Security desk"), (108, "Flush does not stop running", "TA103", "service_water", "1", True, 1, "seal", None, "Priya Nair"),
    (99, "AC does not start", "air2", "service_air", "1", True, 1.25, None, None, "Reception"), (92, "Socket without power", "TA101", "service_electric", "2", True, 1.5, None, None, "Farah Siddiqui"),
    (85, "Pump is loud", "pump1", "service_water", "2", False, 3, "seal", None, "Reception"), (77, "Balcony door does not close", "RH202", "service_door", "1", True, 1, None, None, "Flat 202"),
    (70, "AC is not cooling again", "air1", "service_air", "1", True, 2, "filter", None, "Farah Siddiqui"), (62, "Lift makes a grinding noise", "lift1", "service_lift", "2", True, 0, None, "lift", "Nikhil Rane"),
    (55, "Light switch is loose", "TA102", "service_electric", "1", True, 0.5, None, None, "Priya Nair"), (48, "Bad smell from the STP", "stp", "service_water", "2", True, 1.5, None, None, "Security desk"),
    (41, "Fault light on the alarm panel", "fire", "service_fire", "2", True, 1, None, None, "Reception"), (35, "AC smells", "air1", "service_air", "1", False, 1.75, "filter", None, "Farah Siddiqui"),
    (28, "Shutter is stuck", "ARS01", "service_door", "1", True, 0.75, None, None, "Bookshop"), (21, "Sink is blocked", "ARF01", "service_water", "1", True, 1, None, None, "Food Court"),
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

        site = make("site", "cafm.site", name="Tamarind Lane Park", code="EX-TL", company_id=company.id, street="14 Tamarind Lane", city="Pune", manager_id=self.env.user.id)
        team = make("team", "cafm.team", name="House Technicians", company_id=company.id, leader_id=people[:1].id, member_ids=[(6, 0, people.ids)], hour_cost=220)
        buildings, floors, spaces = {}, {}, {}
        for code, name, usage, area, year, levels in (
                ("TA", "Tower A", "office", 11800, "2018", (-1, 0, 1, 2)), ("RH", "Residency", "home", 6400, "2021", (0, 1, 2)), ("AR", "Arcade", "shop", 3100, "2021", (0, 1))):
            buildings[code] = env["cafm.building"].create({"name": name, "code": code, "site_id": site.id, "usage": usage, "area": area, "year_built": year})
            for level in levels:
                floors[code, level] = env["cafm.floor"].create({"building_id": buildings[code].id, "level": level, "name": {-1: "Basement", 0: "Ground Floor"}.get(level, "Floor %s" % level)})
        for building, level, code, name, kind, seats, area in SPACES:
            spaces[building + code] = env["cafm.space"].create({"name": name, "code": code, "building_id": buildings[building].id, "floor_id": floors[building, level].id,
                                                                "type_id": ref(kind), "seats": seats, "area": area, "state": "empty" if building + code == "RH202" else "used"})
        maker = make("supplier", "res.partner", name="Himvaya Cooling", is_company=True, city="Pune")
        machines = {}
        for key, name, category, space, brand, model, years, warranty, life, price, critical, meter in MACHINES:
            place = spaces[space]
            machines[key] = env["cafm.equipment"].create({
                "name": name, "category_id": ref(category), "building_id": place.building_id.id, "floor_id": place.floor_id.id, "space_id": place.id, "maker": brand, "model": model,
                "serial": "%s-%04d" % (model.replace("-", ""), 1000 + 37 * len(machines)), "supplier_id": maker.id if brand == "Himvaya" else False, "critical": critical,
                "installed_on": fields.Date.subtract(today, years=years), "warranty_until": fields.Date.add(today, days=warranty), "expected_years": life, "price": price, "has_meter": bool(meter)})
        for days, value in ((60, 1098), (30, 1171), (2, 1236)):
            env["cafm.meter"].create({"equipment_id": machines["gen"].id, "read_on": now - timedelta(days=days), "value": value})

        parts = {}
        for key, name, cost in (("filter", "AC filter 60 x 60", 850), ("lamp", "LED tube 4 ft", 240), ("seal", "Seal set for taps and pumps", 180), ("oil", "DG set oil, 10 l", 3400)):
            parts[key] = make("part_" + key, "product.product", name=name, standard_price=cost, company_id=company.id, purchase_ok=True, sale_ok=False)
        contractors, workers = {}, {}
        for key, name, phone, service, papers, crew in (
                ("lift", "Urdhvika Lifts", "+91 00000 00142", "service_lift", (("Liability insurance", 190), ("Contractor licence", 420)), (("Suresh Gaikwad", "Lift technician", 420), ("Imran Pathan", "Lift technician", 210))),
                ("fire", "Agnisetu Fire Safety", "+91 00000 00177", "service_fire", (("Liability insurance", 18),), (("Kavita Jadhav", "Fire alarm technician", 300),)),
                ("clean", "Svachhika Housekeeping", "+91 00000 00119", "service_clean", (("Liability insurance", -6),), (("Lata Shinde", "Supervisor", 90),))):
            partner = make("contact_" + key, "res.partner", name=name, is_company=True, phone=phone, city="Pune")
            contractors[key] = make("contractor_" + key, "cafm.contractor", partner_id=partner.id, company_id=company.id, service_ids=[(6, 0, [ref(service)])], emergency_phone=phone,
                                    document_ids=[(0, 0, {"name": paper, "issued_on": fields.Date.subtract(today, days=300), "expires_on": fields.Date.add(today, days=days)}) for paper, days in papers],
                                    worker_ids=[(0, 0, {"name": who, "trade": trade, "document_ids": [(0, 0, {"name": "Site safety card", "expires_on": fields.Date.add(today, days=days)})]}) for who, trade, days in crew])
        make("contract_lift", "cafm.contract", name="Lift AMC", cover="labour", contractor_id=contractors["lift"].id, start_on=fields.Date.subtract(today, days=200), end_on=fields.Date.add(today, days=165),
             value=186000, visits=4, site_ids=[(6, 0, site.ids)], service_ids=[(6, 0, [ref("service_lift")])], equipment_ids=[(6, 0, (machines["lift1"] | machines["lift2"]).ids)],
             includes="Four visits a year, calls day and night. Parts are charged.")
        make("contract_fire", "cafm.contract", name="Fire system AMC, comprehensive", cover="full", contractor_id=contractors["fire"].id, start_on=fields.Date.subtract(today, days=320), end_on=fields.Date.add(today, days=45),
             value=74000, visits=2, site_ids=[(6, 0, site.ids)], equipment_ids=[(6, 0, (machines["fire"] | machines["hydrant"]).ids)], includes="Two visits a year, repairs and parts.")
        for owner, name, days in (("lift1", "Lift certificate", 24), ("lift2", "Lift certificate", 210), ("gen", "DG set approval", 330), ("stp", "STP consent", 75)):
            env["cafm.document"].create({"equipment_id": machines[owner].id, "name": name, "number": "C-%s" % (4100 + days), "expires_on": fields.Date.add(today, days=days)})
        # Names and dates are only examples. The app knows no legal rules: users enter what applies to them.
        env["cafm.document"].create({"building_id": buildings["TA"].id, "name": "Fire NOC", "expires_on": fields.Date.add(today, days=140)})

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
                ("gen", "DG set service", 6, "months", "service_electric", "checklist_generator", (("gen", 75),), {"by_meter": True, "every_meter": 250, "part_ids": [(0, 0, {"product_id": parts["oil"].id, "quantity": 1})]}),
                ("lift", "Lift visit", 3, "months", "service_lift", False, (("lift1", 33), ("lift2", 34)), {"contractor_id": contractors["lift"].id}),
                ("round", "Walk through the building", 2, "weeks", "service_fire", "checklist_round", (("TA", 9), ("RH", 12), ("AR", 15)), {}),
                ("plant", "STP and WTP round", 1, "weeks", "service_water", "checklist_treatment", (("stp", 6), ("wtp", 7)), {})):
            plans[key] = make("plan_" + key, "cafm.plan", name=name, company_id=company.id, every=every, unit=unit, service_id=ref(service), checklist_id=ref(checklist) if checklist else False,
                              team_id=team.id, line_ids=[(0, 0, dict({"next_date": fields.Date.add(today, days=days)}, **({"equipment_id": machines[where].id} if where in machines else {"building_id": buildings[where].id})))
                                                         for where, days in lines], **extra)
        plans["gen"].line_ids.write({"next_meter": 1250})
        for key, days in (("air", 86), ("gen", 60), ("round", 47), ("round", 33), ("round", 19), ("round", 5), ("plant", 8), ("plant", 1), ("lift", 57)):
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
        order("Meeting room is too warm", "air2", "service_air", "2", hours=2, requester="Priya Nair", phone="+91 00000 00160", source="qr", description="It is 29 degrees in Meeting Room Neem. We have visitors at two.")
        order("No water in the kitchen", "RH102", "service_water", "2", hours=1, requester="Flat 102", phone="+91 00000 00163", source="qr")
        order("Light above the stairs is out", "RHG01", "service_electric", "1", hours=5, requester="Security desk", source="qr", technician_id=people[-1:].id)
        order("Shutter needs oil", "ARS02", "service_door", "0", days=1, requester="Pharmacy", technician_id=me.id)
        order("Water pressure drops in the morning", "pump1", "service_water", "2", days=1, requester="Reception", technician_id=me.id, part_ids=[(0, 0, {"product_id": parts["seal"].id, "quantity": 1})])
        busy = order("AC drips again", "air1", "service_air", "1", hours=6, requester="Farah Siddiqui", technician_id=people[-1:].id)
        env["cafm.order.time"].create({"order_id": busy.id, "user_id": people[-1:].id, "start": now - timedelta(minutes=50), "end": now - timedelta(minutes=10)})
        busy.write({"state": "progress", "started_on": now - timedelta(minutes=50), "responded_on": now - timedelta(minutes=50)})
        wait = order("Lift is slow to open", "lift2", "service_lift", "1", days=1, requester="Flat 201", source="qr", contractor_id=contractors["lift"].id)
        wait._hold(env.ref("scidecs_cafm.hold_part"), "Door sensor ordered")
        wait.write({"started_on": now - timedelta(hours=3), "responded_on": now - timedelta(hours=3)})
        done = order("Tap in the kitchen drips", "RH201", "service_water", "1", hours=5, requester="Flat 201", source="qr", technician_id=me.id)
        done.write({"state": "done", "started_on": now - timedelta(hours=3), "responded_on": now - timedelta(hours=3), "done_on": now - timedelta(hours=2), "work_done": "New seal, no more drips."})
        return site
