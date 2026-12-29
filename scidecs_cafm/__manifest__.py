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
""",
    "version": "17.0.1.0.0",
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
