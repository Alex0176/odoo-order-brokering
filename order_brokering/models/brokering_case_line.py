from odoo import api, fields, models


class BrokeringCaseLine(models.Model):
    _name = "brokering.case.line"
    _description = "Case request line"
    _order = "sequence, id"

    case_id = fields.Many2one("brokering.case", required=True, ondelete="cascade", index=True)
    sequence = fields.Integer(default=10)
    display_type = fields.Selection([("line_section", "Section"), ("line_note", "Note")], default=False)
    product_id = fields.Many2one("product.product", string="Item")
    name = fields.Text(
        string="Description",
        compute="_compute_name",
        store=True,
        readonly=False,
        help="Free text to define the item exactly.",
    )
    manufacturer = fields.Char(related="product_id.brokering_manufacturer", string="Manufacturer")
    model_type = fields.Char(related="product_id.brokering_model", string="Type")
    quantity = fields.Float(default=1.0, digits="Product Unit")
    uom_id = fields.Many2one(
        "uom.uom", string="Unit", compute="_compute_uom_id", store=True, readonly=False
    )

    @api.depends("product_id")
    def _compute_name(self):
        for line in self:
            if line.product_id and not line.name:
                line.name = line.product_id.display_name

    @api.depends("product_id")
    def _compute_uom_id(self):
        for line in self:
            if line.product_id:
                line.uom_id = line.product_id.uom_id
            elif not line.uom_id:
                line.uom_id = False
