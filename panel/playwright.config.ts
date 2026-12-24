import { defineConfig, devices } from '@playwright/test'

// Usa la aplicación levantada con "docker compose up". Rompe y arregla el servicio de
// pagos de prueba, así que las pruebas van de una en una.
export default defineConfig({
  testDir: 'e2e',
  workers: 1,
  timeout: 60_000,
  reporter: process.env.CI ? 'github' : 'list',
  use: { baseURL: 'http://localhost:8080', locale: 'es-ES', trace: 'retain-on-failure' },
  projects: [
    { name: 'escritorio', use: { ...devices['Desktop Chrome'] } },
    { name: 'movil', use: { ...devices['Pixel 7'] } },
  ],
})
