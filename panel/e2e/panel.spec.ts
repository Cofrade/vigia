import { expect, test } from '@playwright/test'

const DEMO = 'http://localhost:9000'

test.afterEach(({ request }) => request.post(`${DEMO}/arreglar`))

test('una caída aparece, avisa y se recupera', async ({ page, request }) => {
  await page.goto('/')
  await expect(page.getByRole('heading', { name: 'Todo funciona' })).toBeVisible({ timeout: 20_000 })
  const antes = (await (await request.get(`${DEMO}/avisos`)).json()).length

  await request.post(`${DEMO}/romper`)
  await expect(page.getByRole('heading', { name: 'Pagos está caído' })).toBeVisible({ timeout: 25_000 })
  await expect(page.getByText('sigue caído')).toBeVisible()
  await expect(page.getByRole('row').nth(1)).toContainText('Entregado', { timeout: 10_000 })

  await request.post(`${DEMO}/arreglar`)
  await expect(page.getByRole('heading', { name: 'Todo funciona' })).toBeVisible({ timeout: 20_000 })
  await expect(page.getByRole('row').nth(1)).toContainText('Entregados', { timeout: 10_000 })

  const avisos = (await (await request.get(`${DEMO}/avisos`)).json()).slice(antes)
  expect(avisos.map((a: { tipo: string }) => a.tipo)).toEqual(['caida', 'recuperacion'])
})

test('no se desborda a lo ancho y la gráfica responde al puntero', async ({ page }) => {
  await page.goto('/')
  const grafica = page.getByRole('img', { name: /Latencia P95 de Tienda/ })
  await grafica.hover()
  await expect(page.locator('.globo')).toContainText(/ms|Sin respuestas/)
  expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(0)
})

test('si Vigía deja de responder, lo dice y conserva los datos', async ({ page }) => {
  await page.goto('/')
  await expect(page.getByRole('heading', { name: 'Tienda' })).toBeVisible()
  await page.route('**/api/panel', (ruta) => ruta.abort())
  await expect(page.getByRole('status')).toContainText('Se ha perdido la conexión', { timeout: 10_000 })
  await expect(page.getByRole('heading', { name: 'Tienda' })).toBeVisible()
})
