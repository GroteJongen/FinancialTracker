import { expect, test } from './fixtures'

function snapshot() {
  const common = { account_kind: 'STANDARD', currency: 'PLN', native_cost: '1000.00', native_value: '1100.00', cost_pln: '1000.00', value_pln: '1100.00', gain_pln: '100.00', gain_percent: '10.00', paid_income: '0.00', quantity: '10', unit_price: '110.00', average_cost: '100.00', observed_on: '2026-11-27', reasons: [] as string[] }
  return {
    scope: 'ALL', as_of: '2026-11-28', account_count: 2, position_count: 2,
    estimated_fx: false, missing_fx: [], fx_rates: [], bond_requirements: [],
    totals: { cost: '2000.00', value: '2200.00', gain: '200.00', gain_percent: '10.00', earned_interest: '100.00', paid_income: '0.00', known_value: '2200.00', complete: true, allocation_value: [], allocation_cost: [] },
    positions: [
      { ...common, account_id: 'first', account_name: 'Rachunek akcji', label: 'Testowa spółka', asset_class: 'STOCK', price_source: 'YAHOO', quoted_at: '2026-11-27T12:00:00Z', fetched_at: '2026-11-28T10:00:00Z' },
      { ...common, account_id: 'second', account_name: 'Rachunek obligacji', label: 'TOS1129', asset_class: 'BOND', purchase_id: 'synthetic', earned_interest: '100.00', bond_calculation: 'ACCRUED', bond_interest_mode: 'CAPITALIZE', bond_current_rate: '4.40' },
    ],
  }
}

test('portfolio notes and each asset details are collapsed, accessible by keyboard, and independent', async ({ page }) => {
  await page.route('**/api/portfolio?scope=*', (route) => route.fulfill({ json: snapshot() }))
  await page.goto('/')
  const section = page.getByRole('region', { name: 'Mój portfel', exact: true })
  const marketData = page.getByRole('region', { name: 'Wyceny i notowania', exact: true })
  const info = marketData.getByRole('button', { name: 'Informacje o wycenie', exact: true })
  const explanation = marketData.getByText('Odsetki zarobione to suma', { exact: false })
  await expect(info).toHaveAttribute('aria-expanded', 'false')
  await expect(explanation).not.toBeVisible()
  await info.focus()
  await page.keyboard.press('Enter')
  await expect(info).toHaveAttribute('aria-expanded', 'true')
  await expect(explanation).toBeVisible()
  await page.keyboard.press('Space')
  await expect(explanation).not.toBeVisible()
  await section.getByRole('button', { name: 'Zakupione aktywa', exact: true }).click()
  const stock = section.getByRole('row').filter({ hasText: 'Testowa spółka' })
  const bond = section.getByRole('row').filter({ hasText: 'TOS1129' })
  const stockButton = stock.getByRole('button', { name: /^Szczegóły aktywa:/ })
  const bondButton = bond.getByRole('button', { name: /^Szczegóły aktywa:/ })
  await expect(stock.getByText('Średni koszt jednostki:', { exact: false })).not.toBeVisible()
  await expect(stock.getByText('Pobrano:', { exact: false })).not.toBeVisible()
  await expect(bond.getByText('Odsetki zarobione:', { exact: false })).not.toBeVisible()
  await stockButton.click()
  await expect(stock.getByText('Średni koszt jednostki:', { exact: false })).toBeVisible()
  await expect(stock.getByText('Pobrano:', { exact: false })).toBeVisible()
  await expect(bondButton).toHaveAttribute('aria-expanded', 'false')
  await bondButton.click()
  await expect(bond.getByText('Odsetki zarobione: 100,00 PLN')).toBeVisible()
  await expect(bond.getByRole('button', { name: 'Wycena obligacji', exact: true })).toBeVisible()
  await stockButton.click()
  await expect(stock.getByText('Pobrano:', { exact: false })).not.toBeVisible()
  await expect(bondButton).toHaveAttribute('aria-expanded', 'true')
  await page.setViewportSize({ width: 390, height: 844 })
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390)
  await page.reload()
  await expect(info).toHaveAttribute('aria-expanded', 'false')
  await section.getByRole('button', { name: 'Zakupione aktywa', exact: true }).click()
  await expect(bondButton).toHaveAttribute('aria-expanded', 'false')
})

test('missing valuations and provider failures remain visible with disclosures closed', async ({ page }) => {
  const data = snapshot()
  data.positions[0].reasons = ['missing_price']
  data.totals.complete = false
  await page.route('**/api/portfolio?scope=*', (route) => route.fulfill({ json: data }))
  await page.route('**/api/market-prices/refresh', (route) => route.fulfill({ json: { updated: 0, failed: 1, cooldown_seconds: 300 } }))
  await page.goto('/')
  const section = page.getByRole('region', { name: 'Mój portfel', exact: true })
  const marketData = page.getByRole('region', { name: 'Wyceny i notowania', exact: true })
  await expect(marketData.getByRole('button', { name: 'Informacje o wycenie', exact: true })).toHaveAttribute('aria-expanded', 'false')
  await expect(marketData.getByRole('status', { name: 'Stan Yahoo' })).toContainText('Zachowano poprzednie ceny')
  await expect(section.getByRole('status', { name: 'Kompletność portfela' })).toBeVisible()
  await section.getByRole('button', { name: 'Zakupione aktywa', exact: true }).click()
  await expect(section.getByText('Brak ceny', { exact: true })).toBeVisible()
})
