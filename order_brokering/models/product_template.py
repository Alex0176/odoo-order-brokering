from odoo import fields, models


class ProductTemplate(models.Model):
    _inherit = "product.template"

    brokering_manufacturer = fields.Char(string="Manufacturer")
    brokering_model = fields.Char(string="Type / model")
