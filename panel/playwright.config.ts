import { defineConfig, devices } from '@playwright/test'

// Usa la demo, levantada con "docker compose -f compose.demo.yaml up". Rompe y arregla el
// servicio de pagos, así que las pruebas van de una en una.
export default defineConfig({
  testDir: 'e2e',
  workers: 1,
  timeout: 60_000,
  reporter: process.env.CI ? 'github' : 'list',
  use: { baseURL: 'http://localhost:8090', locale: 'es-ES', trace: 'retain-on-failure' },
  projects: [
    { name: 'escritorio', use: { ...devices['Desktop Chrome'] } },
    { name: 'movil', use: { ...devices['Pixel 7'] } },
  ],
})
