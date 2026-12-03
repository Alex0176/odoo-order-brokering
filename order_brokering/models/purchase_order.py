from odoo import api, fields, models
from odoo.exceptions import ValidationError


class PurchaseOrder(models.Model):
    _inherit = "purchase.order"

    brokering_case_id = fields.Many2one(
        "brokering.case", string="Case", copy=False, index="btree_not_null", ondelete="restrict"
    )

    @api.constrains("brokering_case_id", "state")
    def _check_single_rfq(self):
        for order in self.filtered("brokering_case_id"):
            case = order.brokering_case_id
            if case.type_id.single_rfq and len(case._active_purchase_orders()) > 1:
                raise ValidationError(
                    self.env._("Case %s already has a supplier request. Only one is allowed per case.", case.name)
                )

    def _prepare_invoice(self):
        values = super()._prepare_invoice()
        if self.brokering_case_id:
            values["brokering_case_id"] = self.brokering_case_id.id
        return values

    def button_confirm(self):
        res = super().button_confirm()
        for order in self.filtered("brokering_case_id"):
            if order.brokering_case_id.sale_order_ids:
                order.brokering_case_id._advance("ordered")
        return res

    def action_create_customer_quotation(self):
        """Open the wizard that creates, updates or revises the customer quotation of this request."""
        self.ensure_one()
        if not self.brokering_case_id:
            raise ValidationError(self.env._("This purchase order does not belong to a case."))
        action = self.env["ir.actions.actions"]._for_xml_id("order_brokering.action_brokering_sale_wizard")
        action["context"] = {"default_purchase_order_id": self.id}
        return action

    def action_open_brokering_case(self):
        self.ensure_one()
        return self.brokering_case_id._get_records_action()
