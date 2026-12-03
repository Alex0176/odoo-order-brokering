from odoo import api, fields, models


class StockPicking(models.Model):
    _inherit = "stock.picking"

    brokering_case_id = fields.Many2one(
        "brokering.case",
        string="Case",
        compute="_compute_brokering_case_id",
        search="_search_brokering_case_id",
    )

    @api.depends("sale_id.brokering_case_id", "purchase_id.brokering_case_id")
    def _compute_brokering_case_id(self):
        for picking in self:
            picking.brokering_case_id = picking.sale_id.brokering_case_id or picking.purchase_id.brokering_case_id

    def _search_brokering_case_id(self, operator, value):
        if operator not in ("=", "in", "!=", "not in"):
            return [("id", "=", 0)]
        sale = self.env["sale.order"].search([("brokering_case_id", operator, value)])
        purchase = self.env["purchase.order"].search([("brokering_case_id", operator, value)])
        return ["|", ("sale_id", "in", sale.ids), ("purchase_id", "in", purchase.ids)]
