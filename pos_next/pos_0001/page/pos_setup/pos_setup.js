// Copyright (c) 2026, pos_0001 contributors
// License: AGPL-3.0. See license.txt
//
// Desk page "POS Setup Wizard" (/app/pos-setup). One guided flow that makes a POS Profile
// ready to sell. Every step saves to the server (pos_next.pos_0001.api.setup.save_step) and
// can be run again later to change an existing profile. Needs to be online; POS managers only.

const API = "pos_next.pos_0001.api.setup"

frappe.pages["pos-setup"].on_page_load = (wrapper) => {
	wrapper.pos_setup = new POSSetupWizard(wrapper)
}

frappe.pages["pos-setup"].on_page_show = (wrapper) => {
	const options = frappe.route_options || {}
	frappe.route_options = null
	if (options.pos_profile) wrapper.pos_setup.load(options.pos_profile)
}

class POSSetupWizard {
	constructor(wrapper) {
		this.page = frappe.ui.make_app_page({
			parent: wrapper,
			title: __("POS Setup Wizard"),
			single_column: true,
		})
		this.state = null
		this.profile = null
		this.current = "profile"
		this.steps = this.stepDefs()
		this.profileField = this.page.add_field({
			fieldname: "pos_profile",
			label: __("POS Profile"),
			fieldtype: "Link",
			options: "POS Profile",
			change: () => {
				const value = this.profileField.get_value()
				if (value && value !== this.profile) this.load(value)
			},
		})
		this.page.set_primary_action(
			__("New POS Profile"),
			() => this.load(null),
			"add",
		)
		this.page.set_secondary_action(__("Open POS"), () =>
			window.open("/pos", "_blank"),
		)
		this.$root = $(`
			<div class="pos-setup">
				<nav class="pos-setup-nav" aria-label="${__("Setup steps")}"></nav>
				<section class="pos-setup-panel">
					<div class="pos-setup-head"></div>
					<div class="pos-setup-form"></div>
					<div class="pos-setup-actions"></div>
				</section>
			</div>`).appendTo(this.page.body)
		this.injectStyle()
		this.load(null)
	}

	// ------------------------------------------------------------------ data

	async load(profile) {
		this.profile = profile || null
		this.profileField.set_value(this.profile || "")
		const r = await frappe.call({
			method: `${API}.get_setup_state`,
			args: { pos_profile: this.profile },
		})
		this.state = r.message
		if (!this.profile) this.current = "profile"
		this.render()
	}

	async save(stepKey, values) {
		const r = await frappe.call({
			method: `${API}.save_step`,
			args: { step: stepKey, data: values, pos_profile: this.profile },
			freeze: true,
			freeze_message: __("Saving..."),
		})
		this.state = r.message
		if (this.state.pos_profile && this.state.pos_profile !== this.profile) {
			this.profile = this.state.pos_profile
			this.profileField.set_value(this.profile)
		}
		frappe.show_alert({ message: __("Saved"), indicator: "green" })
	}

	// ------------------------------------------------------------------ render

	render() {
		this.renderNav()
		const step = this.steps.find((s) => s.key === this.current)
		const index = this.steps.indexOf(step)
		this.$root.find(".pos-setup-head").html(`
			<div class="text-muted small">${__("Step {0} of {1}", [index + 1, this.steps.length])}</div>
			<h3 class="pos-setup-title">${step.title}</h3>
			<p class="text-muted">${step.help}</p>`)
		const $form = this.$root.find(".pos-setup-form").empty()
		this.form = null
		if (step.key === "review") {
			this.renderReview($form)
		} else {
			this.form = new frappe.ui.FieldGroup({
				fields: step.fields(),
				body: $form[0],
			})
			this.form.make()
			const values = step.values ? step.values() : {}
			// Tables take their rows from df.data; the other fields from set_values.
			for (const [key, value] of Object.entries(values)) {
				const field = this.form.fields_dict[key]
				if (field?.df.fieldtype === "Table") {
					field.df.data = (value || []).map((row, i) => ({
						...row,
						idx: i + 1,
						name: row.name || `row${i}`,
					}))
					field.grid.refresh()
				}
			}
			this.form.set_values(
				Object.fromEntries(
					Object.entries(values).filter(
						([key]) => this.form.fields_dict[key]?.df.fieldtype !== "Table",
					),
				),
			)
			step.after_render?.(this.form)
		}
		this.renderActions(step, index)
	}

	renderNav() {
		const $nav = this.$root.find(".pos-setup-nav").empty()
		const checks = this.state?.checks || []
		this.steps.forEach((step, i) => {
			const locked = !this.profile && step.key !== "profile"
			const problems = checks.filter(
				(c) => c.step === step.key && c.level !== "ok",
			)
			const level = problems.some((c) => c.level === "error")
				? "error"
				: problems.length
					? "warn"
					: ""
			const $btn = $(`
				<button type="button" class="pos-setup-step ${step.key === this.current ? "active" : ""}"
					${locked ? "disabled" : ""} data-step="${step.key}">
					<span class="pos-setup-num">${i + 1}</span>
					<span class="pos-setup-label">${step.title}</span>
					${level ? `<span class="pos-setup-dot ${level}" title="${level === "error" ? __("Needs fixing") : __("Needs checking")}"></span>` : ""}
				</button>`)
			$btn.on("click", () => {
				this.current = step.key
				this.render()
			})
			$nav.append($btn)
		})
		// On phones the step list scrolls sideways; keep the current step visible.
		$nav
			.find(".active")[0]
			?.scrollIntoView({ block: "nearest", inline: "nearest" })
	}

	renderActions(step, index) {
		const $actions = this.$root.find(".pos-setup-actions").empty()
		if (index > 0) {
			$(`<button class="btn btn-default">${__("Back")}</button>`)
				.on("click", () => this.go(index - 1))
				.appendTo($actions)
		}
		if (step.key === "review") {
			$(`<button class="btn btn-default">${__("Check again")}</button>`)
				.on("click", () => this.load(this.profile).then(() => this.go(index)))
				.appendTo($actions)
			$(`<button class="btn btn-primary">${__("Open POS")}</button>`)
				.on("click", () => window.open("/pos", "_blank"))
				.appendTo($actions)
			return
		}
		if (index < this.steps.length - 1 && this.profile) {
			$(`<button class="btn btn-default">${__("Skip")}</button>`)
				.on("click", () => this.go(index + 1))
				.appendTo($actions)
		}
		$(`<button class="btn btn-primary">${__("Save and continue")}</button>`)
			.on("click", async () => {
				const values = this.form.get_values()
				if (!values) return // FieldGroup shows the missing mandatory fields
				for (const [key, field] of Object.entries(this.form.fields_dict)) {
					if (field.df.fieldtype === "Table")
						values[key] = field.grid.get_data?.() || field.df.data || []
				}
				await this.save(step.key, step.collect ? step.collect(values) : values)
				this.go(index + 1)
			})
			.appendTo($actions)
	}

	go(index) {
		this.current =
			this.steps[Math.max(0, Math.min(index, this.steps.length - 1))].key
		this.render()
		this.$root[0].scrollIntoView({ behavior: "smooth", block: "start" })
	}

	renderReview($form) {
		const checks = this.state.checks || []
		const icon = { ok: "✓", warn: "!", error: "✕" }
		const errors = checks.filter((c) => c.level === "error").length
		const $summary = $(
			`<div class="pos-setup-summary ${errors ? "error" : "ok"}"></div>`,
		).text(
			errors
				? __("{0} problem(s) must be fixed before this profile can sell.", [
						errors,
					])
				: __("This POS Profile is ready to sell."),
		)
		const $list = $('<ul class="pos-setup-checks"></ul>')
		for (const c of checks) {
			const $li = $(
				`<li class="${c.level}"><span class="pos-setup-icon">${icon[c.level]}</span></li>`,
			)
			$("<span class='pos-setup-msg'></span>").text(c.message).appendTo($li)
			const step = this.steps.find((s) => s.key === c.step)
			if (c.level !== "ok" && step) {
				$(`<button class="btn btn-xs btn-default">${__("Fix")}</button>`)
					.on("click", () => this.go(this.steps.indexOf(step)))
					.appendTo($li)
			}
			$list.append($li)
		}
		$form.append($summary, $list)
	}

	// ------------------------------------------------------------------ steps

	company() {
		return this.state?.profile?.company || this.form?.get_value("company")
	}

	stepDefs() {
		const companyFilter =
			(extra = {}) =>
			() => ({ filters: { company: this.company(), is_group: 0, ...extra } })
		return [
			{
				key: "profile",
				title: __("Store and POS Profile"),
				help: __(
					"Pick the company, warehouse and price list this till sells from. Choose an existing profile at the top to change it.",
				),
				fields: () => [
					...(this.profile
						? [
								{
									fieldtype: "HTML",
									fieldname: "editing",
									options: `<div class="pos-setup-note">${__("Editing POS Profile {0}", [frappe.utils.escape_html(this.profile)])}</div>`,
								},
							]
						: [
								{
									fieldname: "name",
									label: __("New POS Profile name"),
									fieldtype: "Data",
									reqd: 1,
									description: __("For example: Main Till, Shop 2"),
								},
							]),
					{
						fieldname: "company",
						label: __("Company"),
						fieldtype: "Link",
						options: "Company",
						reqd: 1,
						read_only: this.profile ? 1 : 0,
						change: () => this.fillCompanyDefaults(),
					},
					{
						fieldname: "warehouse",
						label: __("Warehouse"),
						fieldtype: "Link",
						options: "Warehouse",
						reqd: 1,
						get_query: companyFilter({ disabled: 0 }),
					},
					{
						fieldname: "selling_price_list",
						label: __("Price List"),
						fieldtype: "Link",
						options: "Price List",
						reqd: 1,
						get_query: () => ({ filters: { selling: 1, enabled: 1 } }),
					},
					{ fieldname: "col1", fieldtype: "Column Break" },
					{
						fieldname: "currency",
						label: __("Currency"),
						fieldtype: "Link",
						options: "Currency",
					},
					{
						fieldname: "customer",
						label: __("Walk-in customer"),
						fieldtype: "Link",
						options: "Customer",
						description: __("Used when the cashier does not pick a customer."),
					},
					{
						fieldname: "sec1",
						fieldtype: "Section Break",
						label: __("Small differences"),
						collapsible: 1,
					},
					{
						fieldname: "write_off_account",
						label: __("Write Off Account"),
						fieldtype: "Link",
						options: "Account",
						reqd: 1,
						get_query: companyFilter(),
					},
					{
						fieldname: "write_off_cost_center",
						label: __("Write Off Cost Center"),
						fieldtype: "Link",
						options: "Cost Center",
						reqd: 1,
						get_query: companyFilter(),
					},
					{
						fieldname: "write_off_limit",
						label: __("Write Off Limit"),
						fieldtype: "Float",
						description: __(
							"Unpaid differences up to this amount are written off.",
						),
					},
					...(this.profile
						? [
								{
									fieldname: "disabled",
									label: __("Disabled"),
									fieldtype: "Check",
								},
							]
						: []),
				],
				values: () => this.state.profile || {},
			},
			{
				key: "payments",
				title: __("Payments"),
				help: __(
					"How customers pay at this till. Each mode needs an account in this company. Tick one as the default.",
				),
				fields: () => [
					{
						fieldname: "payments",
						label: __("Modes of payment"),
						fieldtype: "Table",
						cannot_add_rows: false,
						in_place_edit: true,
						fields: [
							{
								fieldname: "mode_of_payment",
								label: __("Mode of Payment"),
								fieldtype: "Link",
								options: "Mode of Payment",
								in_list_view: 1,
								reqd: 1,
								columns: 3,
							},
							{
								fieldname: "type",
								label: __("Type (new modes)"),
								fieldtype: "Select",
								options: "\nCash\nBank\nGeneral\nPhone",
								in_list_view: 1,
								columns: 2,
							},
							{
								fieldname: "account",
								label: __("Account"),
								fieldtype: "Link",
								options: "Account",
								in_list_view: 1,
								columns: 3,
								get_query: companyFilter(),
							},
							{
								fieldname: "default",
								label: __("Default"),
								fieldtype: "Check",
								in_list_view: 1,
								columns: 1,
							},
						],
					},
				],
				values: () => ({ payments: this.state.payments || [] }),
			},
			{
				key: "vat",
				title: __("VAT and tax invoice"),
				help: __(
					'UAE VAT is 5%. If your shelf prices already include VAT, tick "Prices include VAT": an item priced 100 then costs 100 (VAT 4.76 inside). If not, the customer pays 105.',
				),
				fields: () => [
					{
						fieldname: "template",
						label: __("Tax template"),
						fieldtype: "Link",
						options: "Sales Taxes and Charges Template",
						get_query: () => ({ filters: { company: this.company() } }),
						depends_on: "eval:!doc.create_template",
					},
					{
						fieldname: "create_template",
						label: __("Create a new VAT template"),
						fieldtype: "Check",
					},
					{
						fieldname: "rate",
						label: __("VAT rate (%)"),
						fieldtype: "Float",
						depends_on: "create_template",
						default: 5,
					},
					{
						fieldname: "account",
						label: __("VAT account"),
						fieldtype: "Link",
						options: "Account",
						depends_on: "create_template",
						get_query: companyFilter({ account_type: "Tax" }),
					},
					{ fieldname: "col1", fieldtype: "Column Break" },
					{
						fieldname: "prices_include_vat",
						label: __("Prices include VAT"),
						fieldtype: "Check",
					},
					{
						fieldname: "invoice_title",
						label: __("Receipt title"),
						fieldtype: "Select",
						options: "Auto\nTax Invoice\nSimplified Tax Invoice",
						description: __(
							"Auto: Tax Invoice when the customer has a TRN, otherwise Simplified Tax Invoice.",
						),
					},
					{
						fieldname: "company_trn",
						label: __("Company TRN (Tax ID)"),
						fieldtype: "Data",
					},
				],
				values: () => {
					// The VAT account is only for a new template; start it empty.
					const { account, ...v } = this.state.vat || {}
					return v
				},
			},
			{
				key: "cashiers",
				title: __("Cashiers"),
				help: __(
					"Only users in this list can open this POS Profile. Tick one default user per profile if you like.",
				),
				fields: () => [
					{
						fieldname: "users",
						label: __("Users"),
						fieldtype: "Table",
						in_place_edit: true,
						fields: [
							{
								fieldname: "user",
								label: __("User"),
								fieldtype: "Link",
								options: "User",
								in_list_view: 1,
								reqd: 1,
								columns: 4,
							},
							{
								fieldname: "default",
								label: __("Default"),
								fieldtype: "Check",
								in_list_view: 1,
								columns: 1,
							},
							{
								fieldname: "has_pos_role",
								label: __("Has POS role"),
								fieldtype: "Check",
								in_list_view: 1,
								read_only: 1,
								columns: 2,
							},
						],
					},
					...(this.state?.is_system_manager
						? [
								{
									fieldname: "grant_role",
									label: __(
										"Give the POS cashier role to users who have no POS role",
									),
									fieldtype: "Check",
									default: 1,
								},
								{
									fieldname: "sec_new",
									fieldtype: "Section Break",
									label: __("Create new cashier users"),
									collapsible: 1,
								},
								{
									fieldname: "new_users",
									label: __("New users"),
									fieldtype: "Table",
									in_place_edit: true,
									fields: [
										{
											fieldname: "email",
											label: __("Email"),
											fieldtype: "Data",
											options: "Email",
											in_list_view: 1,
											reqd: 1,
											columns: 3,
										},
										{
											fieldname: "first_name",
											label: __("First name"),
											fieldtype: "Data",
											in_list_view: 1,
											columns: 2,
										},
										{
											fieldname: "password",
											label: __("Password"),
											fieldtype: "Data",
											in_list_view: 1,
											columns: 2,
										},
										{
											fieldname: "default",
											label: __("Default"),
											fieldtype: "Check",
											in_list_view: 1,
											columns: 1,
										},
									],
								},
							]
						: [
								{
									fieldname: "sm_note",
									fieldtype: "HTML",
									options: `<div class="pos-setup-note">${__("Ask a System Manager to create new users or give them roles.")}</div>`,
								},
							]),
				],
				values: () => ({ users: this.state.cashiers || [], new_users: [] }),
			},
			{
				key: "sales_persons",
				title: __("Sales persons"),
				help: __(
					"Record which salesman made each sale, for commission. Optional: the cashier may pick one. Mandatory: payment waits until one is picked.",
				),
				fields: () => [
					{
						fieldname: "mode",
						label: __("Sales person mode"),
						fieldtype: "Select",
						options: "Off\nOptional\nMandatory",
						reqd: 1,
					},
					{
						fieldname: "multiple",
						label: __("Allow several sales persons on one sale"),
						fieldtype: "Check",
						depends_on: "eval:doc.mode !== 'Off'",
					},
					{
						fieldname: "persons",
						label: __("Sales persons"),
						fieldtype: "Table",
						in_place_edit: true,
						fields: [
							{
								fieldname: "sales_person_name",
								label: __("Name"),
								fieldtype: "Data",
								in_list_view: 1,
								reqd: 1,
								columns: 3,
							},
							{
								fieldname: "commission_rate",
								label: __("Commission %"),
								fieldtype: "Float",
								in_list_view: 1,
								columns: 2,
							},
							{
								fieldname: "sales_person_barcode",
								label: __("Badge barcode"),
								fieldtype: "Data",
								in_list_view: 1,
								columns: 2,
							},
							{
								fieldname: "enabled",
								label: __("Enabled"),
								fieldtype: "Check",
								in_list_view: 1,
								columns: 1,
							},
							{
								fieldname: "sp_name",
								label: __("ID"),
								fieldtype: "Data",
								hidden: 1,
							},
						],
					},
					{
						fieldname: "user_defaults",
						label: __("Default sales person per cashier"),
						fieldtype: "Table",
						in_place_edit: true,
						cannot_add_rows: true,
						fields: [
							{
								fieldname: "user",
								label: __("User"),
								fieldtype: "Data",
								in_list_view: 1,
								read_only: 1,
								columns: 4,
							},
							{
								fieldname: "sales_person",
								label: __("Sales person"),
								fieldtype: "Link",
								options: "Sales Person",
								in_list_view: 1,
								columns: 4,
								get_query: () => ({ filters: { is_group: 0, enabled: 1 } }),
							},
						],
					},
				],
				values: () => {
					const sp = this.state.sales_persons || {}
					return {
						mode: sp.mode || "Off",
						multiple: sp.multiple,
						// Grid rows use "name" internally, so the Sales Person ID travels as sp_name.
						persons: (sp.persons || []).map((p) => ({
							...p,
							sp_name: p.name,
							name: undefined,
						})),
						user_defaults: (this.state.cashiers || []).map((u) => ({
							user: u.user,
							sales_person: u.default_sales_person,
						})),
					}
				},
				collect: (values) => ({
					...values,
					persons: (values.persons || []).map((p) => ({
						...p,
						name: p.sp_name || null,
					})),
				}),
			},
			{
				key: "printing",
				title: __("Receipt and printers"),
				help: __(
					"Receipt layout and the printers this till uses. Without a printer, receipts print through the browser.",
				),
				fields: () => [
					{
						fieldname: "receipt_template",
						label: __("Receipt print format"),
						fieldtype: "Link",
						options: "Print Format",
						get_query: () => ({ filters: { doc_type: "Sales Invoice" } }),
					},
					{
						fieldname: "receipt_logo",
						label: __("Receipt logo"),
						fieldtype: "Attach Image",
					},
					{
						fieldname: "receipt_footer",
						label: __("Receipt footer"),
						fieldtype: "Small Text",
					},
					{ fieldname: "col1", fieldtype: "Column Break" },
					{
						fieldname: "receipt_printer",
						label: __("Receipt printer"),
						fieldtype: "Link",
						options: "POS Printer Profile",
						get_query: () => ({ filters: { purpose: "Receipt", enabled: 1 } }),
					},
					{
						fieldname: "no_sale_role",
						label: __("Role allowed to open the drawer (No Sale)"),
						fieldtype: "Link",
						options: "Role",
					},
					{
						fieldname: "label_printer",
						label: __("Label printer"),
						fieldtype: "Link",
						options: "POS Printer Profile",
						get_query: () => ({ filters: { purpose: "Label", enabled: 1 } }),
					},
					{
						fieldname: "default_label_template",
						label: __("Default label template"),
						fieldtype: "Link",
						options: "POS Label Template",
						get_query: () => ({ filters: { enabled: 1 } }),
					},
					{
						fieldname: "label_role",
						label: __("Role allowed to print labels"),
						fieldtype: "Link",
						options: "Role",
					},
					{
						fieldname: "sec_new",
						fieldtype: "Section Break",
						label: __("Add a receipt printer"),
						collapsible: 1,
					},
					{
						fieldname: "np_name",
						label: __("Printer name"),
						fieldtype: "Data",
						description: __(
							"Filled in: the new printer becomes this till's receipt printer.",
						),
					},
					{
						fieldname: "np_connection",
						label: __("Connection"),
						fieldtype: "Select",
						options: "QZ Local Printer\nNetwork",
						default: "QZ Local Printer",
					},
					{
						fieldname: "np_qz_printer",
						label: __("Printer name in QZ Tray"),
						fieldtype: "Data",
						depends_on: "eval:doc.np_connection !== 'Network'",
					},
					{
						fieldname: "np_host",
						label: __("IP address"),
						fieldtype: "Data",
						depends_on: "eval:doc.np_connection === 'Network'",
					},
					{
						fieldname: "np_port",
						label: __("Port"),
						fieldtype: "Int",
						default: 9100,
						depends_on: "eval:doc.np_connection === 'Network'",
					},
					{ fieldname: "col2", fieldtype: "Column Break" },
					{
						fieldname: "np_paper",
						label: __("Paper width (mm)"),
						fieldtype: "Select",
						options: "80\n58",
						default: "80",
					},
					{
						fieldname: "np_drawer",
						label: __("Open the cash drawer after cash sales"),
						fieldtype: "Check",
						default: 1,
					},
					{
						fieldname: "sec_qz",
						fieldtype: "Section Break",
						label: __("QZ Tray (silent printing)"),
					},
					{ fieldname: "qz_html", fieldtype: "HTML" },
				],
				values: () => ({ ...(this.state.printing || {}) }),
				after_render: (form) => this.renderQz(form),
				collect: (v) => {
					const out = Object.fromEntries(
						Object.entries(v).filter(([key]) => !key.startsWith("np_")),
					)
					if (v.np_name) {
						out.new_receipt_printer = {
							printer_name: v.np_name,
							connection: v.np_connection,
							qz_printer: v.np_qz_printer,
							network_host: v.np_host,
							network_port: v.np_port,
							paper_width_mm: v.np_paper,
							drawer_kick: v.np_drawer,
						}
					}
					return out
				},
			},
			{
				key: "barcodes",
				title: __("Barcodes and scales"),
				help: __(
					"Scale labels: barcodes starting with 20 carry the weight, 22 the price. Items need a Scale PLU (5 digits) to match.",
				),
				fields: () => [
					{
						fieldname: "rules",
						label: __("Scale barcode rules"),
						fieldtype: "Table",
						in_place_edit: true,
						cannot_add_rows: true,
						fields: [
							{
								fieldname: "rule",
								label: __("Rule"),
								fieldtype: "Data",
								in_list_view: 1,
								read_only: 1,
								columns: 3,
							},
							{
								fieldname: "prefix",
								label: __("Prefix"),
								fieldtype: "Data",
								in_list_view: 1,
								read_only: 1,
								columns: 1,
							},
							{
								fieldname: "value_type",
								label: __("Value"),
								fieldtype: "Data",
								in_list_view: 1,
								read_only: 1,
								columns: 2,
							},
							{
								fieldname: "enabled",
								label: __("Enabled"),
								fieldtype: "Check",
								in_list_view: 1,
								columns: 1,
							},
						],
					},
					{
						fieldname: "add_standard_rules",
						label: __("Add the standard scale rules (20 = weight, 22 = price)"),
						fieldtype: "Check",
					},
					{
						fieldname: "internal_barcode_prefix",
						label: __("Prefix for barcodes made by the Item Wizard"),
						fieldtype: "Data",
						description: __("Digits only. 29 is free for in-store use."),
					},
				],
				values: () => {
					const b = this.state.barcodes || {}
					return {
						rules: (b.rules || []).map((r) => ({
							rule: r.name,
							prefix: r.prefix,
							value_type: __(r.value_type),
							enabled: r.enabled,
						})),
						add_standard_rules: (b.rules || []).length ? 0 : 1,
						internal_barcode_prefix: b.internal_barcode_prefix,
					}
				},
				collect: (v) => ({
					...v,
					rules: (v.rules || []).map((r) => ({
						name: r.rule,
						enabled: r.enabled,
					})),
				}),
			},
			{
				key: "offline",
				title: __("Offline and till options"),
				help: __(
					"How the till behaves without internet, and what cashiers may do. The first block applies to every till.",
				),
				fields: () => [
					{
						fieldname: "offline_negative_stock",
						label: __("Selling more than the stock while offline"),
						fieldtype: "Select",
						options: "Allow\nWarn\nBlock",
					},
					{
						fieldname: "cache_refresh_minutes",
						label: __("Refresh items and prices every (minutes)"),
						fieldtype: "Int",
					},
					{
						fieldname: "held_cart_retention_days",
						label: __("Keep held carts for (days)"),
						fieldtype: "Int",
					},
					{ fieldname: "col1", fieldtype: "Column Break" },
					{
						fieldname: "default_cash_rounding",
						label: __("Cash rounding"),
						fieldtype: "Select",
						options: "None\n0.05\n0.25\n0.50\n1.00",
					},
					{
						fieldname: "currency_symbol",
						label: __("Currency symbol"),
						fieldtype: "Select",
						options: "By language\nAED\nد.إ",
					},
					{
						fieldname: "sec2",
						fieldtype: "Section Break",
						label: __("This POS Profile"),
					},
					{
						fieldname: "allow_return",
						label: __("Allow returns"),
						fieldtype: "Check",
					},
					{
						fieldname: "allow_credit_sale",
						label: __("Allow credit sales"),
						fieldtype: "Check",
					},
					{
						fieldname: "allow_partial_payment",
						label: __("Allow partial payment"),
						fieldtype: "Check",
					},
					{ fieldname: "col2", fieldtype: "Column Break" },
					{
						fieldname: "allow_user_to_edit_rate",
						label: __("Cashier may change prices"),
						fieldtype: "Check",
					},
					{
						fieldname: "allow_user_to_edit_item_discount",
						label: __("Cashier may give item discounts"),
						fieldtype: "Check",
					},
					{
						fieldname: "max_discount_allowed",
						label: __("Maximum discount (%)"),
						fieldtype: "Float",
					},
				],
				values: () => ({ ...(this.state.offline || {}) }),
			},
			{
				key: "review",
				title: __("Check and finish"),
				help: __(
					"Everything this till needs, checked on the server. Red items stop sales; amber items are advice.",
				),
			},
		]
	}

	async fillCompanyDefaults() {
		const company = this.form?.get_value("company")
		if (!company || this.profile) return
		const r = await frappe.call({
			method: `${API}.company_defaults`,
			args: { company },
		})
		const d = r.message || {}
		const set = {}
		for (const key of [
			"warehouse",
			"selling_price_list",
			"currency",
			"customer",
			"write_off_account",
			"write_off_cost_center",
			"write_off_limit",
		]) {
			if (d[key] != null && !this.form.get_value(key)) set[key] = d[key]
		}
		this.form.set_values(set)
	}

	renderQz(form) {
		const $wrap = $(form.fields_dict.qz_html.wrapper).empty()
		if (this.state.qz_certificate) {
			$wrap.html(
				`<div class="pos-setup-note ok">${__("The QZ Tray certificate exists. Install it in QZ Tray on each till to print without prompts.")}</div>`,
			)
			return
		}
		$wrap.html(
			`<div class="pos-setup-note">${__("No QZ Tray certificate yet: QZ Tray asks the cashier to allow each print.")}</div>`,
		)
		if (this.state.is_system_manager) {
			$(
				`<button class="btn btn-sm btn-default">${__("Create QZ certificate")}</button>`,
			)
				.on("click", async () => {
					await frappe.call({
						method: "pos_next.api.qz.setup_qz_certificate",
						freeze: true,
					})
					this.state.qz_certificate = true
					frappe.show_alert({
						message: __("QZ certificate created"),
						indicator: "green",
					})
					this.renderQz(form)
				})
				.appendTo($wrap)
		}
	}

	injectStyle() {
		if (document.getElementById("pos-setup-style")) return
		$(`<style id="pos-setup-style">
			.pos-setup { display: grid; grid-template-columns: 240px 1fr; gap: 16px; padding: 16px 0; }
			.pos-setup-nav { display: flex; flex-direction: column; gap: 4px; }
			.pos-setup-step { display: flex; align-items: center; gap: 10px; min-height: 44px; padding: 8px 12px;
				border: 1px solid transparent; border-radius: 8px; background: none; text-align: start;
				color: var(--text-color); font-size: var(--text-md); }
			.pos-setup-step:hover:not(:disabled) { background: var(--fg-hover-color); }
			.pos-setup-step.active { background: var(--fg-color); border-color: var(--border-color); font-weight: 600; }
			.pos-setup-step:disabled { opacity: .45; cursor: not-allowed; }
			.pos-setup-num { flex: none; width: 26px; height: 26px; border-radius: 50%; display: grid; place-items: center;
				background: var(--control-bg); font-size: var(--text-sm); }
			.pos-setup-step.active .pos-setup-num { background: var(--primary); color: var(--white); }
			.pos-setup-label { flex: 1; }
			.pos-setup-dot { width: 8px; height: 8px; border-radius: 50%; }
			.pos-setup-dot.error { background: var(--red-500); } .pos-setup-dot.warn { background: var(--orange-500); }
			.pos-setup-panel { background: var(--fg-color); border: 1px solid var(--border-color); border-radius: 12px; padding: 20px 24px; min-width: 0; }
			.pos-setup-title { margin: 4px 0 6px; }
			.pos-setup-actions { display: flex; gap: 8px; justify-content: flex-end; border-top: 1px solid var(--border-color);
				padding-top: 16px; margin-top: 8px; flex-wrap: wrap; }
			.pos-setup-actions .btn { min-height: 40px; min-width: 96px; }
			.pos-setup-note { padding: 10px 12px; border-radius: 8px; background: var(--control-bg); margin-bottom: 12px; }
			.pos-setup-note.ok { background: var(--green-50, #ecfdf3); }
			.pos-setup-summary { padding: 12px 16px; border-radius: 8px; font-weight: 600; margin-bottom: 12px; }
			.pos-setup-summary.ok { background: var(--green-50, #ecfdf3); color: var(--green-700, #15803d); }
			.pos-setup-summary.error { background: var(--red-50, #fef2f2); color: var(--red-700, #b91c1c); }
			.pos-setup-checks { list-style: none; padding: 0; margin: 0; }
			.pos-setup-checks li { display: flex; align-items: center; gap: 10px; padding: 10px 4px; border-bottom: 1px solid var(--border-color); }
			.pos-setup-msg { flex: 1; }
			.pos-setup-icon { flex: none; width: 24px; height: 24px; border-radius: 50%; display: grid; place-items: center; font-weight: 700; color: #fff; }
			.pos-setup-checks li.ok .pos-setup-icon { background: var(--green-500, #22c55e); }
			.pos-setup-checks li.warn .pos-setup-icon { background: var(--orange-500, #f97316); }
			.pos-setup-checks li.error .pos-setup-icon { background: var(--red-500, #ef4444); }
			@media (max-width: 768px) {
				.pos-setup { grid-template-columns: 1fr; }
				.pos-setup-nav { flex-direction: row; overflow-x: auto; }
				.pos-setup-label { white-space: nowrap; }
				.pos-setup-panel { padding: 16px; }
			}
		</style>`).appendTo(document.head)
	}
}
