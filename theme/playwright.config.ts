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
    // Nothing leaves this machine, not even a redirect, which the tests cannot see.
    launchOptions: { args: ['--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE localhost'] },
  },
  projects: [
    // The realms as they are released, without the keys of Cloudflare and Google.
    { name: 'released', testMatch: 'released.spec.ts' },
    // browser.sh runs the others after it has switched everything on.
    { name: 'prepare', testMatch: 'prepare.ts' },
    { name: 'themes', testMatch: 'themes.spec.ts', dependencies: ['prepare'] },
    { name: 'switches', testMatch: 'switches.spec.ts', dependencies: ['themes'] },
  ],
});
