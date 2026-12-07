# Copyright (c) 2026, pos_0001 contributors
# License: AGPL-3.0. See license.txt
"""Scale items: the barcode is what users maintain; Scale PLU follows it."""

from __future__ import annotations

import frappe
from frappe.tests.utils import FrappeTestCase

from pos_next.pos_0001 import scale_items
from pos_next.pos_0001.scale_barcode import ScaleRule

RULE13 = ScaleRule.from_dict(
	{"name": "13", "prefix": "211", "total_length": 13, "item_code_start": 4, "item_code_length": 5,
	 "value_start": 9, "value_length": 4, "decimals": 3, "uom": "Kg", "check_digit_mode": "Validate"}
)
RULE12 = ScaleRule.from_dict(
	{"name": "12", "prefix": "211", "total_length": 12, "item_code_start": 4, "item_code_length": 5,
	 "value_start": 9, "value_length": 4, "decimals": 3, "uom": "Kg", "check_digit_mode": "Not Included"}
)
TEST_RULE = "POS0001 Test Scale Items 299"


class TestScaleTemplates(FrappeTestCase):
	def test_template_barcode_like_odoo(self) -> None:
		self.assertEqual(scale_items.template_barcode(RULE13, "230"), "211002300000")
		self.assertEqual(scale_items.template_barcode(RULE12, "00230"), "211002300000")

	def test_plu_from_barcode(self) -> None:
		rules = [RULE13]
		self.assertEqual(scale_items.plu_from_barcode("211002300000", rules)[0], "00230")
		self.assertEqual(scale_items.plu_from_barcode("2110023000002", rules)[0], "00230")
		self.assertIsNone(scale_items.plu_from_barcode("211002300385", rules))  # a weight, not a template
		self.assertIsNone(scale_items.plu_from_barcode("6291111111110", rules))
		self.assertIsNone(scale_items.plu_from_barcode("21100230000", rules))
		self.assertIsNone(scale_items.plu_from_barcode(None, rules))


class TestScaleItemHook(FrappeTestCase):
	@classmethod
	def setUpClass(cls) -> None:
		super().setUpClass()
		frappe.set_user("Administrator")
		company = frappe.db.get_value("Company", {}, "name")
		if not frappe.db.exists(scale_items.RULE_DOCTYPE, TEST_RULE):
			frappe.get_doc(
				{
					"doctype": scale_items.RULE_DOCTYPE,
					"rule_name": TEST_RULE,
					"enabled": 1,
					"company": company,
					"priority": 0,
					"prefix": "299",
					"total_length": 13,
					"check_digit_mode": "Validate",
					"item_code_start": 4,
					"item_code_length": 5,
					"item_match": "Scale PLU",
					"value_type": "Weight",
					"uom": "Kg",
					"value_start": 9,
					"value_length": 4,
					"decimals": 3,
				}
			).insert()

	def item(self, code: str, **values):
		doc = frappe.get_doc(
			{
				"doctype": "Item",
				"item_code": code,
				"item_name": code,
				"item_group": "All Item Groups",
				"stock_uom": "Nos",
				"is_stock_item": 0,
				**values,
			}
		)
		return doc.insert()

	def test_barcode_fills_scale_plu(self) -> None:
		doc = self.item("POS0001-SCALE-A", barcodes=[{"barcode": "299876540000"}])
		self.assertEqual((doc.scale_plu, doc.sold_on_scale), ("87654", 1))

	def test_tick_assigns_next_code_and_barcode(self) -> None:
		doc = self.item("POS0001-SCALE-B", sold_on_scale=1)
		self.assertTrue(doc.scale_plu)
		found = [scale_items.plu_from_barcode(r.barcode, scale_items.scale_rules()) for r in doc.barcodes]
		self.assertEqual([f[0] for f in found if f], [doc.scale_plu])
		second = self.item("POS0001-SCALE-C", sold_on_scale=1)
		self.assertNotEqual(second.scale_plu, doc.scale_plu)

	def test_untick_keeps_code_and_retick_reuses_it(self) -> None:
		from pos_next.pos_0001.api.barcode import _plu_map

		doc = self.item("POS0001-SCALE-D", barcodes=[{"barcode": "299876550000"}, {"barcode": "6291234567897"}])
		self.assertIn("87655", _plu_map())
		doc.sold_on_scale = 0
		doc.save()
		self.assertEqual(doc.scale_plu, "87655")
		self.assertEqual([r.barcode for r in doc.barcodes], ["299876550000", "6291234567897"])
		self.assertNotIn("87655", _plu_map())  # the POS refuses its scale labels
		doc.reload()
		doc.sold_on_scale = 1
		doc.save()
		self.assertEqual(doc.scale_plu, "87655")
		self.assertIn("87655", _plu_map())

	def test_code_follows_barcode_and_comes_back(self) -> None:
		doc = self.item("POS0001-SCALE-I", barcodes=[{"barcode": "299876590000"}])
		doc.set("barcodes", [])
		doc.save()
		self.assertEqual(doc.scale_plu, "87659")
		self.assertEqual([r.barcode for r in doc.barcodes], ["299876590000"])
		doc.scale_plu = "12345"  # typed over the API: the barcode wins
		doc.save()
		self.assertEqual(doc.scale_plu, "87659")
		doc.barcodes[0].barcode = "299876600000"
		doc.save()  # Administrator is System Manager
		self.assertEqual(doc.scale_plu, "87660")
		doc.append("barcodes", {"barcode": "299876610000"})
		with self.assertRaises(frappe.ValidationError):
			doc.save()

	def test_item_wizard_style_code_ticks_the_box(self) -> None:
		doc = self.item("POS0001-SCALE-J", scale_plu="87662")
		self.assertEqual(doc.sold_on_scale, 1)
		self.assertIn("87662", [scale_items.plu_from_barcode(r.barcode, scale_items.scale_rules())[0] for r in doc.barcodes])

	def test_same_code_twice_is_refused(self) -> None:
		self.item("POS0001-SCALE-E", barcodes=[{"barcode": "299876560000"}])
		with self.assertRaises(frappe.ValidationError):
			self.item("POS0001-SCALE-F", scale_plu="87656", sold_on_scale=1)

	def test_backfill_fills_without_overwriting(self) -> None:
		doc = self.item("POS0001-SCALE-G", barcodes=[{"barcode": "299876570000"}])
		frappe.db.set_value("Item", doc.name, {"scale_plu": None, "sold_on_scale": 0})
		other = self.item("POS0001-SCALE-H", barcodes=[{"barcode": "299876580000"}])
		frappe.db.set_value("Item", other.name, "scale_plu", "11111")
		preview = scale_items.backfill(dry_run=True)
		self.assertIn((doc.name, "87657"), preview["filled"])
		self.assertFalse(frappe.db.get_value("Item", doc.name, "scale_plu"))
		result = scale_items.backfill()
		self.assertEqual(frappe.db.get_value("Item", doc.name, ["scale_plu", "sold_on_scale"]), ("87657", 1))
		self.assertEqual(frappe.db.get_value("Item", other.name, "scale_plu"), "11111")
		self.assertTrue(any(other.name in line for line in result["conflicts"]))
