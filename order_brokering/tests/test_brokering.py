import base64
from unittest.mock import patch

from odoo import fields
from odoo.exceptions import UserError, ValidationError
from odoo.tests import tagged

from odoo.addons.account.tests.common import AccountTestInvoicingCommon

PDF = "odoo.addons.base.models.ir_actions_report.IrActionsReport._render_qweb_pdf"


@tagged("post_install", "-at_install")
class TestBrokering(AccountTestInvoicingCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.user.group_ids |= cls.env.ref("order_brokering.group_manager")
        cls.company = cls.env.company
        cls.customer = cls.env["res.partner"].create({"name": "Sample Customer Ltd"})
        cls.supplier = cls.env["res.partner"].create({"name": "Sample Workshop GmbH"})
        cls.company.brokering_default_workshop_id = cls.supplier
        for amount, percent in ((0.0, 25.0), (500.0, 18.0), (2000.0, 12.0)):
            cls.env["brokering.markup.rule"].create(
                {"company_id": cls.company.id, "min_amount": amount, "percent": percent}
            )
        cls.type_service = cls.env.ref("order_brokering.case_type_service")
        cls.type_goods = cls.env.ref("order_brokering.case_type_goods")
        cls.item = cls.env["product.product"].create(
            {
                "name": "Sample meter A1",
                "type": "service",
                "invoice_policy": "order",
                "brokering_manufacturer": "Sample Maker",
                "brokering_model": "A1",
            }
        )
        cls.env["ir.config_parameter"].sudo()
        cls.case = cls._new_case(cls)

    def _new_case(self, type_=None, lines=((1, 3.0), (2, 1.0))):
        return self.env["brokering.case"].create(
            {
                "type_id": (type_ or self.type_goods).id,
                "partner_id": self.customer.id,
                "customer_ref": "REF-1",
                "line_ids": [
                    (0, 0, {"product_id": self.item.id, "name": "Sample meter A1 / %s" % i, "quantity": qty})
                    for i, qty in lines
                ],
            }
        )

    def _priced_rfq(self, case, prices=(100.0, 33.33)):
        action = case.action_create_rfq()
        po = self.env["purchase.order"].browse(action["res_id"])
        for line, price in zip(po.order_line, prices):
            line.price_unit = price
        return po

    def _wizard(self, po, **vals):
        wiz = self.env["brokering.sale.wizard"].with_context(default_purchase_order_id=po.id).create(vals)
        return wiz

    # ------------------------------------------------------------------ numbering / types
    def test_rfq_with_notes_and_sections(self):
        case = self._new_case()
        case.write({"line_ids": [
            (0, 0, {"display_type": "line_section", "name": "Meters", "sequence": 1}),
            (0, 0, {"display_type": "line_note", "name": "Maker X, serial 123"}),
        ]})
        po = self.env["purchase.order"].browse(case.action_create_rfq()["res_id"])
        self.assertEqual(
            po.order_line.mapped("display_type"), ["line_section", False, False, "line_note"])
        notes = po.order_line.filtered("display_type")
        self.assertEqual(notes.mapped("product_qty"), [0.0, 0.0])

    def test_number_and_menu_per_type(self):
        year = fields.Date.today().year
        self.assertRegex(self.case.name, r"^GDS-%s-\d{4}$" % year)
        other = self._new_case(self.type_service)
        self.assertTrue(other.name.startswith("SRV-%s-" % year))
        self.assertTrue(self.type_goods.menu_id)
        self.assertEqual(self.type_goods.menu_id.parent_id, self.env.ref("order_brokering.menu_root"))
        self.type_goods.name = "Parts"
        self.assertEqual(self.type_goods.menu_id.name, "Parts")

    def test_new_type_gets_sequence_action_and_menu(self):
        type_ = self.env["brokering.case.type"].create({"name": "Sample", "code": "SMP"})
        self.assertTrue(type_.sequence_id and type_.action_id and type_.menu_id)
        case = self.env["brokering.case"].create({"type_id": type_.id, "partner_id": self.customer.id})
        self.assertTrue(case.name.startswith("SMP-"))
        with self.assertRaises(UserError):
            type_.unlink()

    # ------------------------------------------------------------------ request
    def test_one_request_per_case(self):
        po = self._priced_rfq(self.case)
        self.assertEqual(po.partner_id, self.supplier)
        self.assertEqual(po.brokering_case_id, self.case)
        self.assertEqual(len(po.order_line), 2)
        self.assertEqual(self.case.state, "requested")
        with self.assertRaises(UserError):
            self.case.action_create_rfq()
        with self.assertRaises(ValidationError):
            self.env["purchase.order"].create({"partner_id": self.supplier.id, "brokering_case_id": self.case.id})

    def test_request_needs_lines(self):
        empty = self.env["brokering.case"].create({"type_id": self.type_goods.id, "partner_id": self.customer.id})
        with self.assertRaises(UserError):
            empty.action_create_rfq()

    def test_default_supplier_from_company(self):
        self.assertEqual(self.case.supplier_id, self.supplier)

    # ------------------------------------------------------------------ markup
    def test_markup_tiers_and_manual(self):
        po = self._priced_rfq(self.case, prices=(100.0, 50.0))  # 3*100 + 1*50 = 350
        self.assertEqual(self.case.markup_percent, 25.0)
        po.order_line[0].price_unit = 200.0  # 650
        self.assertEqual(self.case.markup_percent, 18.0)
        po.order_line[0].price_unit = 1000.0  # 3050
        self.assertEqual(self.case.markup_percent, 12.0)
        self.case.write({"markup_manual": True, "markup_manual_percent": 7.5})
        self.assertEqual(self.case.markup_percent, 7.5)

    def test_rounding_step(self):
        self.assertEqual(self.case._round_price(33.33 * 1.25), 41.70)  # 41.6625 -> 41.70
        self.company.brokering_rounding_method = "UP"
        self.assertEqual(self.case._round_price(41.71), 41.80)

    # ------------------------------------------------------------------ customer quotation
    def test_create_quotation_with_markup(self):
        po = self._priced_rfq(self.case, prices=(100.0, 33.33))
        wiz = self._wizard(po)
        self.assertEqual(wiz.mode, "new")
        self.assertEqual(wiz.markup_percent, 25.0)
        wiz.action_confirm()
        so = self.case.sale_order_ids
        self.assertEqual(len(so), 1)
        self.assertEqual(so.client_order_ref, "REF-1")
        self.assertEqual(so.partner_id, self.customer)
        self.assertEqual(so.order_line.mapped("price_unit"), [125.0, 41.7])
        self.assertEqual(self.case.state, "quoted_customer")
        self.assertEqual(self.case.cost_total, 3 * 100.0 + 33.33)
        self.assertEqual(self.case.sale_total, 3 * 125.0 + 41.7)
        self.assertAlmostEqual(self.case.margin, 3 * 25.0 + 8.37, places=2)

    def test_manual_price_survives_update(self):
        po = self._priced_rfq(self.case, prices=(100.0, 40.0))
        self._wizard(po).action_confirm()
        so = self.case.sale_order_ids
        first, second = so.order_line
        first.price_unit = 140.0  # entered by hand
        self.assertTrue(first.brokering_manual_price)
        self.assertFalse(second.brokering_manual_price)
        po.order_line[0].price_unit = 90.0
        po.order_line[1].price_unit = 60.0
        wiz = self._wizard(po)
        self.assertEqual(wiz.sale_order_id, so)
        wiz.write({"mode": "update"})
        wiz.action_confirm()
        self.assertEqual(first.price_unit, 140.0)
        self.assertEqual(second.price_unit, 75.0)
        self.assertIn("kept", " ".join(so.message_ids.mapped("body")).lower())

    def test_update_adds_new_supplier_line(self):
        po = self._priced_rfq(self.case, prices=(100.0, 40.0))
        self._wizard(po).action_confirm()
        so = self.case.sale_order_ids
        self.env["purchase.order.line"].create(
            {"order_id": po.id, "name": "Extra part", "product_qty": 2.0, "price_unit": 10.0}
        )
        wiz = self._wizard(po)
        wiz.write({"mode": "update"})
        wiz.action_confirm()
        self.assertEqual(len(so.order_line), 3)
        self.assertEqual(so.order_line[-1].price_unit, 12.5)

    def test_revision_keeps_number_and_archives_pdf(self):
        po = self._priced_rfq(self.case, prices=(100.0, 40.0))
        self._wizard(po).action_confirm()
        so = self.case.sale_order_ids
        name = so.name
        po.order_line[0].price_unit = 110.0
        with patch(PDF, return_value=(b"%PDF-1.4 old version", "pdf")):
            wiz = self._wizard(po)
            self.assertEqual(wiz.mode, "revise")
            wiz.note = "Supplier raised the price"
            wiz.action_confirm()
        self.assertEqual(so.name, name)
        self.assertEqual(so.brokering_revision, 1)
        self.assertTrue(so.brokering_revision_date)
        att = self.env["ir.attachment"].search([("res_model", "=", "sale.order"), ("res_id", "=", so.id)])
        self.assertEqual(len(att), 1)
        self.assertEqual(base64.b64decode(att.datas), b"%PDF-1.4 old version")
        self.assertIn("original", att.name)
        self.assertEqual(so.order_line[0].price_unit, 137.5)
        self.assertEqual(len(self.case.sale_order_ids), 1)

    def test_confirmed_order_cannot_be_revised(self):
        po = self._priced_rfq(self.case, prices=(100.0, 40.0))
        self._wizard(po).action_confirm()
        so = self.case.sale_order_ids
        so.action_confirm()
        self.assertEqual(self.case.state, "ordered")
        with patch(PDF, return_value=(b"%PDF", "pdf")), self.assertRaises(UserError):
            self._wizard(po).action_confirm()

    # ------------------------------------------------------------------ links / invoices
    def test_links_invoices_and_credit_note(self):
        po = self._priced_rfq(self.case, prices=(100.0, 40.0))
        self._wizard(po).action_confirm()
        so = self.case.sale_order_ids
        so.action_confirm()
        invoice = so._create_invoices()
        self.assertEqual(invoice.brokering_case_id, self.case)
        invoice.action_post()
        self.assertEqual(self.case.state, "invoiced")
        self.assertEqual(self.case.invoiced_out, so.amount_untaxed)
        reversal = self.env["account.move.reversal"].with_context(
            active_model="account.move", active_ids=invoice.ids
        ).create({"journal_id": invoice.journal_id.id, "reason": "test"})
        credit = self.env["account.move"].browse(reversal.refund_moves()["res_id"])
        self.assertEqual(credit.brokering_case_id, self.case)
        self.assertEqual(self.case.invoice_count, 2)
        self.assertEqual(credit.action_open_brokering_case()["res_id"], self.case.id)

    def test_vendor_bill_link(self):
        po = self._priced_rfq(self.case, prices=(100.0, 40.0))
        po.button_confirm()
        po.order_line.write({"qty_received": 1.0})
        po.order_line.write({"qty_received": po.order_line[0].product_qty})
        bill = self.env["account.move"].browse(po.action_create_invoice()["res_id"])
        self.assertEqual(bill.brokering_case_id, self.case)

    def test_picking_links_and_search(self):
        item = self.env["product.product"].create({"name": "Stock part", "type": "consu", "is_storable": False})
        case = self.env["brokering.case"].create(
            {
                "type_id": self.type_goods.id,
                "partner_id": self.customer.id,
                "line_ids": [(0, 0, {"product_id": item.id, "name": "Stock part", "quantity": 2})],
            }
        )
        po = self._priced_rfq(case, prices=(10.0,))
        po.button_confirm()
        self.assertTrue(case.picking_ids)
        self.assertEqual(case.picking_ids.brokering_case_id, case)
        found = self.env["stock.picking"].search([("brokering_case_id", "=", case.id)])
        self.assertEqual(found, case.picking_ids)

    def test_smart_button_actions(self):
        po = self._priced_rfq(self.case, prices=(100.0, 40.0))
        self.assertEqual(self.case.action_view_purchase()["res_id"], po.id)
        self.assertEqual(po.action_open_brokering_case()["res_id"], self.case.id)

    # ------------------------------------------------------------------ shipment / mail
    def test_shipping_modes(self):
        case = self._new_case(self.type_service)
        self.assertEqual(case.shipping_mode, "direct")
        self.assertEqual(case.ship_to_partner_id, self.supplier)
        case.shipping_mode = "via_us"
        case.ship_to_partner_id = False
        case._compute_ship_to()
        self.assertEqual(case.ship_to_partner_id, self.company.partner_id)

    def test_delivery_note_has_no_prices(self):
        case = self._new_case(self.type_service)
        html = self.env["ir.actions.report"]._render_qweb_html(
            "order_brokering.report_delivery_note", case.ids
        )[0].decode()
        self.assertIn("Sample meter A1", html)
        self.assertIn("Sample Maker", html)
        self.assertNotIn("price", html.lower().replace("prices", ""))

    def test_case_from_mail_is_manual(self):
        before = self.env["brokering.case"].search_count([])
        message = self.env["mail.message"].create(
            {
                "model": "res.partner",
                "res_id": self.customer.id,
                "message_type": "email",
                "subject": "Request for 3 meters",
                "body": "<p>Please quote.</p>",
                "author_id": self.customer.id,
            }
        )
        self.env["ir.attachment"].create(
            {"name": "list.txt", "datas": base64.b64encode(b"x"), "res_model": "mail.message", "res_id": message.id}
        )
        message.attachment_ids = self.env["ir.attachment"].search([("res_model", "=", "mail.message"), ("res_id", "=", message.id)])
        self.assertEqual(self.env["brokering.case"].search_count([]), before)
        wiz = self.env["brokering.case.mail.wizard"].create({"message_id": message.id, "type_id": self.type_goods.id})
        self.assertEqual(wiz.partner_id, self.customer)
        self.assertEqual(wiz.customer_ref, "Request for 3 meters")
        action = wiz.action_create_case()
        case = self.env["brokering.case"].browse(action["res_id"])
        self.assertEqual(case.partner_id, self.customer)
        self.assertEqual(self.env["brokering.case"].search_count([]), before + 1)
        self.assertTrue(self.env["ir.attachment"].search([("res_model", "=", "brokering.case"), ("res_id", "=", case.id)]))

    # ------------------------------------------------------------------ states
    def test_state_only_moves_forward_automatically(self):
        self.case.state = "ordered"
        self.case._advance("requested")
        self.assertEqual(self.case.state, "ordered")
        self.case._advance("confirmed_supplier")
        self.assertEqual(self.case.state, "confirmed_supplier")
        self.case.action_set_cancelled()
        self.case._advance("invoiced")
        self.assertEqual(self.case.state, "cancelled")
        self.case.action_reopen()
        self.assertEqual(self.case.state, "draft")

    def test_fiscal_positions_from_type(self):
        fpos_p = self.env["account.fiscal.position"].create({"name": "Sample purchase position"})
        fpos_s = self.env["account.fiscal.position"].create({"name": "Sample sales position"})
        self.type_goods.write({"purchase_fiscal_position_id": fpos_p.id, "sale_fiscal_position_id": fpos_s.id})
        po = self._priced_rfq(self.case, prices=(100.0, 40.0))
        self.assertEqual(po.fiscal_position_id, fpos_p)
        self._wizard(po).action_confirm()
        self.assertEqual(self.case.sale_order_ids.fiscal_position_id, fpos_s)

    def test_supplier_optional_until_request(self):
        self.company.brokering_default_workshop_id = False
        case = self.env["brokering.case"].create(
            {
                "type_id": self.type_goods.id,
                "partner_id": self.customer.id,
                "line_ids": [(0, 0, {"name": "Free text item", "quantity": 1})],
            }
        )
        self.assertFalse(case.supplier_id)
        with self.assertRaises(UserError):
            case.action_create_rfq()
        case.supplier_id = self.supplier
        case.action_create_rfq()

    def test_mail_note_renders_html_and_escapes_subject(self):
        message = self.env["mail.message"].create(
            {
                "model": "res.partner",
                "res_id": self.customer.id,
                "message_type": "email",
                "subject": "<b>Weird</b> subject",
                "body": "<p>Body text</p>",
                "author_id": self.customer.id,
            }
        )
        self.company.brokering_default_workshop_id = False
        wiz = self.env["brokering.case.mail.wizard"].create({"message_id": message.id, "type_id": self.type_goods.id})
        case = self.env["brokering.case"].browse(wiz.action_create_case()["res_id"])
        body = case.message_ids[0].body
        self.assertIn("<br>", str(body).replace("<br/>", "<br>"))
        self.assertNotIn("&lt;br", str(body))
        self.assertIn("&lt;b&gt;Weird", str(body))
        self.assertIn("Body text", str(body))

    def test_menu_follows_type_name_translation(self):
        self.env["res.lang"]._activate_lang("de_DE")
        self.type_goods.with_context(lang="de_DE").name = "Teile"
        self.assertEqual(self.type_goods.menu_id.with_context(lang="de_DE").name, "Teile")

    def test_admin_is_manager_after_install(self):
        admin = self.env.ref("base.user_admin")
        self.assertIn(self.env.ref("order_brokering.group_manager"), admin.group_ids)

    def test_translated_views_stay_valid(self):
        """A broken translation of a view term must never break the sale, purchase, invoice or delivery form."""
        from lxml import etree

        self.env["res.lang"]._activate_lang("de_DE")
        self.env["ir.module.module"]._load_module_terms(["order_brokering"], ["de_DE"], overwrite=True)
        for lang in ("en_US", "de_DE"):
            env = self.env(context=dict(self.env.context, lang=lang))
            for model in ("sale.order", "purchase.order", "account.move", "stock.picking", "product.template",
                          "brokering.case", "brokering.case.type", "brokering.sale.wizard",
                          "brokering.case.mail.wizard"):
                view = env[model].get_view(view_type="form")
                etree.fromstring(view["arch"])      # raises on a malformed translated arch
        views = self.env["ir.ui.view"].search([("model", "like", "brokering.%")])
        for view in views:
            for lang in ("en_US", "de_DE"):
                arch = view.with_context(lang=lang).arch_db
                etree.fromstring(arch)
