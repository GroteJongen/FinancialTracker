import { expect, test } from './fixtures'
import type { Page } from '@playwright/test'

async function openChart(page: Page, gap = false) {
  await page.route('**/api/portfolio/history?*', (route) => {
    const taxed = new URL(route.request().url()).searchParams.get('tax_enabled') === 'true'
    const points = [
      { date: '2026-01-01', contributions: '1000.00', capital: '1000.00', value: '1000.00', gain: '0.00', gain_percent: '0.00', gross_value: '1000.00', tax: '0.00' },
      { date: '2026-02-01', contributions: '1500.00', capital: '1500.00', value: gap ? null : taxed ? '1621.50' : '1650.00', gain: gap ? null : taxed ? '121.50' : '150.00', gain_percent: gap ? null : taxed ? '8.10' : '10.00', gross_value: gap ? null : '1650.00', tax: gap ? null : taxed ? '28.50' : '0.00' },
      { date: '2026-03-01', contributions: '2000.00', capital: '2000.00', value: '1850.00', gain: '-150.00', gain_percent: '-7.50', gross_value: '1850.00', tax: '0.00' },
    ]
    return route.fulfill({ json: { points, summary: points[2], capital_basis: 'contributions', has_contributions: true, accounts: [], contributions: [], observed_points: 3, history_requirements: 0 } })
  })
  await page.goto('/')
  const portfolio = page.getByRole('region', { name: 'Mój portfel', exact: true })
  await portfolio.getByRole('button', { name: /^Poka.*wykres$/ }).click()
  const chart = portfolio.getByRole('region', { name: 'Wykres portfela', exact: true })
  await expect(chart.locator('.history-axis-label')).toHaveText('Wartość (PLN)')
  return chart
}

test('both lines show PLN and hover displays exact date, profit or loss and percentage', async ({ page }) => {
  const chart = await openChart(page)
  await expect(chart.getByLabel('Widok wykresu', { exact: true })).toHaveCount(0)
  await expect(chart.locator('.history-y-tick').filter({ hasText: '%' })).toHaveCount(0)
  await expect(chart.locator('.history-deposits-path')).toHaveCount(1)
  await expect(chart.locator('.history-value-path')).toHaveCount(1)
  const tooltip = chart.getByRole('tooltip')
  await expect(tooltip).toHaveCount(0)
  await chart.locator('circle.history-value-dot').nth(2).hover()
  await expect(tooltip).toContainText('01.03.2026')
  await expect(tooltip).toContainText('Wpłaty: 2\u00a0000,00 PLN')
  await expect(tooltip).toContainText('Wpłaty + wynik: 1\u00a0850,00 PLN')
  await expect(tooltip).toContainText('Zysk / strata: -150,00 PLN')
  await expect(tooltip).toContainText('Stopa zwrotu: -7,50%')
  const depositedY = Number(await chart.locator('.history-deposits-dot').getAttribute('cy'))
  const valuedY = Number(await chart.locator('circle.history-value-dot').nth(2).getAttribute('cy'))
  expect(depositedY).toBeLessThan(valuedY)
  await chart.locator('circle.history-value-dot').nth(1).hover()
  await expect(tooltip).toContainText('01.02.2026')
  await expect(tooltip).toContainText('Zysk / strata: 150,00 PLN')
  await expect(tooltip).toContainText('Stopa zwrotu: 10,00%')
  await chart.getByRole('checkbox', { name: /podatek od zysku/ }).check()
  await expect(chart.getByRole('status', { name: 'Podatek na wykresie' })).toBeVisible()
  await chart.locator('circle.history-value-dot').nth(1).hover()
  await expect(tooltip).toContainText('Zysk / strata po podatku: 121,50 PLN')
  await expect(tooltip).toContainText('Stopa zwrotu: 8,10%')
  await page.mouse.move(0, 0)
  await expect(tooltip).toHaveCount(0)
})

test('keyboard and touch select dated points; missing results are not shown as zero', async ({ page }) => {
  const chart = await openChart(page, true)
  const svg = chart.getByRole('img', { name: 'Historia wpłat i wyniku portfela', exact: true })
  await svg.focus()
  await svg.press('Home')
  const tooltip = chart.getByRole('tooltip')
  await expect(tooltip).toContainText('01.01.2026')
  await svg.press('ArrowRight')
  await expect(tooltip).toContainText('01.02.2026')
  await expect(tooltip).toContainText('Stopa zwrotu: Brak danych')
  await expect(tooltip).toContainText('Zysk / strata: Brak danych')
  await svg.press('Escape')
  await expect(tooltip).toHaveCount(0)
  await page.setViewportSize({ width: 390, height: 844 })
  const box = await svg.boundingBox()
  expect(box).not.toBeNull()
  await svg.dispatchEvent('pointerdown', { pointerType: 'touch', clientX: box!.x + box!.width - 16, clientY: box!.y + 80 })
  await expect(tooltip).toContainText('01.03.2026')
  const bounds = await tooltip.boundingBox()
  expect(bounds!.x).toBeGreaterThanOrEqual(0)
  expect(bounds!.x + bounds!.width).toBeLessThanOrEqual(390)
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390)
})
