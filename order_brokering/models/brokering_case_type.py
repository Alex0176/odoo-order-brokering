from odoo import api, fields, models
from odoo.exceptions import UserError


class BrokeringCaseType(models.Model):
    _name = "brokering.case.type"
    _description = "Case type"
    _order = "sequence, id"

    name = fields.Char(required=True, translate=True)
    code = fields.Char(required=True, help="Prefix of the case number, for example REP gives REP-2026-0001.")
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    has_shipment_step = fields.Boolean(
        string="With shipment step",
        help="The customer first reports the items and receives a delivery note without prices "
        "(a copy goes to the supplier). Adds the shipment status to the case.",
    )
    default_shipping_mode = fields.Selection(
        [("direct", "Directly to the supplier"), ("via_us", "Via us")],
        string="Default shipping",
        default="direct",
    )
    single_rfq = fields.Boolean(
        string="One request per case",
        default=True,
        help="Allow only one supplier request (purchase order) per case. "
        "Several items and partial deliveries stay possible.",
    )
    purchase_fiscal_position_id = fields.Many2one(
        "account.fiscal.position",
        string="Purchase fiscal position",
        help="Applied to the supplier request. Empty: Odoo decides from the supplier.",
    )
    sale_fiscal_position_id = fields.Many2one(
        "account.fiscal.position",
        string="Sales fiscal position",
        help="Applied to the customer quotation. Empty: Odoo decides from the customer.",
    )
    sequence_id = fields.Many2one("ir.sequence", string="Number sequence", readonly=True, copy=False, ondelete="restrict")
    action_id = fields.Many2one("ir.actions.act_window", readonly=True, copy=False, ondelete="set null")
    menu_id = fields.Many2one("ir.ui.menu", readonly=True, copy=False, ondelete="set null")
    case_count = fields.Integer(compute="_compute_case_count")

    _code_uniq = models.Constraint("UNIQUE(code)", "The case type code must be unique.")

    def _compute_case_count(self):
        data = self.env["brokering.case"]._read_group([("type_id", "in", self.ids)], ["type_id"], ["__count"])
        counts = {type_.id: count for type_, count in data}
        for rec in self:
            rec.case_count = counts.get(rec.id, 0)

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        for rec in records:
            rec._ensure_infrastructure()
        return records

    def write(self, vals):
        res = super().write(vals)
        if "name" in vals or "sequence" in vals or "active" in vals:
            for rec in self:
                if rec.menu_id:
                    rec.menu_id.sudo().write({"sequence": rec.sequence, "active": rec.active})
                    rec._sync_menu_name()
        if "code" in vals:
            for rec in self:
                if rec.sequence_id:
                    rec.sequence_id.sudo().prefix = "%s-%%(year)s-" % rec.code
        return res

    def unlink(self):
        if self.env["brokering.case"].with_context(active_test=False).search_count([("type_id", "in", self.ids)]):
            raise UserError(self.env._("A case type with cases cannot be deleted. Archive it instead."))
        menus = self.menu_id.sudo()
        actions = self.action_id.sudo()
        sequences = self.sequence_id.sudo()
        res = super().unlink()
        menus.unlink()
        actions.unlink()
        sequences.unlink()
        return res

    def _ensure_infrastructure(self):
        """Sequence, window action and menu entry of the type (created once)."""
        self.ensure_one()
        if not self.sequence_id:
            self.sequence_id = (
                self.env["ir.sequence"]
                .sudo()
                .create(
                    {
                        "name": "Brokering case %s" % self.code,
                        "code": "brokering.case.%s" % self.code,
                        "prefix": "%s-%%(year)s-" % self.code,
                        "padding": 4,
                        "use_date_range": False,
                        "company_id": False,
                    }
                )
            )
        if not self.action_id:
            self.action_id = (
                self.env["ir.actions.act_window"]
                .sudo()
                .create(
                    {
                        "name": self.name,
                        "res_model": "brokering.case",
                        "view_mode": "list,form",
                        "domain": [("type_id", "=", self.id)],
                        "context": {"default_type_id": self.id},
                    }
                )
            )
        if not self.menu_id:
            root = self.env.ref("order_brokering.menu_root", raise_if_not_found=False)
            self.menu_id = (
                self.env["ir.ui.menu"]
                .sudo()
                .create(
                    {
                        "name": self.name,
                        "parent_id": root.id if root else False,
                        "action": "ir.actions.act_window,%s" % self.action_id.id,
                        "sequence": self.sequence,
                        "group_ids": [(6, 0, [self.env.ref("order_brokering.group_user").id])],
                    }
                )
            )
            self._sync_menu_name()

    def _sync_menu_name(self):
        """Menu and action carry the (translated) name of the type in every language."""
        langs = {code for code, _name in self.env["res.lang"].get_installed()} | {"en_US"}
        for rec in self.filtered("menu_id"):
            translations = {lang: rec.with_context(lang=lang).name for lang in langs}
            rec.menu_id.sudo().update_field_translations("name", translations)
            if rec.action_id:
                rec.action_id.sudo().update_field_translations("name", translations)

    def action_open_cases(self):
        self.ensure_one()
        return self.action_id.sudo()._get_action_dict()
