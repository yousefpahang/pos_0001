# Copyright (c) 2026, pos_0001 contributors
# License: AGPL-3.0. See license.txt
"""POS Setup Wizard endpoints (Desk page ``pos-setup``).

One guided flow to make a POS Profile ready to sell: store and profile, payments, VAT,
cashiers, sales persons, receipt and printers, barcodes and labels, offline options, and a
final health check. Each step can create a new profile or edit an existing one, and can be
run again at any time.

Only POS managers (System Manager, Nexus POS Manager, Administrator) may use it. Creating
users and giving them roles needs System Manager, because a POS manager must not be able to
hand out roles.
"""

from __future__ import annotations

import json
import os
from typing import Any

import frappe
from frappe import _
from frappe.utils import cint, flt

from pos_next.pos_0001.permissions import check_pos_profile_access, is_pos_manager

CASHIER_ROLE = "POSNext Cashier"
STEPS = ("profile", "payments", "vat", "cashiers", "sales_persons", "printing", "barcodes", "offline")
INVOICE_TITLES = ("Tax Invoice", "Simplified Tax Invoice", "Auto")
SALES_PERSON_MODES = ("Off", "Optional", "Mandatory")
STANDARD_SCALE_RULES = (
	# SPEC F5 rules A and B: 20 = weight in kg (3 decimals), 22 = price (2 decimals).
	{"suffix": "Weight 20", "prefix": "20", "value_type": "Weight", "decimals": 3},
	{"suffix": "Price 22", "prefix": "22", "value_type": "Price", "decimals": 2},
)
OFFLINE_FIELDS = {
	# POS 0001 Settings (site-wide)
	"offline_negative_stock": ("POS 0001 Settings", str),
	"cache_refresh_minutes": ("POS 0001 Settings", cint),
	"held_cart_retention_days": ("POS 0001 Settings", cint),
	"default_cash_rounding": ("POS 0001 Settings", str),
	"currency_symbol": ("POS 0001 Settings", str),
	# POS Settings (per profile)
	"allow_return": ("POS Settings", cint),
	"allow_credit_sale": ("POS Settings", cint),
	"allow_partial_payment": ("POS Settings", cint),
	"allow_user_to_edit_rate": ("POS Settings", cint),
	"allow_user_to_edit_item_discount": ("POS Settings", cint),
	"max_discount_allowed": ("POS Settings", flt),
}


# ---------------------------------------------------------------- access and helpers


def check_setup_access(pos_profile: str | None = None) -> None:
	if frappe.session.user == "Guest" or not is_pos_manager():
		frappe.throw(_("Only POS managers can use the POS setup wizard."), frappe.PermissionError)
	if pos_profile:
		if not frappe.db.exists("POS Profile", pos_profile):
			frappe.throw(_("POS Profile {0} does not exist.").format(pos_profile))
		check_pos_profile_access(pos_profile)


def is_system_manager() -> bool:
	return frappe.session.user == "Administrator" or "System Manager" in frappe.get_roles()


def _data(value: Any) -> dict:
	if isinstance(value, str):
		value = json.loads(value or "{}")
	return frappe._dict(value or {})


def _rows(value: Any) -> list[dict]:
	if isinstance(value, str):
		value = json.loads(value or "[]")
	return [frappe._dict(r) for r in (value or []) if r]


def ensure_pos_settings(pos_profile: str) -> Any:
	"""POS Next's per-profile POS Settings document (created enabled when missing)."""
	name = frappe.db.get_value("POS Settings", {"pos_profile": pos_profile})
	if name:
		return frappe.get_doc("POS Settings", name)
	doc = frappe.get_doc({"doctype": "POS Settings", "pos_profile": pos_profile, "enabled": 1})
	doc.insert(ignore_permissions=True)
	return doc


def company_abbr(company: str) -> str:
	return frappe.db.get_value("Company", company, "abbr") or ""


def mode_account(mode_of_payment: str, company: str) -> str | None:
	return frappe.db.get_value(
		"Mode of Payment Account", {"parent": mode_of_payment, "company": company}, "default_account"
	)


def set_mode_account(mode_of_payment: str, company: str, account: str | None) -> None:
	"""Give the mode of payment an account for this company (adds or changes the row)."""
	if not account:
		return
	doc = frappe.get_doc("Mode of Payment", mode_of_payment)
	row = next((r for r in doc.accounts if r.company == company), None)
	if row and row.default_account == account:
		return
	if row:
		row.default_account = account
	else:
		doc.append("accounts", {"company": company, "default_account": account})
	doc.save(ignore_permissions=True)


def default_cash_mode(company: str) -> str:
	"""A Cash mode of payment with an account for the company; created when missing."""
	modes = frappe.get_all("Mode of Payment", filters={"enabled": 1, "type": "Cash"}, pluck="name")
	for mode in modes:
		if mode_account(mode, company):
			return mode
	account = frappe.db.get_value("Company", company, "default_cash_account")
	if not account:
		frappe.throw(
			_("Company {0} has no default cash account. Set one on the Company first.").format(company)
		)
	name = "Cash" if not frappe.db.exists("Mode of Payment", "Cash") else (modes[0] if modes else "Cash")
	if not frappe.db.exists("Mode of Payment", name):
		frappe.get_doc(
			{"doctype": "Mode of Payment", "mode_of_payment": name, "type": "Cash", "enabled": 1}
		).insert(ignore_permissions=True)
	set_mode_account(name, company, account)
	return name


# ---------------------------------------------------------------- read


@frappe.whitelist()
def company_defaults(company: str) -> dict:
	"""Values the profile step fills in when a company is picked."""
	check_setup_access()
	if not frappe.db.exists("Company", company):
		frappe.throw(_("Company {0} does not exist.").format(company))
	c = frappe.db.get_value(
		"Company",
		company,
		["default_currency", "write_off_account", "cost_center", "round_off_cost_center", "tax_id"],
		as_dict=True,
	)
	warehouse = frappe.db.get_value(
		"Warehouse", {"company": company, "is_group": 0, "disabled": 0}, "name", order_by="creation asc"
	)
	price_list = frappe.db.get_single_value("Selling Settings", "selling_price_list") or frappe.db.get_value(
		"Price List", {"selling": 1, "enabled": 1}, "name"
	)
	customer = "Walk-in Customer" if frappe.db.exists("Customer", "Walk-in Customer") else None
	return {
		"currency": c.default_currency,
		"warehouse": warehouse,
		"selling_price_list": price_list,
		"customer": customer,
		"write_off_account": c.write_off_account,
		"write_off_cost_center": c.cost_center or c.round_off_cost_center,
		"write_off_limit": 1,
		"company_trn": c.tax_id,
	}


@frappe.whitelist()
def get_setup_state(pos_profile: str | None = None) -> dict:
	"""Everything the wizard shows for one profile (or empty values for a new one)."""
	check_setup_access(pos_profile)
	settings = pos0001_settings()
	state: dict[str, Any] = {
		"profiles": frappe.get_all(
			"POS Profile", fields=["name", "company", "disabled"], order_by="name asc"
		),
		"is_system_manager": is_system_manager(),
		"qz_certificate": qz_certificate_exists(),
		"offline": {
			k: settings.get(k) for k, (dt, _c) in OFFLINE_FIELDS.items() if dt == "POS 0001 Settings"
		},
		"internal_barcode_prefix": settings.internal_barcode_prefix,
		"pos_profile": None,
	}
	if not pos_profile:
		return state

	p = frappe.get_doc("POS Profile", pos_profile)
	ps = ensure_pos_settings(pos_profile)
	company = p.company
	state["pos_profile"] = p.name
	state["profile"] = {
		"name": p.name,
		"company": company,
		"warehouse": p.warehouse,
		"selling_price_list": p.selling_price_list,
		"currency": p.currency,
		"customer": p.customer,
		"write_off_account": p.write_off_account,
		"write_off_cost_center": p.write_off_cost_center,
		"write_off_limit": p.write_off_limit,
		"disabled": p.disabled,
	}
	state["payments"] = [
		{
			"mode_of_payment": r.mode_of_payment,
			"default": cint(r.default),
			"account": mode_account(r.mode_of_payment, company),
			"type": frappe.db.get_value("Mode of Payment", r.mode_of_payment, "type"),
		}
		for r in p.payments
	]
	template = p.taxes_and_charges
	tax_rows = (
		frappe.get_all(
			"Sales Taxes and Charges",
			filters={"parent": template, "parenttype": "Sales Taxes and Charges Template"},
			fields=["account_head", "rate", "charge_type", "included_in_print_rate"],
			order_by="idx asc",
		)
		if template
		else []
	)
	state["vat"] = {
		"template": template,
		"rate": tax_rows[0].rate if tax_rows else 5,
		"account": tax_rows[0].account_head if tax_rows else None,
		"prices_include_vat": cint(ps.tax_inclusive),
		"company_trn": frappe.db.get_value("Company", company, "tax_id"),
		"invoice_title": p.get("pos0001_invoice_title") or "Auto",
	}
	users = [{"user": r.user, "default": cint(r.default)} for r in p.applicable_for_users]
	for row in users:
		roles = set(frappe.get_roles(row["user"]))
		row["full_name"] = frappe.db.get_value("User", row["user"], "full_name")
		row["has_pos_role"] = (
			1
			if row["user"] == "Administrator"
			or roles
			& {
				CASHIER_ROLE,
				"Nexus POS Manager",
				"POS User",
				"System Manager",
			}
			else 0
		)
		row["default_sales_person"] = frappe.db.get_value("User", row["user"], "pos0001_default_sales_person")
	state["cashiers"] = users
	state["sales_persons"] = {
		"mode": p.get("pos0001_sales_person_mode") or "Off",
		"multiple": 1 if ps.enable_sales_persons == "Multiple" else 0,
		"persons": frappe.get_all(
			"Sales Person",
			filters={"is_group": 0},
			fields=["name", "sales_person_name", "commission_rate", "sales_person_barcode", "enabled"],
			order_by="sales_person_name asc",
		),
	}
	state["printing"] = {
		"receipt_template": p.get("pos0001_receipt_template"),
		"receipt_footer": p.get("pos0001_receipt_footer"),
		"receipt_logo": p.get("pos0001_receipt_logo"),
		"receipt_printer": p.get("pos0001_receipt_printer"),
		"no_sale_role": p.get("pos0001_no_sale_role"),
		"label_printer": p.get("pos0001_label_printer"),
		"default_label_template": p.get("pos0001_default_label_template"),
		"label_role": p.get("pos0001_label_role"),
	}
	state["barcodes"] = {
		"rules": frappe.get_all(
			"POS Scale Barcode Rule",
			filters={"company": company},
			fields=["name", "prefix", "value_type", "decimals", "enabled"],
			order_by="priority asc, name asc",
		),
		"internal_barcode_prefix": settings.internal_barcode_prefix,
	}
	state["offline"].update({k: ps.get(k) for k, (dt, _c) in OFFLINE_FIELDS.items() if dt == "POS Settings"})
	state["checks"] = run_checks(pos_profile)
	return state


def qz_certificate_exists() -> bool:
	try:
		from pos_next.api import qz

		return os.path.exists(qz._cert_path()) and os.path.exists(qz._key_path())
	except Exception:
		return False


# ---------------------------------------------------------------- save


@frappe.whitelist()
def save_step(step: str, data: Any, pos_profile: str | None = None) -> dict:
	"""Save one wizard step and return the fresh state of the profile."""
	if step not in STEPS:
		frappe.throw(_("Unknown setup step {0}.").format(step))
	data = _data(data)
	if step == "profile":
		check_setup_access(pos_profile or None)
		pos_profile = save_profile(data, pos_profile or None)
	else:
		check_setup_access(pos_profile)
		{
			"payments": save_payments,
			"vat": save_vat,
			"cashiers": save_cashiers,
			"sales_persons": save_sales_persons,
			"printing": save_printing,
			"barcodes": save_barcodes,
			"offline": save_offline,
		}[step](pos_profile, data)
	return get_setup_state(pos_profile)


def save_profile(data: dict, pos_profile: str | None) -> str:
	for field, label in (
		("company", _("Company")),
		("warehouse", _("Warehouse")),
		("selling_price_list", _("Price List")),
		("write_off_account", _("Write Off Account")),
		("write_off_cost_center", _("Write Off Cost Center")),
	):
		if not data.get(field):
			frappe.throw(_("{0} is required.").format(label))
	values = {
		"company": data.company,
		"warehouse": data.warehouse,
		"selling_price_list": data.selling_price_list,
		"currency": data.currency or frappe.db.get_value("Company", data.company, "default_currency"),
		"customer": data.customer,
		"write_off_account": data.write_off_account,
		"write_off_cost_center": data.write_off_cost_center,
		"write_off_limit": flt(data.write_off_limit) if data.get("write_off_limit") is not None else 1,
		"disabled": cint(data.disabled),
	}
	if pos_profile:
		doc = frappe.get_doc("POS Profile", pos_profile)
		doc.update(values)
		doc.save(ignore_permissions=True)
	else:
		name = (data.get("name") or "").strip()
		if not name:
			frappe.throw(_("Enter a name for the new POS Profile."))
		if frappe.db.exists("POS Profile", name):
			frappe.throw(_("POS Profile {0} already exists. Pick it from the list to edit it.").format(name))
		doc = frappe.get_doc(
			{
				"doctype": "POS Profile",
				"__newname": name,
				"update_stock": 1,
				"payments": [{"mode_of_payment": default_cash_mode(data.company), "default": 1}],
				"applicable_for_users": [{"user": frappe.session.user, "default": 0}],
				**values,
			}
		)
		doc.insert(ignore_permissions=True)
	ensure_pos_settings(doc.name)
	return doc.name


def save_payments(pos_profile: str, data: dict) -> None:
	rows = _rows(data.get("payments"))
	if not rows:
		frappe.throw(_("Add at least one mode of payment."))
	doc = frappe.get_doc("POS Profile", pos_profile)
	company = doc.company
	seen: set[str] = set()
	payments = []
	for row in rows:
		mode = (row.get("mode_of_payment") or "").strip()
		if not mode or mode in seen:
			continue
		seen.add(mode)
		if not frappe.db.exists("Mode of Payment", mode):
			frappe.get_doc(
				{
					"doctype": "Mode of Payment",
					"mode_of_payment": mode,
					"type": row.get("type")
					if row.get("type") in ("Cash", "Bank", "General", "Phone")
					else "Bank",
					"enabled": 1,
				}
			).insert(ignore_permissions=True)
		set_mode_account(mode, company, row.get("account"))
		if not mode_account(mode, company):
			frappe.throw(_("Choose an account for {0} in company {1}.").format(mode, company))
		payments.append({"mode_of_payment": mode, "default": 1 if cint(row.get("default")) else 0})
	defaults = [p for p in payments if p["default"]]
	for p in payments:
		p["default"] = 0
	(defaults[0] if defaults else payments[0])["default"] = 1
	doc.set("payments", payments)
	doc.save(ignore_permissions=True)


def vat_template(company: str, rate: float, account: str, title: str | None = None) -> str:
	"""Find or create a Sales Taxes and Charges Template with one On Net Total row."""
	# Document names stay in English (they are data, not UI text).
	title = title or f"VAT {flt(rate):g}%"
	name = f"{title} - {company_abbr(company)}"
	if frappe.db.exists("Sales Taxes and Charges Template", name):
		return name
	doc = frappe.get_doc(
		{
			"doctype": "Sales Taxes and Charges Template",
			"title": title,
			"company": company,
			"taxes": [
				{
					"charge_type": "On Net Total",
					"account_head": account,
					"rate": rate,
					"description": title,
				}
			],
		}
	)
	doc.insert(ignore_permissions=True)
	return doc.name


def save_vat(pos_profile: str, data: dict) -> None:
	"""Tax template, "prices include VAT", company TRN and invoice title.

	POS Next decides inclusive or exclusive from POS Settings ``tax_inclusive``; its Sales
	Invoice hook sets the tax rows' "included in rate" flag to match on every sale. The
	template's On Net Total rows are set the same way here, because labels and the Item
	Wizard read "prices include VAT" from the template. A template shared with other POS
	Profiles is never flipped here: that would change those tills too.
	"""
	doc = frappe.get_doc("POS Profile", pos_profile)
	company = doc.company
	template = data.get("template")
	if not template and cint(data.get("create_template")):
		if not data.get("account"):
			frappe.throw(_("Choose the VAT account for the new tax template."))
		template = vat_template(company, flt(data.get("rate")) or 5, data.account)
	inclusive = 1 if cint(data.get("prices_include_vat")) else 0
	if template:
		t = frappe.get_doc("Sales Taxes and Charges Template", template)
		if t.company != company:
			frappe.throw(_("Tax template {0} belongs to another company.").format(template))
		rows = [
			r
			for r in t.taxes
			if r.charge_type == "On Net Total" and cint(r.included_in_print_rate) != inclusive
		]
		if rows:
			others = frappe.get_all(
				"POS Profile",
				filters={"taxes_and_charges": template, "name": ["!=", pos_profile]},
				pluck="name",
			)
			if others:
				frappe.throw(
					_(
						'Tax template {0} is also used by {1}. Changing "Prices include VAT" would change '
						"those tills too. Create a new VAT template for this profile, or change it on all of them."
					).format(template, ", ".join(others))
				)
			for row in rows:
				row.included_in_print_rate = inclusive
			t.save(ignore_permissions=True)
	doc.taxes_and_charges = template or None
	if data.get("invoice_title") in INVOICE_TITLES:
		doc.pos0001_invoice_title = data.invoice_title
	doc.save(ignore_permissions=True)
	ps = ensure_pos_settings(pos_profile)
	if cint(ps.tax_inclusive) != inclusive:
		ps.tax_inclusive = inclusive
		ps.save(ignore_permissions=True)
	if data.get("company_trn") is not None:
		trn = (data.company_trn or "").strip()
		if trn != (frappe.db.get_value("Company", company, "tax_id") or ""):
			frappe.db.set_value("Company", company, "tax_id", trn)


def save_cashiers(pos_profile: str, data: dict) -> None:
	"""Users of the profile (replaces the list) and, for System Managers, new users and roles."""
	rows = _rows(data.get("users"))
	new_users = _rows(data.get("new_users"))
	if (new_users or cint(data.get("grant_role"))) and not is_system_manager():
		frappe.throw(_("Only a System Manager can create users or give them roles."), frappe.PermissionError)
	for nu in new_users:
		email = (nu.get("email") or "").strip().lower()
		if not email:
			continue
		if not frappe.db.exists("User", email):
			user = frappe.get_doc(
				{
					"doctype": "User",
					"email": email,
					"first_name": nu.get("first_name") or email.split("@")[0],
					"last_name": nu.get("last_name") or "",
					"send_welcome_email": 0,
					"roles": [{"role": CASHIER_ROLE}],
				}
			)
			user.insert(ignore_permissions=True)
			if nu.get("password"):
				from frappe.utils.password import update_password

				update_password(email, nu.password)
		rows.append(frappe._dict({"user": email, "default": nu.get("default")}))

	seen: set[str] = set()
	users = []
	for row in rows:
		user = row.get("user")
		if not user or user in seen:
			continue
		if not frappe.db.exists("User", user):
			frappe.throw(_("User {0} does not exist.").format(user))
		seen.add(user)
		users.append({"user": user, "default": 1 if cint(row.get("default")) else 0})
		if cint(data.get("grant_role")) and user != "Administrator":
			roles = set(frappe.get_roles(user))
			if not roles & {CASHIER_ROLE, "Nexus POS Manager", "System Manager"}:
				u = frappe.get_doc("User", user)
				u.append("roles", {"role": CASHIER_ROLE})
				u.save(ignore_permissions=True)
	if not users:
		frappe.throw(_("Add at least one user to the POS Profile."))
	doc = frappe.get_doc("POS Profile", pos_profile)
	doc.set("applicable_for_users", users)
	doc.save(ignore_permissions=True)


def save_sales_persons(pos_profile: str, data: dict) -> None:
	mode = data.get("mode") or "Off"
	if mode not in SALES_PERSON_MODES:
		frappe.throw(_("Unknown sales person mode {0}.").format(mode))
	root = frappe.db.get_value("Sales Person", {"is_group": 1, "parent_sales_person": ["in", ["", None]]})
	for row in _rows(data.get("persons")):
		name = row.get("name")
		barcode = (row.get("sales_person_barcode") or "").strip() or None
		values = {
			"commission_rate": flt(row.get("commission_rate")),
			"sales_person_barcode": barcode,
			"enabled": 1 if cint(row.get("enabled", 1)) else 0,
		}
		if not name:
			values["enabled"] = 1  # a sales person added here is meant to be used
		if barcode and frappe.db.exists(
			"Sales Person", {"sales_person_barcode": barcode, "name": ["!=", name or ""]}
		):
			frappe.throw(_("Badge barcode {0} is already used by another sales person.").format(barcode))
		if name and frappe.db.exists("Sales Person", name):
			# Write only what changed, so untouched sales persons keep their state.
			current = frappe.db.get_value("Sales Person", name, list(values), as_dict=True)
			changed = {
				k: v
				for k, v in values.items()
				if (
					flt(current[k]) != flt(v)
					if k == "commission_rate"
					else (current[k] or None) != (v or None)
				)
			}
			if changed:
				frappe.db.set_value("Sales Person", name, changed)
		elif (row.get("sales_person_name") or "").strip():
			frappe.get_doc(
				{
					"doctype": "Sales Person",
					"sales_person_name": row.sales_person_name.strip(),
					"parent_sales_person": root,
					"is_group": 0,
					**values,
				}
			).insert(ignore_permissions=True)
	enabled = frappe.db.count("Sales Person", {"is_group": 0, "enabled": 1})
	if mode == "Mandatory" and not enabled:
		frappe.throw(_("Add at least one sales person before making it mandatory."))
	frappe.db.set_value("POS Profile", pos_profile, "pos0001_sales_person_mode", mode)
	# Off on the profile falls back to POS Next's setting, so Off must also be Disabled there.
	ps = ensure_pos_settings(pos_profile)
	ps.enable_sales_persons = (
		"Disabled" if mode == "Off" else ("Multiple" if cint(data.get("multiple")) else "Single")
	)
	ps.save(ignore_permissions=True)
	for row in _rows(data.get("user_defaults")):
		if row.get("user") and frappe.db.exists("User", row.user):
			sp = row.get("sales_person") or None
			if sp and not frappe.db.exists("Sales Person", sp):
				frappe.throw(_("Sales person {0} does not exist.").format(sp))
			frappe.db.set_value("User", row.user, "pos0001_default_sales_person", sp)


def save_printing(pos_profile: str, data: dict) -> None:
	doc = frappe.get_doc("POS Profile", pos_profile)
	new_printer = _data(data.get("new_receipt_printer")) if data.get("new_receipt_printer") else None
	if new_printer and (new_printer.get("printer_name") or "").strip():
		name = new_printer.printer_name.strip()
		if not frappe.db.exists("POS Printer Profile", name):
			frappe.get_doc(
				{
					"doctype": "POS Printer Profile",
					"printer_name": name,
					"purpose": "Receipt",
					"company": doc.company,
					"connection": new_printer.get("connection") or "QZ Local Printer",
					"qz_printer": new_printer.get("qz_printer"),
					"network_host": new_printer.get("network_host"),
					"network_port": cint(new_printer.get("network_port")) or 9100,
					"paper_width_mm": str(new_printer.get("paper_width_mm") or "80"),
					"drawer_kick": cint(new_printer.get("drawer_kick", 1)),
				}
			).insert(ignore_permissions=True)
		data["receipt_printer"] = name
	for field in (
		"receipt_template",
		"receipt_footer",
		"receipt_logo",
		"receipt_printer",
		"no_sale_role",
		"label_printer",
		"default_label_template",
		"label_role",
	):
		if field in data:
			doc.set(f"pos0001_{field}", data.get(field) or None)
	doc.save(ignore_permissions=True)


def save_barcodes(pos_profile: str, data: dict) -> None:
	company = frappe.db.get_value("POS Profile", pos_profile, "company")
	if cint(data.get("add_standard_rules")):
		for spec in STANDARD_SCALE_RULES:
			name = f"Scale {spec['suffix']} - {company_abbr(company)}"
			if frappe.db.exists("POS Scale Barcode Rule", name) or frappe.db.exists(
				"POS Scale Barcode Rule", {"company": company, "prefix": spec["prefix"]}
			):
				continue
			frappe.get_doc(
				{
					"doctype": "POS Scale Barcode Rule",
					"rule_name": name,
					"company": company,
					"enabled": 1,
					"priority": 10,
					"prefix": spec["prefix"],
					"total_length": 13,
					"check_digit_mode": "Validate",
					"item_code_start": 3,
					"item_code_length": 5,
					"item_match": "Scale PLU",
					"value_type": spec["value_type"],
					"uom": "Kg",
					"value_start": 8,
					"value_length": 5,
					"decimals": spec["decimals"],
				}
			).insert(ignore_permissions=True)
	for row in _rows(data.get("rules")):
		if row.get("name") and frappe.db.exists("POS Scale Barcode Rule", row.name):
			frappe.db.set_value(
				"POS Scale Barcode Rule", row.name, "enabled", 1 if cint(row.get("enabled")) else 0
			)
	if data.get("internal_barcode_prefix") is not None:
		prefix = (data.internal_barcode_prefix or "").strip()
		if prefix and not prefix.isdigit():
			frappe.throw(_("The internal barcode prefix must be digits only."))
		frappe.db.set_single_value("POS 0001 Settings", "internal_barcode_prefix", prefix)


def pos0001_settings() -> Any:
	"""POS 0001 Settings with the doctype defaults filled in where a site never saved them."""
	settings = frappe.get_single("POS 0001 Settings")
	for df in settings.meta.fields:
		if df.default is not None and settings.get(df.fieldname) in (None, "", 0) and df.reqd:
			settings.set(df.fieldname, cint(df.default) if df.fieldtype == "Int" else df.default)
	return settings


def save_offline(pos_profile: str, data: dict) -> None:
	settings = pos0001_settings()
	ps = ensure_pos_settings(pos_profile)
	for field, (doctype, cast) in OFFLINE_FIELDS.items():
		if field not in data or data.get(field) is None:
			continue
		target = settings if doctype == "POS 0001 Settings" else ps
		target.set(field, cast(data.get(field)))
	for field in ("cache_refresh_minutes", "held_cart_retention_days"):
		if data.get(field) is not None and cint(data.get(field)) < 1:
			frappe.throw(_("Cache refresh and held cart retention must be at least 1."))
	settings.save(ignore_permissions=True)
	ps.save(ignore_permissions=True)


# ---------------------------------------------------------------- health check


def _check(key: str, level: str, message: str, step: str | None = None) -> dict:
	return {"key": key, "level": level, "message": message, "step": step}


def run_checks(pos_profile: str) -> list[dict]:
	"""Green / amber / red list for the last step. ``error`` blocks selling, ``warn`` does not."""
	p = frappe.get_doc("POS Profile", pos_profile)
	ps_name = frappe.db.get_value("POS Settings", {"pos_profile": pos_profile})
	ps = frappe.get_doc("POS Settings", ps_name) if ps_name else None
	out: list[dict] = []
	add = out.append

	add(
		_check("enabled", "error", _("The POS Profile is disabled."), "profile")
		if p.disabled
		else _check("enabled", "ok", _("The POS Profile is enabled."), "profile")
	)
	if ps and cint(ps.enabled):
		add(_check("pos_settings", "ok", _("POS Settings exist for this profile."), "offline"))
	else:
		add(
			_check(
				"pos_settings",
				"error",
				_("POS Settings for this profile are missing or disabled."),
				"offline",
			)
		)

	if not p.applicable_for_users:
		add(_check("users", "error", _("No users can open this profile. Add cashiers."), "cashiers"))
	else:
		no_role = [
			r.user
			for r in p.applicable_for_users
			if r.user != "Administrator"
			and not set(frappe.get_roles(r.user))
			& {CASHIER_ROLE, "Nexus POS Manager", "POS User", "System Manager"}
		]
		if no_role:
			add(
				_check(
					"users",
					"error",
					_("Users without a POS role: {0}").format(", ".join(no_role)),
					"cashiers",
				)
			)
		else:
			add(
				_check(
					"users",
					"ok",
					_("{0} user(s) can open this profile.").format(len(p.applicable_for_users)),
					"cashiers",
				)
			)

	missing = [r.mode_of_payment for r in p.payments if not mode_account(r.mode_of_payment, p.company)]
	if not p.payments:
		add(_check("payments", "error", _("No modes of payment."), "payments"))
	elif missing:
		add(_check("payments", "error", _("No account for: {0}").format(", ".join(missing)), "payments"))
	else:
		add(_check("payments", "ok", _("{0} mode(s) of payment ready.").format(len(p.payments)), "payments"))

	if not p.taxes_and_charges:
		add(_check("vat", "warn", _("No tax template: sales will have no VAT."), "vat"))
	else:
		inclusive = cint(ps.tax_inclusive) if ps else 0
		add(
			_check(
				"vat",
				"ok",
				(
					_("VAT: {0}, prices include VAT.")
					if inclusive
					else _("VAT: {0}, added on top of prices.")
				).format(p.taxes_and_charges),
				"vat",
			)
		)
	if not frappe.db.get_value("Company", p.company, "tax_id"):
		add(_check("trn", "warn", _("The company has no Tax ID (TRN) for the tax invoice."), "vat"))

	prices = frappe.db.count("Item Price", {"price_list": p.selling_price_list})
	add(
		_check("prices", "ok", _("{0} item prices in {1}.").format(prices, p.selling_price_list), "profile")
		if prices
		else _check(
			"prices", "error", _("Price list {0} has no item prices.").format(p.selling_price_list), "profile"
		)
	)
	in_stock = frappe.db.count("Bin", {"warehouse": p.warehouse, "actual_qty": [">", 0]})
	add(
		_check("stock", "ok", _("{0} items in stock in {1}.").format(in_stock, p.warehouse), "profile")
		if in_stock
		else _check("stock", "warn", _("Warehouse {0} has no stock.").format(p.warehouse), "profile")
	)
	if not p.customer:
		add(_check("customer", "warn", _("No default (walk-in) customer."), "profile"))

	mode = p.get("pos0001_sales_person_mode") or "Off"
	if mode != "Off" and not frappe.db.count("Sales Person", {"is_group": 0, "enabled": 1}):
		add(
			_check(
				"sales_persons",
				"error",
				_("Sales person mode is {0} but there are no sales persons.").format(_(mode)),
				"sales_persons",
			)
		)
	else:
		add(_check("sales_persons", "ok", _("Sales person mode: {0}.").format(_(mode)), "sales_persons"))

	if not p.get("pos0001_receipt_printer"):
		add(
			_check(
				"printer", "warn", _("No receipt printer: receipts print through the browser."), "printing"
			)
		)
	else:
		add(_check("printer", "ok", _("Receipt printer: {0}.").format(p.pos0001_receipt_printer), "printing"))
	if not qz_certificate_exists():
		add(
			_check(
				"qz",
				"warn",
				_("No QZ Tray certificate: QZ asks the cashier to allow each print."),
				"printing",
			)
		)

	shift = frappe.db.exists(
		"POS Opening Shift", {"pos_profile": pos_profile, "status": "Open", "docstatus": 1}
	)
	add(
		_check("shift", "ok", _("A shift is open on this profile."), None)
		if shift
		else _check("shift", "warn", _("No open shift yet: the cashier opens one in the POS."), None)
	)
	return out
