/* Every login flow in every theme. uye has registration, mails, Google and a password; uye-internal
   adds the second factor. Both get one client per theme (prepare.ts), so the themes can run side by side. */
import { type BrowserContext, type CDPSession, expect, type Page, test } from '@playwright/test';
import {
  address,
  admin,
  App,
  createUser,
  KEYCLOAK,
  mail,
  PASSWORD,
  SITE_KEY,
  type Theme,
  THEMES,
} from './keycloak.ts';
import { authorize, Visitor } from './visitor.ts';

const NEW_PASSWORD = 'another-horse-battery';
const ROBOT = 'The check for robots did not succeed. Please try again.';
const WORDS = {
  uye: {
    title: 'Sign in',
    button: 'Sign in',
    passkey: 'Sign in with a passkey',
    google: 'Sign in with Google',
    back: 'Back to sign-in',
    signUp: 'Sign up',
    create: 'Create account',
  },
  lexikon: {
    title: 'Log in',
    button: 'Log in',
    passkey: 'Log in with a passkey',
    google: 'Continue with Google',
    back: 'Back to log-in',
    signUp: 'Sign up',
    create: 'Create account',
  },
  uyepress: {
    title: 'Admin sign-in',
    button: 'Sign in',
    passkey: 'Sign in with a passkey',
    google: '',
    back: 'Back to sign-in',
    signUp: 'Sign up',
    create: 'Create account',
  },
  uyeradio: {
    title: 'SIGN_IN',
    button: 'sign_in',
    passkey: 'Sign in with a passkey',
    google: 'Sign in with Google',
    back: 'Back to sign-in',
    signUp: 'SIGN UP',
    create: 'Register',
  },
} satisfies Record<Theme, Record<string, string>>;

const UYE_MAILS = {
  confirm: ['Confirm the address of your UYE account', 'confirm_address'],
  reset: ['Set a new password for UYE', 'new_password'],
  google: ['Connect Google to your UYE account', 'connect'],
} as const;

/** Subject and button of each mail. Only Lexikon has mails of its own. */
const MAILS = {
  uye: UYE_MAILS,
  lexikon: {
    confirm: ['Confirm your address for Lexikon', 'Confirm address'],
    reset: ['Set a new password for Lexikon', 'Set new password'],
    google: ['Connect Google to Lexikon', 'Connect'],
  },
  uyepress: UYE_MAILS,
  uyeradio: UYE_MAILS,
} as const;

/** A device with a passkey: always present, always verifies its user. */
async function device(context: BrowserContext, page: Page): Promise<[CDPSession, string]> {
  const session = await context.newCDPSession(page);
  await session.send('WebAuthn.enable');
  const { authenticatorId } = await session.send('WebAuthn.addVirtualAuthenticator', {
    options: {
      protocol: 'ctap2',
      transport: 'internal',
      hasResidentKey: true,
      hasUserVerification: true,
      isUserVerified: true,
      automaticPresenceSimulation: true,
    },
  });
  return [session, authenticatorId];
}

for (const theme of THEMES) {
  const words = WORDS[theme];
  const mails = MAILS[theme];

  test.describe(theme, () => {
    test('password and wrong password', async ({ context }) => {
      const visitor = await Visitor.arrive(context, theme);
      const { page } = visitor;
      const email = address('password');
      await createUser('uye', email, PASSWORD);
      await visitor.signIn('uye');
      await visitor.see(words.title, 'login');
      const google = page.getByRole('link', { name: /Google$/ });
      await expect(google).toHaveCount(theme === 'uyepress' ? 0 : 1);
      await expect(page.getByRole('link', { name: 'Sign up' })).toHaveCount(
        theme === 'uyepress' ? 0 : 1,
      );

      await visitor.fill('Email', email);
      await visitor.fill('Password', 'wrong-horse-battery');
      await visitor.press('Show password');
      await expect(page.getByLabel('Password', { exact: true })).toHaveAttribute('type', 'text');
      await visitor.press(words.button);
      await expect(page.getByText('Wrong email or password')).toBeVisible();
      await expect(page.getByLabel('Email', { exact: true })).toHaveValue(email);
      await visitor.see(words.title, 'login-wrong');

      await visitor.fill('Password', PASSWORD);
      await page.getByLabel('Remember me').check();
      await visitor.press(words.button);
      await visitor.signedIn();
      const cookies = await context.cookies(`${KEYCLOAK}/realms/uye/`);
      expect(cookies.map(({ name }) => name)).toContain('KEYCLOAK_REMEMBER_ME');

      await test.step('sign in again: the user is known', async () => {
        await visitor.signIn('uye', undefined, { prompt: 'login' });
        await visitor.see(words.title, 'login-again');
        await expect(page.getByText(email)).toBeVisible();
        await visitor.fill('Password', PASSWORD);
        await visitor.press(words.button);
        await visitor.signedIn();
      });

      await test.step('sign out', async () => {
        await page.goto(
          `${KEYCLOAK}/realms/uye/protocol/openid-connect/logout?client_id=theme-${theme}`,
        );
        await visitor.see('Sign out', 'sign-out');
        await visitor.press('Sign out');
        await expect(page.getByText('You are signed out.')).toBeVisible();
        await visitor.see('Done', 'signed-out');
      });
    });

    test('registration: an email, consent and Turnstile, then a mail and a password', async ({
      context,
    }) => {
      const visitor = await Visitor.arrive(context, theme);
      const { page } = visitor;
      const email = address('register');
      if (theme === 'uyepress') {
        // This theme offers no registration, but the page has to work if a client leads there.
        await page.goto(authorize('uye', 'theme-uyepress', {}, 'registrations'));
      } else {
        await visitor.signIn('uye');
        await visitor.follow('Sign up');
      }
      await visitor.see(words.signUp, 'register');
      await expect(page.locator('form input:visible')).toHaveCount(2);
      await turnstile(page, 'register');
      visitor.human = false;
      await page.reload();
      await visitor.fill('Email', email);
      await page.getByLabel('I agree to the privacy policy').check();
      visitor.human = true;
      await visitor.press(words.create);
      await expect(page.getByText(ROBOT)).toBeVisible();
      await visitor.see(words.signUp, 'register-robot');
      await turnstile(page, 'register');

      await visitor.fill('Email', email);
      await page.getByLabel('I agree to the privacy policy').check();
      await visitor.press(words.create);
      await visitor.see('Check your mail', 'mail-sent');
      await expect(page.getByText(email)).toBeVisible();

      const message = await mail(email);
      expect(message.Subject).toBe(mails.confirm[0]);
      expect(message.HTML).toContain('30 minutes');
      if (theme !== 'uyepress') await readMail(context, theme, message.HTML, mails.confirm[1]);
      await page.goto(message.link);
      await visitor.see('New password', 'new-account-password');
      await visitor.fill('New password', PASSWORD);
      await visitor.press('Save password');
      await visitor.signedIn();
    });

    test('reset: the login says that a mail is coming, the link sets a password', async ({
      context,
      browser,
    }) => {
      const visitor = await Visitor.arrive(context, theme);
      const { page } = visitor;
      const email = address('reset');
      await createUser('uye', email, PASSWORD);
      await visitor.signIn('uye');
      await visitor.follow('Forgot password?');
      await visitor.see('Reset password', 'reset');
      await turnstile(page, 'reset');
      visitor.human = false;
      await page.reload();
      await visitor.fill('Email', email);
      visitor.human = true;
      await visitor.press('Send link');
      await expect(page.getByText(ROBOT)).toBeVisible();
      await visitor.see('Reset password', 'reset-robot');
      await turnstile(page, 'reset');
      await visitor.follow(words.back);
      await visitor.follow('Forgot password?');
      await visitor.fill('Email', email);
      await visitor.press('Send link');
      await expect(page.getByText('If this address has an account')).toBeVisible();
      await visitor.see(words.title, 'reset-sent');

      // A mail is often opened on another device.
      const message = await mail(email);
      expect(message.Subject).toBe(mails.reset[0]);
      expect(message.HTML).toContain(mails.reset[1]);
      const phone = await browser.newContext({ reducedMotion: 'reduce' });
      const other = await Visitor.arrive(phone, theme);
      await other.page.goto(message.link);
      await other.see('New password', 'new-password');
      await other.fill('New password', email);
      await other.press('Save password');
      await expect(
        other.page.getByText('Your username or email cannot be the password'),
      ).toBeVisible();
      await other.fill('New password', NEW_PASSWORD);
      await other.press('Save password');
      await other.see('Done', 'new-password-done');
      await other.page.goto(message.link);
      await other.see('That did not work', 'link-used');
      await phone.close();

      await visitor.fill('Email', email);
      await visitor.fill('Password', NEW_PASSWORD);
      await visitor.press(words.button);
      await visitor.signedIn();
    });

    test('invitation: the mail leads to a password', async ({ context }) => {
      const visitor = await Visitor.arrive(context, theme);
      const email = address('invited');
      const user = await createUser('uye', email);
      await admin('PUT', `uye/users/${user}/execute-actions-email?client_id=theme-${theme}`, [
        'VERIFY_EMAIL',
        'UPDATE_PASSWORD',
      ]);
      await visitor.page.goto((await mail(email)).link);
      await visitor.see('One more step', 'invitation');
      await visitor.follow('Continue');
      await visitor.see('New password', 'invitation-password');
      await visitor.fill('New password', PASSWORD);
      await visitor.press('Save password');
      await visitor.see('Done', 'invitation-done');
      await visitor.signIn('uye');
      await visitor.fill('Email', email);
      await visitor.fill('Password', PASSWORD);
      await visitor.press(words.button);
      await visitor.signedIn();
    });

    test('second step: an app, recovery codes, a passkey', async ({ context }) => {
      const visitor = await Visitor.arrive(context, theme);
      const { page } = visitor;
      const email = address('internal');
      await createUser('uye-internal', email, PASSWORD);
      const password = async (extra?: Record<string, string>) => {
        await visitor.signIn('uye-internal', undefined, extra);
        await visitor.fill('Username or email', email);
        await visitor.fill('Password', PASSWORD);
        await visitor.press(words.button);
      };
      const again = async () => {
        // Forget the session, not the device.
        await context.clearCookies();
      };

      await password();
      await visitor.see('Connect an app', 'app');
      await visitor.follow('Cannot scan it?');
      await visitor.see('Connect an app', 'app-key');
      const app = new App(await page.locator('#totpSecret').inputValue());
      await visitor.fill('Six digits', '000000');
      await visitor.press('Connect');
      await expect(page.getByText('Wrong code')).toBeVisible();
      await visitor.fill('Six digits', await app.code());
      await visitor.fill('Device name', 'Phone');
      await visitor.press('Connect');

      await visitor.see('Recovery codes', 'codes');
      const codes = await page.locator('#kc-recovery-codes-list li').allInnerTexts();
      expect(codes.length).toBeGreaterThanOrEqual(10);
      const download = page.waitForEvent('download');
      await visitor.follow('Download');
      expect((await download).suggestedFilename()).toBe('recovery-codes.txt');
      await context.grantPermissions(['clipboard-read', 'clipboard-write']);
      await visitor.press('Copy');
      await expect(page.getByRole('button', { name: 'Copied' })).toBeVisible();
      expect(await page.evaluate(() => navigator.clipboard.readText())).toContain('10: ');
      await page.getByLabel('I saved the codes').check();
      await visitor.press('Finish');
      await visitor.signedIn();

      await test.step('the code from the app', async () => {
        await again();
        await password();
        await visitor.see('Second step', 'code');
        await expect(page.getByText(email)).toBeVisible();
        await visitor.fill('Code from the app', '000000');
        await visitor.press('Confirm');
        await expect(page.getByText('Wrong code')).toBeVisible();
        await visitor.see('Second step', 'code-wrong');
        await visitor.fill('Code from the app', await app.code());
        await visitor.press('Confirm');
        await visitor.signedIn();
      });

      await test.step('a recovery code', async () => {
        await again();
        await password();
        await visitor.press('Another method');
        await visitor.see('Choose a method', 'methods');
        await visitor.press('Recovery code Enter one of the codes you saved.');
        await visitor.see('Second step', 'recovery');
        const [, first = ''] = (codes[0] ?? '').split(' ');
        await visitor.fill('Recovery code 1', first.replaceAll('-', ''));
        await visitor.press('Confirm');
        await visitor.signedIn();
      });

      const [session, authenticatorId] = await device(context, page);
      const verified = (isUserVerified: boolean) =>
        session.send('WebAuthn.setUserVerified', { authenticatorId, isUserVerified });
      /** Whether the device answers. When it does, the autofill of the login page signs in at once. */
      const present = (enabled: boolean) =>
        session.send('WebAuthn.setAutomaticPresenceSimulation', { authenticatorId, enabled });

      await test.step('add a passkey, and change the mind once', async () => {
        await again();
        page.on('dialog', (dialog) => void dialog.accept('Laptop'));
        await password({ kc_action: 'webauthn-register-passwordless' });
        await visitor.fill('Code from the app', await app.code());
        await visitor.press('Confirm');
        await visitor.see('Add a passkey', 'add-passkey');
        await visitor.press('Cancel');
        await visitor.page.waitForURL(/kc_action_status=cancelled/);
        await visitor.signIn('uye-internal', undefined, {
          kc_action: 'webauthn-register-passwordless',
        });
        await verified(false);
        await visitor.press('Add a passkey');
        await visitor.see('Passkey failed', 'passkey-failed');
        await verified(true);
        await visitor.press('Try again');
        await visitor.press('Add a passkey');
        await visitor.signedIn();
      });

      await test.step('the passkey as the second step', async () => {
        await again();
        await present(false);
        await password();
        await visitor.press('Another method');
        await visitor.press('Passkey Use your fingerprint, face or PIN.');
        await visitor.see('Use a passkey', 'passkey');
        await present(true);
        await visitor.press('Use the passkey');
        await visitor.signedIn();
      });

      await test.step('the passkey alone', async () => {
        await again();
        await present(false);
        await visitor.signIn('uye-internal');
        // Until the autofill waits for the device, which then answers the next question only.
        await page.waitForLoadState('networkidle');
        await present(true);
        await visitor.press(words.passkey);
        await visitor.signedIn();
        await again();
        await visitor.signIn('uye-internal');
        await visitor.signedIn();
      });

      await test.step('change the password and remove the app, as the account pages do', async () => {
        await visitor.signIn('uye-internal', undefined, { kc_action: 'UPDATE_PASSWORD' });
        await visitor.see('New password', 'change-password');
        await visitor.press('Cancel');
        await visitor.page.waitForURL(/kc_action_status=cancelled/);
        const [user] = await admin<{ id: string }[]>(
          'GET',
          `uye-internal/users?exact=true&username=${encodeURIComponent(email)}`,
        );
        const credentials = await admin<{ id: string; type: string }[]>(
          'GET',
          `uye-internal/users/${user?.id ?? ''}/credentials`,
        );
        const otp = credentials.find(({ type }) => type === 'otp')?.id ?? '';
        await visitor.signIn('uye-internal', undefined, { kc_action: `delete_credential:${otp}` });
        await visitor.see('Remove Phone?', 'remove');
        await visitor.press('Remove');
        await visitor.signedIn();
      });

      await test.step('a page that Keycloakify provides, in our shell', async () => {
        await visitor.signIn('uye-internal', undefined, { kc_action: 'UPDATE_PROFILE' });
        await visitor.see('One more step', 'standard-page');
        await visitor.fill('Last name', 'Example');
        await visitor.press('Submit');
        await visitor.signedIn();
      });
    });

    test('errors and an old page', async ({ context }) => {
      const visitor = await Visitor.arrive(context, theme);
      const { page } = visitor;
      const email = address('expired');
      await createUser('uye-internal', email, PASSWORD);
      await visitor.signIn('uye-internal');
      const old = page.url();
      await visitor.fill('Username or email', email);
      await visitor.fill('Password', PASSWORD);
      const action = await page.locator('#kc-form-login').getAttribute('action');
      await visitor.press(words.button);
      await visitor.see('Connect an app', 'app');
      await page.goto(action ?? old);
      await visitor.see('Page expired', 'expired');
      await visitor.follow('Start again');
      await visitor.see(words.title, 'restarted');

      await visitor.signIn('uye', undefined, { redirect_uri: 'https://other.example/' });
      await visitor.see('That did not work', 'error');
    });

    test('an account without a name is not asked for one', async ({ context }) => {
      const visitor = await Visitor.arrive(context, theme);
      const { page } = visitor;
      const email = address('profile');
      await createUser('uye', email, PASSWORD);
      await visitor.signIn('uye', undefined, { kc_action: 'UPDATE_PROFILE' });
      await visitor.fill('Email', email);
      await visitor.fill('Password', PASSWORD);
      await visitor.press(words.button);
      await visitor.see('Your account', 'profile');
      await expect(page.locator('input:visible')).toHaveCount(0);
      await visitor.press('Continue');
      await visitor.signedIn();
    });

    if (theme === 'uyepress') return; // no Google button there

    test('Google: a new account, with consent and a mail', async ({ context }) => {
      const visitor = await Visitor.arrive(context, theme);
      const { page } = visitor;
      const email = (visitor.google = address('google-new'));
      await visitor.signIn('uye');
      await visitor.follow(words.google);
      await visitor.see('One more step', 'google-consent');
      await expect(page.getByText('I agree to the privacy policy')).toBeVisible();
      await expect(page.getByRole('link', { name: 'privacy policy' })).toHaveAttribute(
        'href',
        'https://lexikon.uye.rocks/privacy',
      );
      await visitor.press('Cancel');
      await visitor.page.waitForURL(/error=access_denied/);
      await visitor.signIn('uye');
      await visitor.follow(words.google);
      await visitor.press(words.create);
      await visitor.see('Check your mail', 'google-mail');
      await page.goto((await mail(email)).link);
      await visitor.signedIn();
    });

    test('Google: an account with the same address is connected after a proof', async ({
      context,
      browser,
    }) => {
      const visitor = await Visitor.arrive(context, theme);
      const { page } = visitor;
      const email = (visitor.google = address('google-link'));
      await createUser('uye', email, PASSWORD);
      await visitor.signIn('uye');
      await visitor.follow(words.google);
      await visitor.see('Check your mail', 'google-link');
      await expect(page.getByText(email)).toBeVisible();

      const message = await mail(email);
      expect(message.Subject).toBe(mails.google[0]);
      expect(message.HTML).toContain('30 minutes');
      await readMail(context, theme, message.HTML, mails.google[1]);
      const phone = await browser.newContext({ reducedMotion: 'reduce' });
      const other = await Visitor.arrive(phone, theme);
      await other.page.goto(message.link);
      await other.see('Connect Google', 'google-link-confirm');
      await other.follow('Continue');
      await other.see('Done', 'google-link-done');
      await phone.close();
      await visitor.follow('Continue');
      await visitor.signedIn();
    });

    test('Google: the password is a proof too', async ({ context }) => {
      const visitor = await Visitor.arrive(context, theme);
      const { page } = visitor;
      const email = (visitor.google = address('google-password'));
      await createUser('uye', email, PASSWORD);
      await visitor.signIn('uye');
      await visitor.follow(words.google);
      await visitor.press('Another method');
      await visitor.see('Choose a method', 'google-methods');
      await visitor.press('Password Enter the password of your account.');
      await expect(page.getByText('to connect Google')).toBeVisible();
      await visitor.see(words.title, 'google-password');
      await visitor.fill('Password', PASSWORD);
      await visitor.press(words.button);
      await visitor.signedIn();
    });
  });
}

test('uyeradio asks for a name, on its registration page and at the first login', async ({
  context,
  browser,
}) => {
  const visitor = await Visitor.arrive(context, 'uyeradio');
  const { page } = visitor;
  const [name, email] = [address('radio').slice(0, 14), address('radio')];
  await page.goto(authorize('uye', 'named-uyeradio', { prompt: 'create' }));
  await visitor.see('SIGN UP', 'register-name');
  await expect(page.locator('form input:visible')).toHaveCount(3);
  await turnstile(page, 'register');
  await visitor.fill('Username', '-name');
  await visitor.fill('Email', email);
  await page.getByLabel('I agree to the privacy policy').check();
  await visitor.press('Register');
  await expect(page.getByText('Use 2 to 32 letters, digits, _ or -')).toBeVisible();
  await visitor.see('SIGN UP', 'register-name-wrong');
  await visitor.fill('Username', name);
  await page.getByLabel('I agree to the privacy policy').check();
  await visitor.press('Register');
  await visitor.see('Check your mail', 'register-name-mail');
  await page.goto((await mail(email)).link);
  await visitor.fill('New password', PASSWORD);
  await visitor.press('Save password');
  await visitor.signedIn();

  const guest = await browser.newContext({ reducedMotion: 'reduce' });
  const other = await Visitor.arrive(guest, 'uyeradio');
  const second = address('radio-guest');
  await createUser('uye', second, PASSWORD);
  await other.signIn('uye', 'named-uyeradio');
  await other.fill('Email', second);
  await other.fill('Password', PASSWORD);
  await other.press('sign_in');
  await other.see('Choose a username', 'name');
  await expect(other.page.locator('input:visible')).toHaveCount(1);
  await expect(other.page.getByRole('alert')).toHaveCount(0);
  await other.fill('Username', name.toUpperCase());
  await other.press('Continue');
  await expect(other.page.getByText('This name is taken.')).toBeVisible();
  await other.see('Choose a username', 'name-taken');
  await other.fill('Username', `${name}-2`);
  await other.press('Continue');
  await other.signedIn();
  await guest.close();
});

/** Turnstile is on the page, with our key and the name that Keycloak expects, and it was drawn. */
async function turnstile(page: Page, action: string) {
  const box = page.locator(`form .cf-turnstile[data-sitekey="${SITE_KEY}"]`);
  await expect(box).toHaveAttribute('data-action', action);
  await expect(box.locator('iframe').contentFrame().getByText('box')).toBeVisible();
}

/** The mail has to look right and be readable without the styles of a page around it. */
async function readMail(context: BrowserContext, theme: Theme, html: string, button: string) {
  const visitor = await Visitor.arrive(context, 'uye');
  await visitor.page.setContent(html);
  await expect(visitor.page.getByRole('link', { name: button })).toBeVisible();
  await visitor.look(
    `${theme}-mail-${button}`,
    ['light'],
    ['color-contrast', 'image-alt', 'link-name'],
  );
  await visitor.page.close();
}
