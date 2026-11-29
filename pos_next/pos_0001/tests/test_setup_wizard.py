# Copyright (c) 2026, pos_0001 contributors
# License: AGPL-3.0. See license.txt
"""POS Setup Wizard (Desk page pos-setup): access, every step, and the health check.

Uses the demo company from pos_next/pos_0001/demo/seed.py (created by tests/setup.py).
"""

from __future__ import annotations

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import flt

from pos_next.pos_0001.api import setup as wiz
from pos_next.pos_0001.demo.seed import ABBR, COMPANY, PRICE_LIST, TAX_TEMPLATE, WAREHOUSE
from pos_next.pos_0001.tests.test_sync import CASHIER, PROFILE, _ensure_outsider

NEW_PROFILE = "POS0001 Setup Test Till"
NEW_USER = "pos0001-setup-new@pos.test"
NEW_PERSON = "POS0001 Setup Test Seller"
NEW_PRINTER = "POS0001 Setup Test Printer"


def _new_profile() -> str:
	if frappe.db.exists("POS Profile", NEW_PROFILE):
		return NEW_PROFILE
	defaults = wiz.company_defaults(COMPANY)
	state = wiz.save_step(
		"profile", {"name": NEW_PROFILE, "company": COMPANY, **defaults, "warehouse": WAREHOUSE}
	)
	return state["pos_profile"]


def _check(state: dict, key: str) -> dict:
	return next(c for c in state["checks"] if c["key"] == key)


class TestSetupWizard(FrappeTestCase):
	def setUp(self) -> None:
		frappe.set_user("Administrator")

	def tearDown(self) -> None:
		frappe.set_user("Administrator")

	def test_only_pos_managers(self) -> None:
		for user in (CASHIER, _ensure_outsider(), "Guest"):
			frappe.set_user(user)
			with self.assertRaises(frappe.PermissionError):
				wiz.get_setup_state()
			with self.assertRaises(frappe.PermissionError):
				wiz.save_step("offline", {"cache_refresh_minutes": 9}, PROFILE)

	def test_company_defaults(self) -> None:
		d = wiz.company_defaults(COMPANY)
		self.assertEqual(d["currency"], "AED")
		self.assertTrue(d["warehouse"])
		self.assertTrue(d["write_off_account"])
		self.assertTrue(d["write_off_cost_center"])

	def test_create_profile(self) -> None:
		name = _new_profile()
		p = frappe.get_doc("POS Profile", name)
		self.assertEqual(p.company, COMPANY)
		self.assertEqual(p.selling_price_list, PRICE_LIST)
		self.assertEqual(len(p.payments), 1)
		self.assertEqual(p.payments[0].default, 1)
		self.assertEqual(
			frappe.db.get_value("Mode of Payment", p.payments[0].mode_of_payment, "type"), "Cash"
		)
		self.assertIn("Administrator", [u.user for u in p.applicable_for_users])
		self.assertTrue(frappe.db.exists("POS Settings", {"pos_profile": name}))
		with self.assertRaises(frappe.ValidationError):
			wiz.save_step(
				"profile", {"name": NEW_PROFILE, "company": COMPANY, **wiz.company_defaults(COMPANY)}
			)

	def test_edit_profile_keeps_name(self) -> None:
		name = _new_profile()
		state = wiz.get_setup_state(name)
		values = {**state["profile"], "write_off_limit": 2}
		state = wiz.save_step("profile", values, name)
		self.assertEqual(state["pos_profile"], name)
		self.assertEqual(frappe.db.get_value("POS Profile", name, "write_off_limit"), 2)

	def test_payments(self) -> None:
		name = _new_profile()
		bank = frappe.db.get_value("Account", {"company": COMPANY, "account_type": "Bank", "is_group": 0})
		state = wiz.save_step(
			"payments",
			{
				"payments": [
					{"mode_of_payment": "Cash", "default": 0},
					{"mode_of_payment": "POS0001 Setup Card", "type": "Bank", "account": bank, "default": 1},
					{"mode_of_payment": "POS0001 Setup Card", "default": 1},  # duplicate row ignored
				]
			},
			name,
		)
		rows = {r["mode_of_payment"]: r for r in state["payments"]}
		self.assertEqual(set(rows), {"Cash", "POS0001 Setup Card"})
		self.assertEqual(rows["POS0001 Setup Card"]["default"], 1)
		self.assertEqual(rows["Cash"]["default"], 0)
		self.assertEqual(rows["POS0001 Setup Card"]["account"], bank)
		self.assertEqual(_check(state, "payments")["level"], "ok")
		with self.assertRaises(frappe.ValidationError):
			wiz.save_step(
				"payments",
				{"payments": [{"mode_of_payment": "POS0001 Setup No Account", "type": "Bank"}]},
				name,
			)

	def test_vat_shared_template(self) -> None:
		"""Main Till and Express Till use the demo template with prices excluding VAT."""
		name = _new_profile()
		state = wiz.save_step(
			"vat",
			{
				"template": TAX_TEMPLATE,
				"prices_include_vat": 0,
				"invoice_title": "Tax Invoice",
				"company_trn": "100000000000003",
			},
			name,
		)
		self.assertEqual(state["vat"]["prices_include_vat"], 0)
		self.assertEqual(frappe.db.get_value("POS Profile", name, "taxes_and_charges"), TAX_TEMPLATE)
		self.assertEqual(frappe.db.get_value("POS Profile", name, "pos0001_invoice_title"), "Tax Invoice")
		self.assertEqual(_check(state, "vat")["level"], "ok")
		# Flipping a template that other profiles use would change those tills: refused.
		with self.assertRaises(frappe.ValidationError):
			wiz.save_step("vat", {"template": TAX_TEMPLATE, "prices_include_vat": 1}, name)
		rows = frappe.get_all(
			"Sales Taxes and Charges",
			filters={"parent": TAX_TEMPLATE, "charge_type": "On Net Total"},
			pluck="included_in_print_rate",
		)
		self.assertFalse(any(rows))
		self.assertEqual(frappe.db.get_value("POS Settings", {"pos_profile": name}, "tax_inclusive"), 0)

	def test_vat_new_template(self) -> None:
		name = _new_profile()
		account = frappe.db.get_value("Account", {"company": COMPANY, "account_type": "Tax", "is_group": 0})
		wiz.save_step(
			"vat", {"create_template": 1, "rate": 5, "account": account, "prices_include_vat": 1}, name
		)
		template = frappe.db.get_value("POS Profile", name, "taxes_and_charges")
		self.assertTrue(template.endswith(f" - {ABBR}"))
		t = frappe.get_doc("Sales Taxes and Charges Template", template)
		self.assertEqual(t.taxes[0].rate, 5)
		self.assertEqual(t.taxes[0].included_in_print_rate, 1)
		self.assertEqual(frappe.db.get_value("POS Settings", {"pos_profile": name}, "tax_inclusive"), 1)
		# Only this profile uses the new template, so it can be switched back.
		wiz.save_step("vat", {"template": template, "prices_include_vat": 0}, name)
		self.assertEqual(
			frappe.db.get_value("Sales Taxes and Charges", {"parent": template}, "included_in_print_rate"), 0
		)
		self.assertEqual(frappe.db.get_value("POS Settings", {"pos_profile": name}, "tax_inclusive"), 0)

	def test_cashiers(self) -> None:
		name = _new_profile()
		state = wiz.save_step(
			"cashiers",
			{
				"users": [{"user": "Administrator"}, {"user": CASHIER}],
				"new_users": [
					{"email": NEW_USER, "first_name": "Setup", "password": "Setup-Test-1234", "default": 1}
				],
				"grant_role": 1,
			},
			name,
		)
		users = {u["user"]: u for u in state["cashiers"]}
		self.assertEqual(set(users), {"Administrator", CASHIER, NEW_USER})
		self.assertEqual(users[NEW_USER]["default"], 1)
		self.assertEqual(users[NEW_USER]["has_pos_role"], 1)
		self.assertIn(wiz.CASHIER_ROLE, frappe.get_roles(NEW_USER))
		self.assertEqual(_check(state, "users")["level"], "ok")
		with self.assertRaises(frappe.ValidationError):
			wiz.save_step("cashiers", {"users": []}, name)

	def test_cashiers_new_user_needs_system_manager(self) -> None:
		name = _new_profile()
		manager = "pos0001-setup-manager@pos.test"
		if not frappe.db.exists("User", manager):
			frappe.get_doc(
				{
					"doctype": "User",
					"email": manager,
					"first_name": "Manager",
					"send_welcome_email": 0,
					"roles": [{"role": "Nexus POS Manager"}],
				}
			).insert(ignore_permissions=True)
		frappe.set_user(manager)
		wiz.get_setup_state(name)  # a POS manager may use the wizard
		with self.assertRaises(frappe.PermissionError):
			wiz.save_step(
				"cashiers",
				{"users": [{"user": CASHIER}], "new_users": [{"email": "x-pos0001@pos.test"}]},
				name,
			)
		with self.assertRaises(frappe.PermissionError):
			wiz.save_step("cashiers", {"users": [{"user": CASHIER}], "grant_role": 1}, name)

	def test_sales_persons(self) -> None:
		name = _new_profile()
		state = wiz.save_step(
			"sales_persons",
			{
				"mode": "Optional",
				"multiple": 1,
				"persons": [
					{
						"sales_person_name": NEW_PERSON,
						"commission_rate": 2.5,
						"sales_person_barcode": "POS0001SETUP1",
					}
				],
				"user_defaults": [{"user": "Administrator", "sales_person": NEW_PERSON}],
			},
			name,
		)
		self.assertEqual(state["sales_persons"]["mode"], "Optional")
		self.assertEqual(
			frappe.db.get_value("POS Settings", {"pos_profile": name}, "enable_sales_persons"), "Multiple"
		)
		self.assertEqual(flt(frappe.db.get_value("Sales Person", NEW_PERSON, "commission_rate")), 2.5)
		self.assertEqual(
			frappe.db.get_value("User", "Administrator", "pos0001_default_sales_person"), NEW_PERSON
		)
		# Off must also switch POS Next's setting off, or the profile would fall back to Mandatory.
		wiz.save_step("sales_persons", {"mode": "Off"}, name)
		self.assertEqual(
			frappe.db.get_value("POS Settings", {"pos_profile": name}, "enable_sales_persons"), "Disabled"
		)
		from pos_next.pos_0001.api.sales_person import mode_for_profile

		self.assertEqual(mode_for_profile(name).mode, "Off")
		with self.assertRaises(frappe.ValidationError):
			wiz.save_step(
				"sales_persons",
				{
					"mode": "Optional",
					"persons": [
						{"sales_person_name": "POS0001 Setup Dup", "sales_person_barcode": "POS0001SETUP1"}
					],
				},
				name,
			)
		frappe.db.set_value("User", "Administrator", "pos0001_default_sales_person", None)

	def test_sales_persons_keeps_untouched_rows(self) -> None:
		"""Saving the list as shown must not re-enable a disabled sales person."""
		name = _new_profile()
		disabled = "POS0001 Setup Disabled Seller"
		if not frappe.db.exists("Sales Person", disabled):
			root = frappe.db.get_value(
				"Sales Person", {"is_group": 1, "parent_sales_person": ["in", ["", None]]}
			)
			frappe.get_doc(
				{"doctype": "Sales Person", "sales_person_name": disabled, "parent_sales_person": root}
			).insert(ignore_permissions=True)
		frappe.db.set_value("Sales Person", disabled, "enabled", 0)
		persons = wiz.get_setup_state(name)["sales_persons"]["persons"]
		wiz.save_step("sales_persons", {"mode": "Off", "persons": persons}, name)
		self.assertEqual(frappe.db.get_value("Sales Person", disabled, "enabled"), 0)

	def test_printing(self) -> None:
		name = _new_profile()
		state = wiz.save_step(
			"printing",
			{
				"receipt_footer": "Thank you",
				"new_receipt_printer": {
					"printer_name": NEW_PRINTER,
					"connection": "Network",
					"network_host": "192.168.1.50",
				},
			},
			name,
		)
		self.assertEqual(state["printing"]["receipt_printer"], NEW_PRINTER)
		self.assertEqual(state["printing"]["receipt_footer"], "Thank you")
		printer = frappe.get_doc("POS Printer Profile", NEW_PRINTER)
		self.assertEqual(printer.network_port, 9100)
		self.assertEqual(printer.company, COMPANY)
		self.assertEqual(_check(state, "printer")["level"], "ok")

	def test_barcodes(self) -> None:
		name = _new_profile()
		before = frappe.db.count("POS Scale Barcode Rule", {"company": COMPANY})
		wiz.save_step("barcodes", {"add_standard_rules": 1, "internal_barcode_prefix": "29"}, name)
		after = frappe.db.count("POS Scale Barcode Rule", {"company": COMPANY})
		# The demo company already has rules for prefixes 20 and 22, so nothing is duplicated.
		self.assertEqual(before, after)
		with self.assertRaises(frappe.ValidationError):
			wiz.save_step("barcodes", {"internal_barcode_prefix": "2A"}, name)

	def test_offline(self) -> None:
		name = _new_profile()
		state = wiz.save_step(
			"offline", {"cache_refresh_minutes": 7, "allow_return": 1, "max_discount_allowed": 10}, name
		)
		self.assertEqual(state["offline"]["cache_refresh_minutes"], 7)
		self.assertEqual(state["offline"]["allow_return"], 1)
		self.assertEqual(
			frappe.db.get_value("POS Settings", {"pos_profile": name}, "max_discount_allowed"), 10
		)
		with self.assertRaises(frappe.ValidationError):
			wiz.save_step("offline", {"cache_refresh_minutes": 0}, name)
		wiz.save_step("offline", {"cache_refresh_minutes": 5}, name)

	def test_checks(self) -> None:
		name = _new_profile()
		frappe.db.set_value("POS Profile", name, "pos0001_sales_person_mode", "Mandatory")
		state = wiz.get_setup_state(name)
		levels = {c["key"]: c["level"] for c in state["checks"]}
		self.assertEqual(levels["enabled"], "ok")
		self.assertEqual(levels["prices"], "ok")
		self.assertIn(levels["sales_persons"], ("ok", "error"))
		frappe.db.set_value("POS Profile", name, "disabled", 1)
		self.assertEqual(_check(wiz.get_setup_state(name), "enabled")["level"], "error")
		frappe.db.set_value("POS Profile", name, {"disabled": 0, "pos0001_sales_person_mode": "Off"})

	def test_unknown_step(self) -> None:
		with self.assertRaises(frappe.ValidationError):
			wiz.save_step("nope", {}, PROFILE)
