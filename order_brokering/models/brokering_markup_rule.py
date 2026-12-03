from odoo import api, fields, models


class BrokeringMarkupRule(models.Model):
    _name = "brokering.markup.rule"
    _description = "Markup tier"
    _order = "min_amount desc, id"

    company_id = fields.Many2one(
        "res.company", required=True, default=lambda self: self.env.company, ondelete="cascade"
    )
    min_amount = fields.Float(
        string="From supplier total",
        help="The tier applies when the untaxed supplier total reaches this amount.",
    )
    percent = fields.Float(string="Markup (%)", required=True)
    currency_id = fields.Many2one(related="company_id.currency_id")

    @api.model
    def _percent_for(self, company, amount):
        """Markup percent for an untaxed supplier total: highest matching tier or the default."""
        rules = self.sudo().search(
            [("company_id", "=", company.id), ("min_amount", "<=", amount)], order="min_amount desc", limit=1
        )
        return rules.percent if rules else company.brokering_default_markup
