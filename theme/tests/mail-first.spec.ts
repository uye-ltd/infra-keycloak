/* The registration as Keycloak has it by default when addresses are verified: the mail comes first,
   the password after it. So nobody can register an address of somebody else with a known password. */
import { expect, test } from '@playwright/test';
import { address, admin, mail, PASSWORD } from './keycloak.ts';
import { Visitor } from './visitor.ts';

test('registration: the password comes after the mail', async ({ context }) => {
  const steps = await admin<{ authenticationConfig?: string }[]>(
    'GET',
    'uye/authentication/flows/registration/executions',
  );
  for (const { authenticationConfig: id } of steps)
    if (id) await admin('DELETE', `uye/authentication/config/${id}`);

  const visitor = await Visitor.arrive(context, 'lexikon');
  const { page } = visitor;
  const email = address('mail-first');
  await visitor.signIn('uye');
  await visitor.follow('Sign up');
  await expect(page.getByLabel('Password', { exact: true })).toHaveCount(0);
  await visitor.see('Sign up', 'register-mail-first');
  await visitor.fill('Email', email);
  await page.getByLabel('I agree to the privacy policy').check();
  await visitor.press('Create account');
  await expect(page.getByText(email)).toBeVisible();
  await page.goto((await mail(email)).link);
  await visitor.see('New password', 'new-account-password');
  await visitor.fill('New password', PASSWORD);
  await visitor.press('Save password');
  await visitor.signedIn();
});
