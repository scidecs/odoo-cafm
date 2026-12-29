# -*- coding: utf-8 -*-
"""Small shims so one code base installs on Odoo 17, 18, 19 and 20."""
from odoo import _
import base64
from datetime import timedelta, timezone as fixed_timezone

from odoo import models, release
from odoo.exceptions import AccessError

ODOO_MAJOR = int(str(release.version_info[0]).split("~")[-1].split(".")[0])

# Odoo 19+ ignores ``_sql_constraints``; ``models.Constraint`` does not exist on
# Odoo 18. Both forms yield the same PostgreSQL constraint name.
HAS_CONSTRAINT = hasattr(models, "Constraint")

# ``type='json'`` is a deprecated alias of ``jsonrpc`` since Odoo 19.
JSON_ROUTE = "jsonrpc" if ODOO_MAJOR >= 19 else "json"


def sql_constraints(namespace, *specs):
    """Declare ``(key, definition, message)`` constraints in a model body."""
    if HAS_CONSTRAINT:
        for key, definition, message in specs:
            namespace["_%s" % key] = models.Constraint(definition, message)
    else:
        namespace["_sql_constraints"] = [tuple(spec) for spec in specs]


def has_field(env, model, field):
    return field in env[model]._fields


# The groups given to a user directly.
OWN_GROUPS_FIELD = "group_ids" if ODOO_MAJOR >= 19 else "groups_id"

# The decimal precision of quantities was renamed in Odoo 19.
QTY_DIGITS = "Product Unit" if ODOO_MAJOR >= 19 else "Product Unit of Measure"

# Odoo 20 draws icons with another font, under other names.
NEW_ICONS = {"fa-wrench": "build", "fa-cogs": "settings", "fa-shopping-cart": "shopping_cart", "fa-building-o": "apartment", "fa-calendar": "calendar_month",
             "fa-file-text-o": "description", "fa-users": "group", "fa-tachometer": "speed", "fa-cube": "meeting_room"} if ODOO_MAJOR >= 20 else {}


def file_value(data):
    """Bytes as the value of a file or picture field. Odoo 20 has a type of its own for it, before that it was base64."""
    if ODOO_MAJOR >= 20:
        from odoo.tools.binary import BinaryBytes
        return BinaryBytes(data)
    return base64.b64encode(data)


def use_new_icons(arch):
    for button in arch.xpath("//button[@icon]"):
        button.set("icon", NEW_ICONS.get(button.get("icon"), button.get("icon")))


def refuse_values(records, vals, protected=()):
    """Odoo lets anyone with write access store a value in a field that is normally worked out, such as a total.
    Refuse those, and the ones only the app's own steps may set."""
    for name in vals:
        field = records._fields.get(name)
        if field and (name in protected or field.related or (field.compute and field.readonly)):
            raise AccessError(_("%s can't be typed in. The app fills it in.", field._description_string(records.env)))


def drop_empty_chatter(vals):
    """Odoo 17 sends the lists of the message area with every new record, also when they are empty. Values in them stay, and are refused."""
    def empty(value):
        return not value or (isinstance(value, (list, tuple)) and all(command and (command[0] == 5 or (command[0] == 6 and not command[2])) for command in value))
    for name in [name for name in vals if name.startswith(("message_", "activity_")) and empty(vals[name])]:
        vals.pop(name)


def without_defaults(records, names):
    """``default_...`` keys in the context of a call are values too: drop those for ``names`` and for worked out fields."""
    def allowed(key):
        field = records._fields.get(key[8:]) if key.startswith("default_") else None
        return not field or not (key[8:] in names or field.related or (field.compute and field.readonly))
    context = records.env.context
    if all(allowed(key) for key in context):
        return records
    return records.with_context({key: value for key, value in context.items() if allowed(key)})


def check_access(records, operation):
    """Raise ``AccessError`` when the user may not do ``operation`` on ``records``."""
    if ODOO_MAJOR >= 18:
        records.check_access(operation)
    else:
        records.check_access_rights(operation)
        records.check_access_rule(operation)


def can_read(records, user):
    try:
        check_access(records.with_user(user).sudo(False), "read")
    except AccessError:
        return False
    return True


def add_todo(record, users, summary, deadline):
    """A to-do for the first of ``users`` who may open the record."""
    company = record.company_id
    for user in users:
        if user.active and not user.share and company in user.company_ids and can_read(record.with_context(allowed_company_ids=company.ids), user):
            return record.activity_schedule("mail.mail_activity_data_todo", date_deadline=deadline, user_id=user.id, summary=summary)
    return record.env["mail.activity"]


def aggregator(value):
    """How lists add a column up: ``aggregator`` was called ``group_operator`` on Odoo 17."""
    return {"aggregator" if ODOO_MAJOR >= 18 else "group_operator": value}


def is_stocked(product):
    return product.is_storable if "is_storable" in product._fields else product.type == "product"


def storable_values(env):
    """Values of a stocked product; up to Odoo 17 it was a product type of its own."""
    return {"type": "consu", "is_storable": True} if has_field(env, "product.template", "is_storable") else {"detailed_type": "product"}


def move_uom_field(env):
    """``product_uom`` on stock.move was renamed ``uom_id`` in Odoo 20."""
    return "product_uom" if "product_uom" in env["stock.move"]._fields else "uom_id"


# ---------------------------------------------------------------------- working hours
# Browsers still report these old names, and some servers know only the new ones.
OLD_ZONES = {
    "Asia/Calcutta": "Asia/Kolkata", "Asia/Katmandu": "Asia/Kathmandu", "Asia/Rangoon": "Asia/Yangon", "Asia/Saigon": "Asia/Ho_Chi_Minh", "Asia/Dacca": "Asia/Dhaka",
    "Europe/Kiev": "Europe/Kyiv", "America/Buenos_Aires": "America/Argentina/Buenos_Aires", "Atlantic/Faeroe": "Atlantic/Faroe",
}


def _load_zone(name):
    if ODOO_MAJOR >= 20:
        from zoneinfo import ZoneInfo
        return ZoneInfo(name)
    import pytz
    return pytz.timezone(name)


def zone(name):
    """The kind of time zone object this Odoo version works with. A name this server doesn't know counts as UTC, as in Odoo itself."""
    for known in (name, OLD_ZONES.get(name)):
        if known:
            try:
                return _load_zone(known)
            except (KeyError, ValueError, OSError):  # both libraries raise a KeyError for an unknown name
                continue
    return _load_zone("UTC")


def to_local(moment, tz_name):
    """An Odoo datetime (naive, UTC) at the clock of ``tz_name``."""
    return moment.replace(tzinfo=fixed_timezone.utc).astimezone(zone(tz_name))


def to_utc(moment):
    return moment.astimezone(fixed_timezone.utc).replace(tzinfo=None)


def _working_intervals(calendar, start, end, tz_name):
    """[(start, end)] of working time in UTC, days off taken out. Days off of other companies than the current one don't count."""
    low, high = to_local(start, tz_name), to_local(end, tz_name)
    extra = {} if ODOO_MAJOR >= 20 else {"tz": zone(tz_name)}
    free = ("time_type", "=", "leave") if has_field(calendar.env, "resource.calendar.leaves", "time_type") else ("count_as", "=", "absence")
    domain = [free, ("company_id", "in", (False, calendar.env.company.id))]
    return sorted((to_utc(a), to_utc(b)) for a, b, _meta in calendar._work_intervals_batch(low, high, domain=domain, **extra)[False])


def add_working_hours(calendar, start, hours, tz_name):
    """When ``hours`` of working time have passed since ``start``. ``None`` if the calendar has no such time within a year."""
    left = timedelta(hours=hours)
    for week in range(53):
        low = start + timedelta(days=7 * week)
        for a, b in _working_intervals(calendar, low, low + timedelta(days=7), tz_name):
            if b - a >= left:
                return a + left
            left -= b - a
    return None


def working_hours_between(calendar, start, end, tz_name):
    if end <= start:
        return 0.0
    return sum((b - a).total_seconds() for a, b in _working_intervals(calendar, start, end, tz_name)) / 3600.0
