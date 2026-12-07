# Copyright (c) 2026, pos_0001 contributors
# License: AGPL-3.0. See license.txt
"""Scale items: the item barcode is what users maintain.

A scale item has an item barcode that is the scale's barcode with zeros where the weight (or
price) goes, for example ``211002300000`` for rule prefix 211, item code 00230, weight 4 digits,
like Odoo. The Item field Scale PLU (the code the POS matches) is read-only and filled from that
barcode on save. Ticking **Sold on Scale** on an item without such a barcode takes the next free
code and adds the barcode, so nobody types or remembers codes.
"""

from __future__ import annotations

import frappe
from frappe import _

from pos_next.pos_0001.scale_barcode import ScaleRule, is_digits

RULE_DOCTYPE = "POS Scale Barcode Rule"


def scale_rules(company: str | None = None) -> list[ScaleRule]:
	"""Enabled rules that match items by Scale PLU, the company's first when one is given."""
	rows = frappe.get_all(
		RULE_DOCTYPE,
		filters={"enabled": 1, "item_match": ["!=", "Item Barcode"]},
		fields=["*"],
		order_by="priority asc, name asc",
	)
	if company:
		rows.sort(key=lambda r: r.company != company)
	return [ScaleRule.from_dict(r) for r in rows]


def data_length(rule: ScaleRule) -> int:
	"""Digits of a scale barcode without its check digit."""
	return rule.total_length if rule.check_digit_mode == "Not Included" else rule.total_length - 1


def template_barcode(rule: ScaleRule, plu: str) -> str:
	"""Item barcode of a scale item: the rule's barcode with zeros for the weight or price."""
	digits = ["0"] * data_length(rule)
	digits[: len(rule.prefix)] = rule.prefix
	code = plu.zfill(rule.item_code_length)
	start = rule.item_code_start - 1
	digits[start : start + rule.item_code_length] = code
	return "".join(digits)


def plu_from_barcode(barcode: str | None, rules: list[ScaleRule]) -> tuple[str, ScaleRule] | None:
	"""Scale code of an item barcode that is a scale template (prefix, code, zeros), else None.

	Without the check digit (``211002300000``) or with any check digit (``2110023000002``).
	"""
	barcode = (barcode or "").strip()
	if not is_digits(barcode):
		return None
	for rule in rules:
		length = data_length(rule)
		body = barcode[:length] if len(barcode) == rule.total_length else barcode
		if len(body) != length or not body.startswith(rule.prefix):
			continue
		value = body[rule.value_start - 1 : rule.value_start - 1 + rule.value_length]
		if set(value) != {"0"}:
			continue
		return body[rule.item_code_start - 1 : rule.item_code_start - 1 + rule.item_code_length], rule
	return None


def plu_owner(plu: str, item_code: str | None) -> str | None:
	return frappe.db.get_value("Item", {"scale_plu": plu, "name": ["!=", item_code or ""]}, "name")


def validate_item(doc, method=None) -> None:
	"""Item validate hook: keep Sold on Scale, Scale PLU and the scale barcode together.

	- The scale code follows the item's scale barcode (``211002300000`` gives ``00230``).
	- A new scale code is only taken when the box is ticked and the item has none yet.
	- Unticking keeps the code and the barcode (the scale still knows them); the POS then refuses
	  the item's scale labels. Ticking again turns it back on with the same code.
	- Changing the code of an item afterwards means changing its scale barcode: System Manager only.
	"""
	rules = scale_rules(frappe.defaults.get_user_default("Company"))
	before = None if doc.is_new() else doc.get_doc_before_save()
	old_plu = (before.scale_plu if before else None) or None

	plus = {}
	for row in doc.get("barcodes") or []:
		found = plu_from_barcode(row.barcode, rules)
		if found:
			plus.setdefault(found[0], row.barcode)
	if len(plus) > 1:
		frappe.throw(
			_("Item has more than one scale barcode: {0}. Keep one.").format(", ".join(plus.values()))
		)

	if plus:
		plu, barcode = next(iter(plus.items()))
		if old_plu and plu != old_plu and "System Manager" not in frappe.get_roles():
			frappe.throw(
				_("Only a System Manager can change the scale code of {0} from {1} to {2}.").format(
					doc.name, old_plu, plu
				)
			)
		doc.scale_plu = plu
	elif old_plu:
		# The scale barcode was removed by hand: the code stays, so the same barcode comes back.
		doc.scale_plu = old_plu
		removed = next(
			(r for r in before.get("barcodes") or [] if (plu_from_barcode(r.barcode, rules) or [None])[0] == old_plu),
			None,
		)
		if removed:
			doc.append("barcodes", {"barcode": removed.barcode, "uom": removed.uom or doc.stock_uom})
			plus[old_plu] = removed.barcode
	if doc.scale_plu and not old_plu:
		doc.sold_on_scale = 1  # newly a scale item (barcode, import, Item Wizard)

	if doc.sold_on_scale and not doc.scale_plu:
		if not rules:
			frappe.throw(_("Add a POS Scale Barcode Rule before you mark items as Sold on Scale."))
		from pos_next.pos_0001.item_wizard import _bump_counters, next_scale_plu

		doc.scale_plu = next_scale_plu(rules[0].item_code_length)
		_bump_counters(doc.scale_plu)
	if doc.scale_plu and not plus and rules:
		rule = rules[0]
		if not is_digits(doc.scale_plu) or len(doc.scale_plu) > rule.item_code_length:
			frappe.throw(
				_("Scale PLU {0} must be at most {1} digits.").format(doc.scale_plu, rule.item_code_length)
			)
		barcode = template_barcode(rule, doc.scale_plu)
		other = frappe.db.get_value(
			"Item Barcode", {"barcode": barcode, "parent": ["!=", doc.name or ""]}, "parent"
		)
		if other:
			frappe.throw(_("Scale barcode {0} is already used by item {1}.").format(barcode, other))
		doc.append("barcodes", {"barcode": barcode, "uom": doc.stock_uom})
		frappe.msgprint(
			_("Scale code {0} and barcode {1} were added.").format(doc.scale_plu, barcode),
			indicator="green",
			alert=True,
		)

	if doc.scale_plu:
		owner = plu_owner(doc.scale_plu, doc.name)
		if owner:
			frappe.throw(_("Scale code {0} is already used by item {1}.").format(doc.scale_plu, owner))


def backfill(dry_run: bool = False) -> dict:
	"""Fill Scale PLU and Sold on Scale from scale barcodes of existing items. Never overwrites."""
	rules = scale_rules()
	result = {"filled": [], "flagged": 0, "conflicts": []}
	if not rules:
		return result
	prefixes = {r.prefix for r in rules}
	rows = frappe.get_all(
		"Item Barcode",
		filters={"parenttype": "Item"},
		or_filters=[["barcode", "like", f"{p}%"] for p in prefixes],
		fields=["parent", "barcode"],
		order_by="parent, idx",
	)
	items = {
		i.name: i
		for i in frappe.get_all(
			"Item", filters={"name": ["in", list({r.parent for r in rows})]}, fields=["name", "scale_plu"]
		)
	} if rows else {}
	owners = dict(
		frappe.get_all("Item", filters={"scale_plu": ["is", "set"]}, fields=["scale_plu", "name"], as_list=True)
	)
	done = set()
	for row in rows:
		if row.parent in done or row.parent not in items:
			continue
		found = plu_from_barcode(row.barcode, rules)
		if not found:
			continue
		done.add(row.parent)
		plu = found[0]
		current = items[row.parent].scale_plu
		if current:
			if current != plu:
				result["conflicts"].append(f"{row.parent}: Scale PLU {current}, barcode {row.barcode}")
			continue
		if owners.get(plu, row.parent) != row.parent:
			result["conflicts"].append(f"{row.parent}: code {plu} of {row.barcode} is used by {owners[plu]}")
			continue
		owners[plu] = row.parent
		result["filled"].append((row.parent, plu))
		if not dry_run:
			frappe.db.set_value("Item", row.parent, "scale_plu", plu, update_modified=False)
	if not dry_run:
		item = frappe.qb.DocType("Item")
		(
			frappe.qb.update(item)
			.set(item.sold_on_scale, 1)
			.where((item.scale_plu.isnotnull()) & (item.scale_plu != ""))
			.run()
		)
	result["flagged"] = frappe.db.count("Item", {"scale_plu": ["is", "set"]})
	return result
