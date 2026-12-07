# Copyright (c) 2026, pos_0001 contributors
# License: AGPL-3.0. See license.txt
"""Scale items: fill Scale PLU and Sold on Scale from scale barcodes (for example 211002300000)."""

from pos_next.pos_0001.scale_items import backfill


def execute():
	# Custom fields of pos_0001 (Sold on Scale) are synced after patches: create them first.
	from frappe.modules.utils import sync_customizations

	sync_customizations("pos_next")
	result = backfill()
	print(f"Scale items: {len(result['filled'])} Scale PLU filled, {result['flagged']} items Sold on Scale.")
	for line in result["conflicts"]:
		print(f"Scale items, not changed: {line}")
