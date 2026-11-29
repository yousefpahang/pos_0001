// POS Setup Wizard (Desk page /app/pos-setup): a manager creates a new POS Profile and walks
// all nine steps with the real buttons, and the last step says the profile is ready to sell.
// Also: the workspace shortcut, Arabic RTL layout without horizontal overflow, and no
// console errors. The test profile is deleted afterwards.
import { expect, request, test } from "@playwright/test"

const ADMIN = { usr: "Administrator", pwd: "admin" }
const PROFILE = `E2E Setup ${Date.now()}`
// The workspace dashboard chart (Frappe Charts) logs this for an empty series; not ours.
const IGNORABLE = [
	/status of 4\d\d/,
	/socket\.io/i,
	/WebSocket connection/,
	/<rect> attribute width: A negative value/,
]

function watchErrors(page) {
	const errors = []
	page.on("console", (msg) => {
		if (msg.type() === "error") errors.push(msg.text())
	})
	page.on("pageerror", (err) => errors.push(`pageerror: ${err.message}`))
	page.on("response", (res) => {
		if (res.status() >= 500) errors.push(`HTTP ${res.status()} ${res.url()}`)
	})
	return errors
}

const unexpected = (errors) =>
	errors.filter((e) => !IGNORABLE.some((re) => re.test(e)))

// A separate API session: once the Desk page loads, the browser session needs a CSRF token.
async function setLanguage(_page, lang) {
	const api = await request.newContext({
		baseURL: process.env.POS_E2E_BASE_URL || "http://localhost:8001",
	})
	expect(
		(await api.post("/api/method/login", { data: ADMIN })).ok(),
	).toBeTruthy()
	const res = await api.post("/api/method/frappe.client.set_value", {
		data: {
			doctype: "User",
			name: "Administrator",
			fieldname: "language",
			value: lang,
		},
	})
	expect(res.ok(), await res.text()).toBeTruthy()
	await api.dispose()
}

const panel = (page) => page.locator(".pos-setup-panel")
const title = (page) => panel(page).locator(".pos-setup-title")
const saveAndContinue = (page) =>
	panel(page).locator(".pos-setup-actions .btn-primary")

test.describe("POS Setup Wizard", () => {
	test.afterAll(async ({ browser }) => {
		const page = await browser.newPage()
		await page.request.post("/api/method/login", { data: ADMIN })
		await setLanguage(page, "en")
		await page.request.post("/api/method/frappe.client.delete", {
			data: { doctype: "POS Settings", name: await settingsName(page) },
		})
		await page.request.post("/api/method/frappe.client.delete", {
			data: { doctype: "POS Profile", name: PROFILE },
		})
		await page.close()
	})

	async function settingsName(page) {
		const res = await page.request.get("/api/method/frappe.client.get_value", {
			params: {
				doctype: "POS Settings",
				filters: JSON.stringify({ pos_profile: PROFILE }),
				fieldname: "name",
			},
		})
		return (await res.json()).message?.name
	}

	test("creates a profile through all steps and reports it ready", async ({
		page,
	}) => {
		const errors = watchErrors(page)
		expect(
			(await page.request.post("/api/method/login", { data: ADMIN })).ok(),
		).toBeTruthy()
		await setLanguage(page, "en")

		await page.goto("/app/pos-0001")
		await page.getByText("POS Setup Wizard", { exact: true }).first().click()
		await expect(page).toHaveURL(/\/app\/pos-setup/)
		await expect(title(page)).toHaveText("Store and POS Profile")
		// Until a profile exists only step 1 can be opened.
		await expect(
			page.locator('.pos-setup-step[data-step="payments"]'),
		).toBeDisabled()

		await panel(page).locator('input[data-fieldname="name"]').fill(PROFILE)
		const company = panel(page).locator('input[data-fieldname="company"]')
		await company.fill("Demo Trading LLC")
		await company.blur()
		// Picking the company fills warehouse, price list and write-off defaults.
		await expect(
			panel(page).locator('input[data-fieldname="warehouse"]'),
		).not.toHaveValue("")
		await expect(
			panel(page).locator('input[data-fieldname="write_off_account"]'),
		).not.toHaveValue("")
		await saveAndContinue(page).click()

		await expect(title(page)).toHaveText("Payments")
		await expect(
			page.locator('input[data-fieldname="pos_profile"]'),
		).toHaveValue(PROFILE)
		await expect(
			panel(page).getByText("Cash", { exact: true }).first(),
		).toBeVisible()
		await saveAndContinue(page).click()

		await expect(title(page)).toHaveText("VAT and tax invoice")
		const template = panel(page).locator('input[data-fieldname="template"]')
		await template.fill("UAE VAT 5% - DTL")
		await template.blur()
		// The demo template is shared with Main Till (prices exclude VAT), so keep it that way.
		await expect(
			panel(page).locator('input[data-fieldname="prices_include_vat"]'),
		).not.toBeChecked()
		await saveAndContinue(page).click()

		for (const next of [
			"Cashiers",
			"Sales persons",
			"Receipt and printers",
			"Barcodes and scales",
			"Offline and till options",
		]) {
			await expect(title(page)).toHaveText(next)
			await saveAndContinue(page).click()
		}

		await expect(title(page)).toHaveText("Check and finish")
		await expect(panel(page).locator(".pos-setup-summary.ok")).toHaveText(
			"This POS Profile is ready to sell.",
		)
		await expect(panel(page).getByText("added on top of prices")).toBeVisible()
		expect(
			await panel(page).locator(".pos-setup-checks li.error").count(),
		).toBe(0)

		const inclusive = await page.request.get(
			"/api/method/frappe.client.get_value",
			{
				params: {
					doctype: "POS Settings",
					filters: JSON.stringify({ pos_profile: PROFILE }),
					fieldname: "tax_inclusive",
				},
			},
		)
		expect((await inclusive.json()).message.tax_inclusive).toBe(0)
		expect(unexpected(errors)).toEqual([])
	})

	test("Arabic RTL layout fits on a phone and a desktop", async ({ page }) => {
		const errors = watchErrors(page)
		await page.request.post("/api/method/login", { data: ADMIN })
		await setLanguage(page, "ar")
		for (const size of [
			{ width: 1366, height: 900 },
			{ width: 390, height: 844 },
		]) {
			await page.setViewportSize(size)
			await page.goto("/app/pos-setup")
			await expect(page.locator("html")).toHaveAttribute("dir", "rtl")
			await expect(title(page)).toHaveText("المتجر وملف نقطة البيع")
			const overflow = await page.evaluate(
				() => document.documentElement.scrollWidth - window.innerWidth,
			)
			expect(overflow).toBeLessThanOrEqual(0)
			// Step buttons keep a 44 px touch target.
			const height = await page
				.locator(".pos-setup-step")
				.first()
				.evaluate((el) => el.offsetHeight)
			expect(height).toBeGreaterThanOrEqual(44)
		}
		await setLanguage(page, "en")
		expect(unexpected(errors)).toEqual([])
	})
})
