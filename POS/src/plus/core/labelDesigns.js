// Copyright (c) 2026, pos_0001 contributors
// License: AGPL-3.0. See license.txt
//
// Labels that the tenant designs in Print Designer (app y0001_labels, Label Design with
// Print From = Item). The server makes the PDF (pos_0001.api.labels.render_design), so these
// labels print only online. Pure JavaScript: the label store and the panel use it.

/** Names of designs in the template list start with this (same as DESIGN_PREFIX on the server). */
export const DESIGN_PREFIX = "design:"
export const DESIGN_LANGUAGE = "DESIGN"

/**
 * @typedef {Object} LabelDesign  One entry of get_label_cache().designs.
 * @property {string} name
 * @property {number} width_cm
 * @property {number} height_cm
 * @property {number} [is_default]
 */

/**
 * Designs as entries of the POS template list.
 * @param {LabelDesign[]} designs
 * @returns {Array<Record<string, any>>}
 */
export function designTemplates(designs) {
	return (designs || [])
		.filter((d) => d?.name)
		.map((d) => ({
			name: DESIGN_PREFIX + d.name,
			template_name: d.name,
			language: DESIGN_LANGUAGE,
			is_design: true,
			is_default: Number(d.is_default) || 0,
			width_cm: Number(d.width_cm) || 0,
			height_cm: Number(d.height_cm) || 0,
		}))
}

/** @param {Record<string, any>|null|undefined} template */
export function isDesign(template) {
	return Boolean(template?.is_design)
}

/**
 * Template to show: keep the current one if it can print, else the first preferred one that can,
 * else the first. Designs need the server, so offline they are skipped.
 * @param {Array<Record<string, any>>} templates
 * @param {string} current
 * @param {Array<string|null|undefined>|string|null|undefined} preferred  the cache's
 *   default_template, then its offline_template (the default without designs)
 * @param {boolean} offline
 * @returns {string}
 */
export function pickTemplate(templates, current, preferred, offline) {
	const usable = (templates || []).filter((t) => !(offline && isDesign(t)))
	const names = usable.map((t) => t.name)
	if (current && names.includes(current)) return current
	for (const name of [preferred].flat()) {
		if (name && names.includes(name)) return name
	}
	return names[0] || ""
}

/**
 * Where a design is printed: straight to the till's label printer through QZ Tray, when it is
 * a printer installed on this computer with its name set; otherwise as a PDF in a new tab.
 * A network label printer only takes its own language (ZPL / TSPL), not a PDF.
 * @param {Record<string, any>|null|undefined} printer  label printer profile
 * @returns {"qz"|"pdf"}
 */
export function designOutput(printer) {
	if (!printer || printer.connection === "Network" || !printer.qz_printer)
		return "pdf"
	return "qz"
}

/**
 * Rows as the server takes them (it works out barcode, price and names again).
 * @param {Array<Record<string, any>>} rows resolved rows
 */
export function serverRows(rows) {
	return (rows || []).map((r) => ({
		item_code: r.item_code,
		uom: r.uom,
		qty: r.qty,
		price: r.price_override ?? null,
		scale_rule: r.scale_rule || null,
		scale_value: r.scale_value || null,
	}))
}
