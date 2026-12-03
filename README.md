# Order Brokering (`order_brokering`) – Odoo 19

Broker orders between customers and suppliers without losing track. One **case** (Vorgang) ties together the
customer request, the request to the supplier, the supplier quotation, your quotation with markup, the orders,
the confirmations, deliveries and all invoices (also partial invoices and credit notes), and shows cost,
sales and margin.

Typical uses: you sell repairs, spare parts, calibrations, printing, engraving, special parts or any service that
a partner supplier actually delivers.

## Flow

1. Create a case (menu *Brokering*, one menu entry per case type) or start one **manually** from an email
   (*Create case from email*, nothing is created automatically).
2. The supplier can be chosen later (needed only when the request is created). Fill the request lines: items (with manufacturer and type from the product) plus free text.
3. *Create supplier request*: exactly one purchase order (RFQ) per case, nothing is sent.
4. The supplier answers: enter the prices on the request, then *Create customer quotation*.
   Prices are supplier price + markup, rounded (default 0.10).
5. If the supplier changes the offer: **update** the quotation (hand-entered prices are never overwritten) or make a
   **revision** with the same quotation number. The previous version is archived as PDF on the quotation and a
   revision note is posted; the printed quotation shows the revision.
6. Orders, confirmations and invoices stay linked in both directions (smart buttons and the field *Case* on
   purchase orders, sales orders, deliveries, invoices and credit notes).

Statuses: New, Delivery note / shipment (optional), Requested, Supplier quotation, Customer quotation, Ordered,
Supplier confirmation, Customer confirmation, Invoiced, Cancelled. Automatic steps only move forward; the status
bar can also be clicked.

## Configuration (Brokering > Configuration)

* **Case types**: name, number prefix (`SRV` gives `SRV-2026-0001`), optional shipment step, fiscal positions for
  purchase and sales, one-request-per-case rule. Every type gets its own menu entry and number sequence.
* **Markup tiers**: markup by untaxed supplier total, per company; default markup (15 % until you configure tiers); per case overridable. Sample tiers (25/18/12 %) are installed with demo data only.
* **Settings**: default supplier, rounding step and method.

## Shipment step (optional)

For types with a shipment step the customer first reports the items and receives a **delivery note without prices**
(print from the case; the copy goes to the supplier). The delivery address is selectable: directly to the supplier or
via your own company.

## Taxes

The module does not assume any tax treatment. Choose the fiscal positions per case type (purchase and sales) or leave
them empty to let Odoo decide from the partners. Clarify reverse charge, intra-community acquisition and service vs.
goods supply with your tax advisor and configure the positions accordingly.

## Notes

* Cost and sales totals are the untaxed totals of the non-cancelled purchase and sales orders of the case
  (company currency).
* Specialisations for a business (names, menus, taxes, workshop partners) belong in a small extension module of the
  using company, not in this module.
* All sample data in tests and demo defaults is fictitious.

License: LGPL-3.
