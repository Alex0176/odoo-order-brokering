# Copyright 2026 Biricon IT Services GmbH
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
{
    "name": "Order Brokering",
    "summary": "Broker orders between customers and suppliers: one case links request, quotes, orders, confirmations, invoices and margin",
    "version": "19.0.1.0.4",
    "category": "Sales/Sales",
    "author": "Biricon IT Services GmbH",
    "website": "https://github.com/Alex0176/odoo-order-brokering",
    "license": "LGPL-3",
    "depends": ["sale_management", "purchase", "sale_stock", "purchase_stock", "account", "mail"],
    "data": [
        "security/order_brokering_security.xml",
        "security/ir.model.access.csv",
        "views/brokering_case_views.xml",
        "views/brokering_config_views.xml",
        "views/inherited_views.xml",
        "wizard/brokering_sale_wizard_views.xml",
        "wizard/brokering_case_mail_wizard_views.xml",
        "report/report_brokering_delivery_note.xml",
        "report/report_sale_revision.xml",
        "views/menus.xml",
        "data/order_brokering_data.xml",
    ],
    "demo": ["data/order_brokering_demo.xml"],
    "post_init_hook": "post_init_hook",
    "installable": True,
    "application": True,
}
