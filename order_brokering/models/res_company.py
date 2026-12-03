from odoo import fields, models


class ResCompany(models.Model):
    _inherit = "res.company"

    brokering_default_workshop_id = fields.Many2one(
        "res.partner",
        string="Default supplier",
        help="Supplier proposed on new cases. Can be changed on every case.",
    )
    brokering_rounding = fields.Float(
        string="Price rounding step",
        default=0.10,
        help="Customer unit prices are rounded to this step (for example 0.10).",
    )
    brokering_rounding_method = fields.Selection(
        [("HALF-UP", "Nearest"), ("UP", "Up"), ("DOWN", "Down")],
        string="Rounding method",
        default="HALF-UP",
    )
    brokering_default_markup = fields.Float(
        string="Default markup (%)",
        default=15.0,
        help="Used when no markup tier matches the supplier total.",
    )
    brokering_markup_rule_ids = fields.One2many(
        "brokering.markup.rule", "company_id", string="Markup tiers"
    )
