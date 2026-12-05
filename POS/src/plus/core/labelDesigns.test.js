import { describe, expect, it } from "vitest"
import {
	DESIGN_PREFIX,
	designOutput,
	designTemplates,
	isDesign,
	pickTemplate,
	serverRows,
} from "./labelDesigns.js"

const DESIGNS = [
	{ name: "Item Label 3.8x2.5", width_cm: 3.8, height_cm: 2.5, is_default: 1 },
	{ name: "Shelf", width_cm: "5", height_cm: "3" },
	{ width_cm: 1 },
]
const BUILT_IN = [
	{ name: "Shelf Label 38x25 (ZPL)", language: "ZPL" },
	{ name: "A4 Sheet 3x8 (PDF)", language: "PDF" },
]

describe("label designs", () => {
	it("become template entries with a prefix that cannot clash", () => {
		const t = designTemplates(DESIGNS)
		expect(t.map((x) => x.name)).toEqual([
			`${DESIGN_PREFIX}Item Label 3.8x2.5`,
			`${DESIGN_PREFIX}Shelf`,
		])
		expect(t[1]).toMatchObject({
			template_name: "Shelf",
			width_cm: 5,
			height_cm: 3,
			is_default: 0,
		})
		expect(isDesign(t[0])).toBe(true)
		expect(isDesign(BUILT_IN[0])).toBe(false)
		expect(designTemplates(undefined)).toEqual([])
	})

	it("are skipped offline when a template is picked", () => {
		const all = [...BUILT_IN, ...designTemplates(DESIGNS)]
		const design = `${DESIGN_PREFIX}Item Label 3.8x2.5`
		expect(pickTemplate(all, "", design, false)).toBe(design)
		expect(pickTemplate(all, "", design, true)).toBe("Shelf Label 38x25 (ZPL)")
		// Offline, a design that was chosen falls back to the default built-in template.
		expect(pickTemplate(all, design, "A4 Sheet 3x8 (PDF)", true)).toBe(
			"A4 Sheet 3x8 (PDF)",
		)
		expect(pickTemplate(all, "A4 Sheet 3x8 (PDF)", design, false)).toBe(
			"A4 Sheet 3x8 (PDF)",
		)
		expect(pickTemplate([], "x", "y", false)).toBe("")
		// Default design offline: the till's own default (for its ZPL printer), not the first one.
		const withEpl = [{ name: "EPL", language: "EPL" }, ...all]
		expect(
			pickTemplate(withEpl, design, [design, "Shelf Label 38x25 (ZPL)"], true),
		).toBe("Shelf Label 38x25 (ZPL)")
		expect(
			pickTemplate(withEpl, "", [design, "Shelf Label 38x25 (ZPL)"], false),
		).toBe(design)
	})

	it("go to a local label printer, else open as a PDF", () => {
		expect(
			designOutput({ connection: "QZ Local Printer", qz_printer: "XP-365B" }),
		).toBe("qz")
		expect(
			designOutput({ connection: "QZ Local Printer", qz_printer: "" }),
		).toBe("pdf")
		expect(
			designOutput({
				connection: "Network",
				qz_printer: "X",
				network_host: "1.2.3.4",
			}),
		).toBe("pdf")
		expect(designOutput(null)).toBe("pdf")
	})

	it("send only what the server needs", () => {
		const rows = serverRows([
			{
				item_code: "A",
				uom: "Kg",
				qty: 2,
				price: 9,
				price_label: "AED 9.00",
				scale_rule: "R",
				scale_value: 1.25,
			},
			{ item_code: "B", uom: "Nos", qty: 1, price_override: 7.5 },
		])
		expect(rows).toEqual([
			{
				item_code: "A",
				uom: "Kg",
				qty: 2,
				price: null,
				scale_rule: "R",
				scale_value: 1.25,
			},
			{
				item_code: "B",
				uom: "Nos",
				qty: 1,
				price: 7.5,
				scale_rule: null,
				scale_value: null,
			},
		])
	})
})
