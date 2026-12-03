import base64

from odoo import api, fields, models
from odoo.exceptions import UserError


class SaleOrder(models.Model):
    _inherit = "sale.order"

    brokering_case_id = fields.Many2one(
        "brokering.case", string="Case", copy=False, index="btree_not_null", ondelete="restrict"
    )
    brokering_revision = fields.Integer(string="Revision", default=0, copy=False, readonly=True)
    brokering_revision_date = fields.Datetime(string="Revision date", copy=False, readonly=True)

    def _prepare_invoice(self):
        values = super()._prepare_invoice()
        if self.brokering_case_id:
            values["brokering_case_id"] = self.brokering_case_id.id
        return values

    def action_confirm(self):
        res = super().action_confirm()
        self.brokering_case_id.filtered(lambda c: c.state != "cancelled")._advance("ordered")
        return res

    def action_open_brokering_case(self):
        self.ensure_one()
        return self.brokering_case_id._get_records_action()

    # ------------------------------------------------------------------ revision
    def _brokering_archive_pdf(self):
        """Attach the current quotation as PDF before it is changed (the old version stays traceable)."""
        self.ensure_one()
        pdf, _fmt = self.env["ir.actions.report"]._render_qweb_pdf("sale.action_report_saleorder", [self.id])
        rev = self.brokering_revision
        suffix = "Rev%s" % rev if rev else "original"
        name = "%s_%s.pdf" % (self.name.replace("/", "-"), suffix)
        return self.env["ir.attachment"].create(
            {
                "name": name,
                "type": "binary",
                "datas": base64.b64encode(pdf),
                "res_model": "sale.order",
                "res_id": self.id,
                "mimetype": "application/pdf",
            }
        )

    def _brokering_start_revision(self, note=None):
        self.ensure_one()
        if self.state in ("sale", "done"):
            raise UserError(
                self.env._("The confirmed order %s cannot be revised. Cancel it or create a new quotation.", self.name)
            )
        attachment = self._brokering_archive_pdf()
        self.write(
            {
                "brokering_revision": self.brokering_revision + 1,
                "brokering_revision_date": fields.Datetime.now(),
            }
        )
        if self.state == "sent":
            self.state = "draft"
        self.message_post(
            body=self.env._(
                "Revision %(rev)s of the quotation. The previous version is archived as %(file)s.%(note)s",
                rev=self.brokering_revision,
                file=attachment.name,
                note=(" " + note) if note else "",
            ),
            attachment_ids=attachment.ids,
        )


class SaleOrderLine(models.Model):
    _inherit = "sale.order.line"

    brokering_po_line_id = fields.Many2one(
        "purchase.order.line", string="Supplier line", copy=False, ondelete="set null", index="btree_not_null"
    )
    brokering_markup = fields.Float(string="Markup (%)", copy=False)
    brokering_manual_price = fields.Boolean(
        string="Price set manually",
        copy=False,
        help="A manually entered price is never overwritten when prices are recalculated from the supplier quotation.",
    )

    def write(self, vals):
        manual = self.browse()
        if "price_unit" in vals and not self.env.context.get("brokering_keep_manual"):
            manual = self.filtered(
                lambda l: l.brokering_po_line_id and abs((l.price_unit or 0.0) - (vals["price_unit"] or 0.0)) > 1e-9
            )
        res = super().write(vals)
        if manual:
            manual.with_context(brokering_keep_manual=True).write({"brokering_manual_price": True})
        return res
