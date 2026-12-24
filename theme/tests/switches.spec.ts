/* The settings of the realm uye that the owner can still choose; README, "Registration". They change
   the realm for everybody, so these tests run last, one after another. */
import { expect, test } from '@playwright/test';
import { address, admin, mail, PASSWORD, THEMES } from './keycloak.ts';
import { authorize, Visitor } from './visitor.ts';

test.describe.configure({ mode: 'serial' });

test('the password on the registration page', async ({ browser }) => {
  const steps = await admin<{ providerId: string; authenticationConfig?: string }[]>(
    'GET',
    'uye/authentication/flows/registration-turnstile/executions',
  );
  const step = steps.find(({ providerId }) => providerId === 'registration-password-action');
  const path = `uye/authentication/config/${step?.authenticationConfig ?? ''}`;
  const settings = await admin<{ config: Record<string, string> }>('GET', path);
  settings.config['always_set_password_on_register_form'] = 'true';
  await admin('PUT', path, settings);

  for (const theme of THEMES) {
    const context = await browser.newContext({ reducedMotion: 'reduce' });
    const visitor = await Visitor.arrive(context, theme);
    const { page } = visitor;
    const email = address('password-first');
    const [title, create] =
      theme === 'uyeradio' ? ['SIGN UP', 'Register'] : ['Sign up', 'Create account'];
    await page.goto(authorize('uye', `theme-${theme}`, {}, 'registrations'));
    await visitor.see(title, 'register-password');
    await expect(page.locator('form input:visible')).toHaveCount(3);
    await visitor.fill('Email', email);
    await visitor.fill('Password', email);
    await page.getByLabel('I agree to the privacy policy').check();
    await visitor.press(create);
    await expect(page.getByText('Your username or email cannot be the password')).toBeVisible();
    await visitor.see(title, 'register-password-refused');

    await visitor.fill('Password', PASSWORD);
    await page.getByLabel('I agree to the privacy policy').check();
    await visitor.press(create);
    await expect(page.getByText(email)).toBeVisible();
    await page.goto((await mail(email)).link);
    await visitor.signedIn();
    await context.close();
  }
});

test('registration is off: Google opens existing accounts only', async ({ browser }) => {
  await admin('PUT', 'uye', { registrationAllowed: false });
  for (const [theme, title, button] of [
    ['uye', 'Sign in', 'Sign in with Google'],
    ['lexikon', 'Log in', 'Continue with Google'],
    ['uyeradio', 'SIGN_IN', 'Sign in with Google'],
  ] as const) {
    const context = await browser.newContext({ reducedMotion: 'reduce' });
    const visitor = await Visitor.arrive(context, theme);
    visitor.google = address('stranger');
    await visitor.signIn('uye');
    await expect(visitor.page.getByText('No account yet?')).toHaveCount(0);
    await visitor.follow(button);
    await expect(
      visitor.page.getByText('There is no account for this Google address'),
    ).toBeVisible();
    await visitor.see(title, 'google-closed');
    await context.close();
  }
});
