/* Our themes in a real browser against the real Keycloak; ../tests/browser.sh starts both. */
import { defineConfig, devices } from '@playwright/test';
import { KEYCLOAK } from './tests/keycloak.ts';

export default defineConfig({
  testDir: './tests',
  fullyParallel: true,
  workers: 3,
  timeout: 180_000,
  expect: { timeout: 10_000 },
  forbidOnly: Boolean(process.env['CI']),
  reporter: 'list',
  use: {
    ...devices['Desktop Chrome'],
    baseURL: KEYCLOAK,
    actionTimeout: 10_000,
    navigationTimeout: 20_000,
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
    contextOptions: { reducedMotion: 'reduce' },
  },
  projects: [
    // The realms as they are released, before `prepare` opens the registration.
    { name: 'released', testMatch: 'released.spec.ts' },
    { name: 'prepare', testMatch: 'prepare.ts', dependencies: ['released'] },
    { name: 'themes', testMatch: 'themes.spec.ts', dependencies: ['prepare'] },
    // Changes the realm that the themes are tested in.
    { name: 'mail-first', testMatch: 'mail-first.spec.ts', dependencies: ['themes'] },
  ],
});
