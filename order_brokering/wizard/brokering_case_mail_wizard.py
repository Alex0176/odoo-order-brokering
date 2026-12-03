from markupsafe import Markup, escape

from odoo import api, fields, models
from odoo.exceptions import UserError


class BrokeringCaseMailWizard(models.TransientModel):
    _name = "brokering.case.mail.wizard"
    _description = "Create a case from an incoming email"

    message_id = fields.Many2one(
        "mail.message",
        string="Email",
        required=True,
        domain="[('message_type', '=', 'email'), ('author_id', '!=', False)]",
        help="An incoming email. Nothing is created automatically; you start the case here on purpose.",
    )
    type_id = fields.Many2one(
        "brokering.case.type",
        string="Type",
        required=True,
        default=lambda self: self.env["brokering.case.type"].search([], limit=1),
    )
    partner_id = fields.Many2one(
        "res.partner", string="Customer", compute="_compute_from_message", store=True, readonly=False
    )
    customer_ref = fields.Char(
        string="Customer reference", compute="_compute_from_message", store=True, readonly=False
    )
    copy_attachments = fields.Boolean(string="Copy attachments", default=True)

    @api.depends("message_id")
    def _compute_from_message(self):
        for wiz in self:
            wiz.partner_id = wiz.message_id.author_id.commercial_partner_id or wiz.message_id.author_id
            wiz.customer_ref = wiz.message_id.subject or False

    def action_create_case(self):
        self.ensure_one()
        if not self.partner_id:
            raise UserError(self.env._("The email has no known sender. Choose the customer."))
        case = self.env["brokering.case"].create(
            {
                "type_id": self.type_id.id,
                "partner_id": self.partner_id.id,
                "customer_ref": self.customer_ref,
            }
        )
        message = self.message_id
        attachments = self.env["ir.attachment"]
        if self.copy_attachments:
            for att in message.attachment_ids:
                attachments |= att.copy({"res_model": "brokering.case", "res_id": case.id})
        case.message_post(
            body=Markup("%s<br/>%s")
            % (escape(self.env._("Case created from email “%s”.", message.subject or "")), Markup(message.body or "")),
            attachment_ids=attachments.ids,
            subtype_xmlid="mail.mt_note",
        )
        return case._get_records_action()
