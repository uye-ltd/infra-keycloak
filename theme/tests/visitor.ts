/* A browser tab that checks every page it is told to look at. */
import { createHash, randomBytes } from 'node:crypto';
import { mkdirSync } from 'node:fs';
import { AxeBuilder } from '@axe-core/playwright';
import { type BrowserContext, expect, type Page } from '@playwright/test';
import { KEYCLOAK, type Realm, SECRETS, SITE, type Theme } from './keycloak.ts';
import { CLOUDFLARE, cloudflare, google } from './outside.ts';

export const SIZES = { phone: { width: 390, height: 844 }, desktop: { width: 1280, height: 800 } };
const SCHEMES: Record<Theme, ('light' | 'dark')[]> = {
  uye: ['dark'],
  lexikon: ['light', 'dark'],
  uyepress: ['light', 'dark'],
  uyeradio: ['dark'],
};
/** Set to keep a picture of every page that was looked at. */
const SHOTS = process.env['TEST_SHOTS'];
if (SHOTS) mkdirSync(SHOTS, { recursive: true });

export class Visitor {
  /** Requests to other hosts, errors in the console, errors in scripts. */
  readonly problems: string[] = [];
  /** What Turnstile thinks of this visitor. */
  human = true;
  /** The account that the visitor picks at Google. */
  google?: string;

  private constructor(
    readonly page: Page,
    readonly theme: Theme,
  ) {}

  static async arrive(context: BrowserContext, theme: Theme): Promise<Visitor> {
    const page = await context.newPage();
    const visitor = new Visitor(page, theme);
    await context.route(
      (url) => url.origin !== KEYCLOAK,
      async (route) => {
        const { origin } = new URL(route.request().url());
        const asked = /\/(registrations?|reset-credentials)\b|[?&]prompt=create\b/.test(page.url());
        if (origin === CLOUDFLARE && asked) return cloudflare(route, visitor.human);
        visitor.problems.push(`request to ${route.request().url()}`);
        await route.abort();
      },
    );
    await context.route(/\/broker\/google\/login/, (route) =>
      visitor.google ? google(route, visitor.google) : route.abort(),
    );
    page.on('console', (message) => {
      if (!['error', 'warning'].includes(message.type())) return;
      const text = message.text();
      // The browser itself reports the status of an error page.
      if (text.startsWith('Failed to load resource') && page.url() === message.location().url)
        return;
      // keycloak-js on the standard account pages checks the session in an iframe.
      if (text.startsWith('An iframe which has both allow-scripts')) return;
      visitor.problems.push(`console: ${text}`);
    });
    page.on('pageerror', (error) => visitor.problems.push(`script: ${error.message}`));
    return visitor;
  }

  /** Go to the login of a client, as an application would send the user there. */
  async signIn(realm: Realm, client = `theme-${this.theme}`, extra: Record<string, string> = {}) {
    await this.page.goto(authorize(realm, client, extra));
  }

  /** The page with this title must be up; look at it at both widths and in every colour scheme. */
  async see(title: string, name: string) {
    const { page, theme } = this;
    await expect(page.getByRole('heading', { level: 1, name: title, exact: true })).toBeVisible();
    await expect(page.locator('body')).toHaveClass(theme);
    await this.look(`${theme}-${name}`, SCHEMES[theme]);
  }

  /** `rules`: only these rules of axe. */
  async look(name: string, schemes: ('light' | 'dark')[], rules?: string[]) {
    const { page } = this;
    const source = await page.content();
    expect(source, `${name}: English only`).not.toMatch(/[\u0400-\u04FF]/);
    for (const secret of SECRETS) expect(source, `${name}: no secret`).not.toContain(secret);
    await page.evaluate(() => document.fonts.ready);
    for (const colorScheme of schemes) {
      await page.emulateMedia({ colorScheme });
      for (const [size, viewport] of Object.entries(SIZES)) {
        await page.setViewportSize(viewport);
        const wide = await page.evaluate(
          () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
        );
        expect(wide, `${name}: no sideways scrolling, ${size}`).toBeLessThanOrEqual(0);
        const axe = new AxeBuilder({ page });
        if (rules) axe.withRules(rules);
        const { violations } = await axe.analyze();
        const found = violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.html).join(' ')}`);
        expect(found, `${name}: axe, ${colorScheme} ${size}`).toEqual([]);
        if (SHOTS)
          await page.screenshot({
            path: `${SHOTS}/${name}-${colorScheme}-${size}.png`,
            fullPage: true,
          });
      }
    }
    expect(this.problems, name).toEqual([]);
  }

  /** Back at the site with a login. */
  async signedIn() {
    await this.page.waitForURL(/\/realms\/uye\?.*\bcode=/);
    expect(this.problems).toEqual([]);
  }

  async press(name: string) {
    // The scripts for passkeys come after the button.
    await this.page.waitForLoadState('networkidle');
    await this.page.getByRole('button', { name, exact: true }).click();
  }

  async follow(name: string) {
    await this.page.getByRole('link', { name, exact: true }).click();
  }

  async fill(label: string, value: string) {
    await this.page.getByLabel(label, { exact: true }).fill(value);
  }
}

export function authorize(
  realm: string,
  client: string,
  extra: Record<string, string> = {},
  endpoint = 'auth',
): string {
  const verifier = randomBytes(32).toString('base64url');
  const query = new URLSearchParams({
    client_id: client,
    redirect_uri: SITE,
    response_type: 'code',
    scope: 'openid',
    state: 's',
    code_challenge_method: 'S256',
    code_challenge: createHash('sha256').update(verifier).digest('base64url'),
    ...extra,
  });
  return `${KEYCLOAK}/realms/${realm}/protocol/openid-connect/${endpoint}?${query.toString()}`;
}
