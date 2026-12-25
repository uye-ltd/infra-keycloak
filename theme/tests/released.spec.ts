/* Which theme appears where, in the realms exactly as they are released. */
import { expect, test } from '@playwright/test';
import { address, App, createUser, INVITED, KEYCLOAK, mail, PASSWORD } from './keycloak.ts';
import { authorize, SIZES, Visitor } from './visitor.ts';

const LEXIKON = { redirect_uri: 'https://lexikon.uye.rocks/auth/callback' };
const UYEPRESS = { redirect_uri: 'https://press.uye.rocks/auth/callback', acr_values: '2' };
const UYERADIO = { redirect_uri: 'https://radio.uye.rocks/auth/callback' };
const GRAFANA = { redirect_uri: 'https://grafana.uye.rocks/login/generic_oauth' };
// The markup of the account pages is Keycloak's; only the colours are ours.
const COLOURS = ['color-contrast'];
const account = { redirect_uri: `${KEYCLOAK}/realms/uye/account/` };

test('Lexikon has its own page, without registration, Google and Turnstile', async ({
  context,
}) => {
  const visitor = await Visitor.arrive(context, 'lexikon');
  const { page } = visitor;
  await visitor.signIn('uye', 'lexikon', LEXIKON);
  await visitor.see('Log in', 'released-login');
  await expect(page.getByRole('button', { name: 'Log in with a passkey' })).toBeVisible();
  await expect(page.getByText('Sign up')).toHaveCount(0);
  await expect(page.getByText('Google')).toHaveCount(0);
  await visitor.follow('Forgot password?');
  await visitor.see('Reset password', 'released-reset');
  await expect(page.locator('.cf-turnstile')).toHaveCount(0);
  const source = await (await page.request.get(authorize('uye', 'lexikon', LEXIKON))).text();
  expect(source, 'nothing internal in the page source').not.toMatch(/uye-gate|"authSessionId"/);
});

test('uyepress asks for a second factor, also after a login to Lexikon', async ({ context }) => {
  const visitor = await Visitor.arrive(context, 'uyepress');
  const { page } = visitor;
  const app = new App('0123456789abcdef0123');
  const email = address('press');
  await createUser('uye', email, PASSWORD, '0123456789abcdef0123');
  /** Confirm the code and leave for the site, which this browser cannot reach. */
  const confirm = async ({ redirect_uri: site }: { redirect_uri: string }) => {
    const login = page.waitForRequest((request) => request.url().startsWith(`${site}?`));
    await visitor.press('Confirm');
    expect(new URL((await login).url()).searchParams.has('code')).toBe(true);
    await page.waitForURL(/^chrome-error:/);
  };

  await visitor.signIn('uye', 'lexikon', LEXIKON);
  await visitor.fill('Email', email);
  await visitor.fill('Password', PASSWORD);
  await visitor.press('Log in');
  await visitor.fill('Code from the app', await app.code());
  await confirm(LEXIKON);

  await visitor.signIn('uye', 'uyepress', UYEPRESS);
  await visitor.see('Second step', 'released-code');
  await expect(page.getByText(email)).toBeVisible();
  await expect(page.getByLabel('Password')).toHaveCount(0);
  await visitor.fill('Code from the app', await app.code());
  await confirm(UYEPRESS);
});

test('uyepress refuses an account without a second factor and says why', async ({ context }) => {
  const visitor = await Visitor.arrive(context, 'uyepress');
  const { page } = visitor;
  const email = address('press-password');
  await createUser('uye', email, PASSWORD);
  await visitor.signIn('uye', 'uyepress', UYEPRESS);
  await visitor.see('Admin sign-in', 'released-login');
  await visitor.fill('Email', email);
  await visitor.fill('Password', PASSWORD);
  await visitor.press('Sign in');
  await visitor.see('That did not work', 'released-no-factor');
  await expect(page.getByText('This site needs a passkey or an authenticator app.')).toBeVisible();
  await expect(page.getByRole('link', { name: 'Back to uyepress' })).toHaveAttribute(
    'href',
    'https://press.uye.rocks/',
  );
});

test('uyeradio asks an existing account for a name, and Lexikon does not', async ({ context }) => {
  const visitor = await Visitor.arrive(context, 'uyeradio');
  const { page } = visitor;
  const email = address('radio');
  await createUser('uye', email, PASSWORD);
  const leaves = (site: string) =>
    page.waitForRequest((request) => request.url().startsWith(`${site}?`));

  await visitor.signIn('uye', 'lexikon', LEXIKON);
  await visitor.fill('Email', email);
  await visitor.fill('Password', PASSWORD);
  const lexikon = leaves(LEXIKON.redirect_uri);
  await visitor.press('Log in');
  await lexikon;
  await page.waitForURL(/^chrome-error:/);

  await visitor.signIn('uye', 'uyeradio', UYERADIO);
  await visitor.see('Choose a username', 'released-name');
  await visitor.fill('Username', email.slice(0, 14));
  const radio = leaves(UYERADIO.redirect_uri);
  await visitor.press('Continue');
  expect(new URL((await radio).url()).searchParams.has('code')).toBe(true);
  await page.waitForURL(/^chrome-error:/);

  await context.clearCookies();
  await visitor.signIn('uye', 'uyeradio', UYERADIO);
  await visitor.see('SIGN_IN', 'released-login');
  await expect(page.getByText('No account yet?')).toHaveCount(0);
});

test('uye-internal uses the theme uye and asks for a username', async ({ context }) => {
  const visitor = await Visitor.arrive(context, 'uye');
  await visitor.signIn('uye-internal', 'grafana', GRAFANA);
  await visitor.see('Sign in', 'released-internal');
  await expect(visitor.page.getByLabel('Username or email', { exact: true })).toBeVisible();
});

test('master keeps the standard page, which works without JavaScript', async ({ browser }) => {
  const context = await browser.newContext({ javaScriptEnabled: false });
  const page = await context.newPage();
  const console = { redirect_uri: `${KEYCLOAK}/admin/master/console/` };
  await page.goto(authorize('master', 'security-admin-console', console));
  await expect(page.locator('form#kc-form-login #password')).toBeVisible();
  await expect(page.locator('body')).not.toHaveClass(/uye|lexikon/);
  await context.close();
});

test('an invitation asks for a password only and ends at Lexikon', async ({ context }) => {
  const visitor = await Visitor.arrive(context, 'lexikon');
  const message = await mail(INVITED);
  expect(message.Subject).toBe('Set up your account for Lexikon');
  await visitor.page.goto(message.link);
  await visitor.see('One more step', 'invitation');
  await visitor.follow('Continue');
  await visitor.see('New password', 'invitation-password');
  await visitor.fill('New password', PASSWORD);
  await visitor.press('Save password');
  await visitor.see('Done', 'invitation-done');
  await expect(visitor.page.getByRole('link', { name: 'Back to Lexikon' })).toHaveAttribute(
    'href',
    'https://lexikon.uye.rocks/',
  );
});

test('the account pages are in the style of UYE', async ({ context }) => {
  const visitor = await Visitor.arrive(context, 'uye');
  const { page } = visitor;
  const email = address('account');
  await createUser('uye', email, PASSWORD);
  await page.goto(account.redirect_uri);
  await visitor.see('Sign in', 'released-login');
  await page.setViewportSize(SIZES.phone); // or its menu stays open over the page
  await visitor.fill('Email', email);
  await visitor.fill('Password', PASSWORD);
  await visitor.press('Sign in');
  await expect(page.getByLabel(/Email/)).toHaveValue(email);
  await expect(page.getByLabel(/Email/)).not.toBeEditable();
  await expect(page.locator('body')).toHaveCSS('font-family', /IBM Plex Sans Latin/);
  await expect(page.getByLabel(/First|Last/)).toHaveCount(0);
  await visitor.look('account-profile', ['dark'], COLOURS);
  await page.setViewportSize(SIZES.phone);
  await page.goto(`${account.redirect_uri}account-security/signing-in`);
  await expect(page.getByRole('heading', { name: 'Signing in' })).toBeVisible();
  await visitor.look('account-signing-in', ['dark'], COLOURS);
});
