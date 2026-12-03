from odoo import api, fields, models


class AccountMove(models.Model):
    _inherit = "account.move"

    brokering_case_id = fields.Many2one(
        "brokering.case", string="Case", copy=True, index="btree_not_null", tracking=False
    )

    def _post(self, soft=True):
        posted = super()._post(soft=soft)
        posted.brokering_case_id._check_invoiced()
        return posted

    def action_open_brokering_case(self):
        self.ensure_one()
        return self.brokering_case_id._get_records_action()
