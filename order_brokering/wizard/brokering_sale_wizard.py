from odoo import api, fields, models
from odoo.exceptions import UserError


class BrokeringSaleWizard(models.TransientModel):
    _name = "brokering.sale.wizard"
    _description = "Create or revise the customer quotation"

    purchase_order_id = fields.Many2one("purchase.order", required=True, readonly=True)
    case_id = fields.Many2one(related="purchase_order_id.brokering_case_id")
    sale_order_id = fields.Many2one(
        "sale.order",
        string="Existing quotation",
        domain="[('brokering_case_id', '=', case_id), ('state', '!=', 'cancel')]",
    )
    mode = fields.Selection(
        [
            ("new", "New customer quotation"),
            ("update", "Update prices and items of the quotation"),
            ("revise", "Revision (same number, previous version archived)"),
        ],
        default="new",
    )
    markup_percent = fields.Float(string="Markup (%)")
    note = fields.Char(string="Revision note", help="Shown in the chatter next to the archived version.")

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        po = self.env["purchase.order"].browse(res.get("purchase_order_id"))
        case = po.brokering_case_id
        if case:
            orders = case._active_sale_orders()
            res["sale_order_id"] = orders[-1].id if orders else False
            res["mode"] = "revise" if orders else "new"
            res["markup_percent"] = case.markup_percent
        return res

    @api.onchange("sale_order_id")
    def _onchange_sale_order_id(self):
        if self.mode == "new" and self.sale_order_id:
            self.mode = "revise"

    # ------------------------------------------------------------------
    def _line_values(self, pol, case):
        price = case._round_price(pol.price_unit * (1.0 + self.markup_percent / 100.0))
        vals = {
            "name": pol.name,
            "product_uom_qty": pol.product_qty,
            "price_unit": price,
            "brokering_po_line_id": pol.id,
            "brokering_markup": self.markup_percent,
        }
        if pol.product_id:
            vals["product_id"] = pol.product_id.id
        if pol.product_uom_id:
            vals["product_uom_id"] = pol.product_uom_id.id
        return vals

    def _source_lines(self):
        return self.purchase_order_id.order_line.filtered(lambda l: not l.display_type)

    def _new_order(self):
        case = self.case_id
        lines = [(0, 0, self._line_values(pol, case)) for pol in self._source_lines()]
        values = {
            "partner_id": case.partner_id.id,
            "company_id": case.company_id.id,
            "client_order_ref": case.customer_ref,
            "origin": case.name,
            "brokering_case_id": case.id,
            "order_line": lines,
        }
        if case.type_id.sale_fiscal_position_id:
            values["fiscal_position_id"] = case.type_id.sale_fiscal_position_id.id
        order = self.env["sale.order"].with_context(brokering_keep_manual=True).create(values)
        case._advance("quoted_customer")
        case.message_post(body=self.env._("Customer quotation %s created from %s.", order.name, self.purchase_order_id.name))
        return order

    def _update_order(self, order):
        case = self.case_id
        manual_kept = []
        order = order.with_context(brokering_keep_manual=True)
        existing = {line.brokering_po_line_id.id: line for line in order.order_line if line.brokering_po_line_id}
        for pol in self._source_lines():
            vals = self._line_values(pol, case)
            line = existing.get(pol.id)
            if line:
                if line.brokering_manual_price:
                    vals.pop("price_unit")
                    manual_kept.append(line.name.split("\n")[0])
                vals.pop("brokering_po_line_id")
                line.write(vals)
            else:
                order.write({"order_line": [(0, 0, vals)]})
        return manual_kept

    def action_confirm(self):
        self.ensure_one()
        if not self.case_id:
            raise UserError(self.env._("The purchase order does not belong to a case."))
        if self.mode == "new" or not self.sale_order_id:
            order = self._new_order()
        else:
            order = self.sale_order_id
            if self.mode == "revise":
                order._brokering_start_revision(self.note)
            elif order.state in ("sale", "done"):
                raise UserError(self.env._("The confirmed order %s cannot be changed here.", order.name))
            manual_kept = self._update_order(order)
            body = self.env._("Prices and items updated from supplier request %s.", self.purchase_order_id.name)
            if manual_kept:
                body += " " + self.env._("Manually set prices were kept: %s.", ", ".join(manual_kept))
            order.message_post(body=body)
            self.case_id._advance("quoted_customer")
        return order._get_records_action()
