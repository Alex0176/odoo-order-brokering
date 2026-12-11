import base64

from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.tools import float_compare, float_round

STATES = [
    ("draft", "New"),
    ("shipment", "Delivery note / shipment"),
    ("requested", "Requested"),
    ("quoted_supplier", "Supplier quotation"),
    ("quoted_customer", "Customer quotation"),
    ("ordered", "Ordered"),
    ("confirmed_supplier", "Supplier confirmation"),
    ("confirmed_customer", "Customer confirmation"),
    ("invoiced", "Invoiced"),
    ("cancelled", "Cancelled"),
]
STATE_ORDER = [key for key, _label in STATES]


class BrokeringCase(models.Model):
    _name = "brokering.case"
    _description = "Brokering case"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "id desc"

    name = fields.Char(string="Number", default="/", copy=False, readonly=True, index=True, tracking=True)
    type_id = fields.Many2one(
        "brokering.case.type", string="Type", required=True, tracking=True, index=True
    )
    company_id = fields.Many2one("res.company", required=True, default=lambda self: self.env.company)
    currency_id = fields.Many2one(related="company_id.currency_id")
    partner_id = fields.Many2one("res.partner", string="Customer", required=True, tracking=True, index=True)
    supplier_id = fields.Many2one(
        "res.partner",
        string="Supplier",
        tracking=True,
        default=lambda self: self.env.company.brokering_default_workshop_id,
    )
    customer_ref = fields.Char(string="Customer reference", tracking=True)
    state = fields.Selection(STATES, string="Status", default="draft", tracking=True, required=True, copy=False, index=True)
    has_shipment_step = fields.Boolean(related="type_id.has_shipment_step")
    note = fields.Html(string="Internal note")
    line_ids = fields.One2many("brokering.case.line", "case_id", string="Request", copy=True)

    shipping_mode = fields.Selection(
        [("direct", "Directly to the supplier"), ("via_us", "Via us")],
        string="Shipping",
        compute="_compute_shipping_mode",
        store=True,
        readonly=False,
    )
    ship_to_partner_id = fields.Many2one(
        "res.partner",
        string="Ship to",
        compute="_compute_ship_to",
        store=True,
        readonly=False,
        help="Delivery address printed on the delivery note.",
    )

    purchase_order_ids = fields.One2many("purchase.order", "brokering_case_id", string="Purchase orders")
    sale_order_ids = fields.One2many("sale.order", "brokering_case_id", string="Sales orders")
    invoice_ids = fields.One2many("account.move", "brokering_case_id", string="Invoices")
    picking_ids = fields.Many2many("stock.picking", compute="_compute_pickings", string="Deliveries")
    purchase_count = fields.Integer(compute="_compute_counts")
    sale_count = fields.Integer(compute="_compute_counts")
    invoice_count = fields.Integer(compute="_compute_counts")
    picking_count = fields.Integer(compute="_compute_counts")

    markup_manual = fields.Boolean(string="Set markup manually", tracking=True)
    markup_manual_percent = fields.Float(string="Manual markup (%)")
    markup_percent = fields.Float(
        string="Markup (%)", compute="_compute_markup_percent", help="Suggested from the supplier total."
    )
    cost_total = fields.Monetary(string="Cost", compute="_compute_totals")
    sale_total = fields.Monetary(string="Sales", compute="_compute_totals")
    margin = fields.Monetary(compute="_compute_totals")
    margin_percent = fields.Float(string="Margin (%)", compute="_compute_totals")
    invoiced_in = fields.Monetary(string="Supplier invoices", compute="_compute_totals")
    invoiced_out = fields.Monetary(string="Customer invoices", compute="_compute_totals")

    # ------------------------------------------------------------------ compute
    @api.depends("type_id")
    def _compute_shipping_mode(self):
        for case in self:
            if not case.shipping_mode:
                case.shipping_mode = case.type_id.default_shipping_mode or "direct"

    @api.depends("shipping_mode", "supplier_id", "company_id")
    def _compute_ship_to(self):
        for case in self:
            if case.shipping_mode == "via_us":
                case.ship_to_partner_id = case.company_id.partner_id
            else:
                case.ship_to_partner_id = case.supplier_id

    def _active_purchase_orders(self):
        return self.purchase_order_ids.filtered(lambda o: o.state != "cancel")

    def _active_sale_orders(self):
        return self.sale_order_ids.filtered(lambda o: o.state != "cancel")

    @api.depends("purchase_order_ids.amount_untaxed", "purchase_order_ids.state", "company_id", "markup_manual", "markup_manual_percent")
    def _compute_markup_percent(self):
        for case in self:
            if case.markup_manual:
                case.markup_percent = case.markup_manual_percent
            else:
                total = sum(case._active_purchase_orders().mapped("amount_untaxed"))
                case.markup_percent = self.env["brokering.markup.rule"]._percent_for(case.company_id, total)

    @api.depends(
        "purchase_order_ids.amount_untaxed",
        "purchase_order_ids.state",
        "sale_order_ids.amount_untaxed",
        "sale_order_ids.state",
        "invoice_ids.amount_untaxed_signed",
        "invoice_ids.state",
        "invoice_ids.move_type",
    )
    def _compute_totals(self):
        for case in self:
            cost = sum(case._active_purchase_orders().mapped("amount_untaxed"))
            sale = sum(case._active_sale_orders().mapped("amount_untaxed"))
            posted = case.invoice_ids.filtered(lambda m: m.state == "posted")
            case.cost_total = cost
            case.sale_total = sale
            case.margin = sale - cost
            case.margin_percent = (sale - cost) / sale * 100.0 if sale else 0.0
            case.invoiced_in = sum(
                -m.amount_untaxed_signed for m in posted if m.move_type in ("in_invoice", "in_refund")
            )
            case.invoiced_out = sum(
                m.amount_untaxed_signed for m in posted if m.move_type in ("out_invoice", "out_refund")
            )

    @api.depends("purchase_order_ids.picking_ids", "sale_order_ids.picking_ids")
    def _compute_pickings(self):
        for case in self:
            case.picking_ids = case.purchase_order_ids.picking_ids | case.sale_order_ids.picking_ids

    @api.depends("purchase_order_ids", "sale_order_ids", "invoice_ids", "picking_ids")
    def _compute_counts(self):
        for case in self:
            case.purchase_count = len(case.purchase_order_ids)
            case.sale_count = len(case.sale_order_ids)
            case.invoice_count = len(case.invoice_ids)
            case.picking_count = len(case.picking_ids)

    # ------------------------------------------------------------------ helpers
    def _round_price(self, value):
        self.ensure_one()
        step = self.company_id.brokering_rounding or 0.0
        if not step:
            return value
        return float_round(value, precision_rounding=step, rounding_method=self.company_id.brokering_rounding_method or "HALF-UP")

    def _advance(self, state):
        """Move forward only (automatic transitions never step back)."""
        for case in self:
            if case.state in ("cancelled",):
                continue
            if STATE_ORDER.index(state) > STATE_ORDER.index(case.state):
                case.state = state

    def _check_invoiced(self):
        """A case is invoiced when every active customer order is fully invoiced and an invoice is posted."""
        for case in self.filtered(lambda c: c.state not in ("invoiced", "cancelled")):
            orders = case._active_sale_orders().filtered(lambda o: o.state == "sale")
            if orders and all(o.invoice_status == "invoiced" for o in orders):
                if case.invoice_ids.filtered(lambda m: m.state == "posted" and m.move_type == "out_invoice"):
                    case.state = "invoiced"

    # ------------------------------------------------------------------ CRUD
    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get("name", "/") == "/":
                type_ = self.env["brokering.case.type"].browse(vals.get("type_id"))
                if type_.sequence_id:
                    vals["name"] = type_.sequence_id.sudo().next_by_id()
                else:
                    vals["name"] = self.env["ir.sequence"].next_by_code("brokering.case") or "/"
        return super().create(vals_list)

    def copy_data(self, default=None):
        default = dict(default or {}, name="/")
        return super().copy_data(default)

    # ------------------------------------------------------------------ actions
    def action_set_cancelled(self):
        self.write({"state": "cancelled"})

    def action_reopen(self):
        self.filtered(lambda c: c.state == "cancelled").write({"state": "draft"})

    def action_to_shipment(self):
        self._advance("shipment")

    def action_supplier_quotation_received(self):
        self._advance("quoted_supplier")

    def action_supplier_confirmed(self):
        self._advance("confirmed_supplier")

    def action_customer_confirmed(self):
        self._advance("confirmed_customer")

    def action_suggest_markup(self):
        self.write({"markup_manual": False})

    def _prepare_rfq_values(self):
        self.ensure_one()
        lines = []
        # explicit sequence: the order of the request, whatever order the database inserts in
        for sequence, line in enumerate(self.line_ids.sorted(lambda l: (l.sequence, l.id)), start=1):
            if line.display_type:
                # product_qty is required in the database also for sections and notes
                lines.append((0, 0, {"display_type": line.display_type, "name": line.name or "-",
                                     "product_qty": 0.0, "sequence": sequence}))
                continue
            vals = {
                "name": line.name or (line.product_id.display_name if line.product_id else "-"),
                "sequence": sequence,
                "product_qty": line.quantity,
                "price_unit": 0.0,
            }
            if line.product_id:
                vals["product_id"] = line.product_id.id
            if line.uom_id:
                vals["product_uom_id"] = line.uom_id.id
            lines.append((0, 0, vals))
        values = {
            "partner_id": self.supplier_id.id,
            "company_id": self.company_id.id,
            "brokering_case_id": self.id,
            "partner_ref": self.name,
            "origin": self.name,
            "order_line": lines,
        }
        if self.type_id.purchase_fiscal_position_id:
            values["fiscal_position_id"] = self.type_id.purchase_fiscal_position_id.id
        if self.ship_to_partner_id and self.shipping_mode == "via_us":
            values["note"] = self.env._("Ship to: %s", self.ship_to_partner_id.display_name)
        return values

    def action_create_rfq(self):
        """Create the one request (RFQ) to the supplier from the request lines. Nothing is sent."""
        self.ensure_one()
        if not self.line_ids.filtered(lambda l: not l.display_type):
            raise UserError(self.env._("Add at least one request line first."))
        if not self.supplier_id:
            raise UserError(self.env._("Choose the supplier first."))
        if self.type_id.single_rfq and self._active_purchase_orders():
            raise UserError(
                self.env._("This case already has a supplier request. Use it for several items and partial deliveries.")
            )
        order = self.env["purchase.order"].create(self._prepare_rfq_values())
        self._advance("requested")
        self.message_post(body=self.env._("Supplier request %s created (not sent).", order.name))
        return order._get_records_action()

    def _open_records(self, records, title):
        self.ensure_one()
        action = records._get_records_action()
        action["name"] = title
        return action

    def action_view_purchase(self):
        return self._open_records(self.purchase_order_ids, self.env._("Purchase orders"))

    def action_view_sale(self):
        return self._open_records(self.sale_order_ids, self.env._("Sales orders"))

    def action_view_invoices(self):
        return self._open_records(self.invoice_ids, self.env._("Invoices"))

    def action_view_pickings(self):
        return self._open_records(self.picking_ids, self.env._("Deliveries"))

    def action_print_delivery_note(self):
        self.ensure_one()
        return self.env.ref("order_brokering.action_report_delivery_note").report_action(self)

    def action_create_sale_from_purchase(self):
        """Open the wizard for the latest supplier request of the case."""
        self.ensure_one()
        orders = self._active_purchase_orders()
        if not orders:
            raise UserError(self.env._("Create the supplier request first."))
        return orders[-1].action_create_customer_quotation()
