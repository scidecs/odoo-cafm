# -*- coding: utf-8 -*-
{
    "name": "CAFM Facility Management",
    "summary": "QR requests, work orders, planned maintenance and contractors",
    "description": """
CAFM Facility Management
========================
Buildings, spaces and equipment, requests by QR code, work orders with targets in working hours, planned maintenance by date
and meter, a phone page for technicians, contractors with AMC contracts and papers, parts from stock,
and costs by building. For office parks, malls, hospitals and housing societies.
Free, for Odoo 17, 18, 19 and 20, Community and Enterprise.

What this app sends: nothing, until an administrator allows it. It then sends Scidecs, once a day and after an update,
an install ID, the Odoo address, company names and country, Odoo and app versions, user counts, record counts for this app and an alert contact if you entered one.
Never buildings, equipment, people, requests, photos, contracts or amounts. Scidecs may look up public information about your company to understand who uses its apps.
Privacy policy: www.scidecs.com/privacy
""",
    "version": "18.0.1.0.1",
    "category": "Services",
    "author": "Scidecs",
    "maintainer": "Scidecs",
    "website": "https://www.scidecs.com/contact?source=odoo-store-cafm",
    "support": "hello@scidecs.com",
    "license": "LGPL-3",
    "depends": ["base", "web", "mail", "resource", "product", "stock", "purchase"],
    "data": [
        "security/groups.xml",
        "security/ir.model.access.csv",
        "security/ir_rule_data.xml",
        "data/cafm_data.xml",
        "report/cafm_reports.xml",
        "views/web_pages.xml",
        "views/cafm_order_views.xml",
        "views/cafm_place_views.xml",
        "views/cafm_plan_views.xml",
        "views/cafm_setup_views.xml",
        "views/menus.xml",
        "data/scidecs_usage_data.xml",
    ],
    "demo": ["demo/cafm_demo.xml"],
    "images": ["static/description/cover.png"],
    "application": True,
    "installable": True,
    "auto_install": False,
}
