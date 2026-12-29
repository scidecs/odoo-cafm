# -*- coding: utf-8 -*-
{
    "name": "CAFM Facility Management",
    "summary": "QR requests, work orders, planned maintenance and contractors",
    "description": """
CAFM Facility Management
========================
QR requests, work orders, planned maintenance and contractors. Free, for Odoo 17, 18, 19 and 20, Community and Enterprise.
""",
    "version": "19.0.1.0.0",
    "category": "Services",
    "author": "Scidecs",
    "maintainer": "Scidecs",
    "website": "https://www.scidecs.com/contact?source=odoo-store-cafm",
    "support": "hello@scidecs.com",
    "license": "LGPL-3",
    "depends": ["base", "web", "mail", "resource", "product", "stock", "purchase"],
    "data": [
        "security/ir.model.access.csv",
        "security/ir_rule_data.xml",
        "views/menus.xml",
        "data/scidecs_usage_data.xml",
    ],
    "images": ["static/description/cover.png"],
    "application": True,
    "installable": True,
    "auto_install": False,
}
