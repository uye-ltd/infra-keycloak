/* What the released realms do not have yet: one client per theme, open registration with the consent
   checkbox, and a Google button. Only for this throwaway stack. */
import { test } from '@playwright/test';
import { admin, SITE, THEMES } from './keycloak.ts';

test('prepare the realms', async () => {
  for (const realm of ['uye', 'uye-internal'])
    for (const theme of THEMES)
      await admin('POST', `${realm}/clients`, {
        clientId: `theme-${theme}`,
        name: { uye: 'UYE', lexikon: 'Lexikon', uyepress: 'uyepress' }[theme],
        publicClient: true,
        baseUrl: SITE,
        redirectUris: [SITE],
        attributes: { login_theme: theme, 'post.logout.redirect.uris': SITE },
      });
  await admin('PUT', 'uye', { registrationAllowed: true });
  await admin('POST', 'uye/identity-provider/instances', {
    alias: 'google',
    providerId: 'google',
    enabled: true,
    config: { clientId: 'test', clientSecret: 'test' },
  });
  const steps = await admin<{ id: string; providerId?: string }[]>(
    'GET',
    'uye/authentication/flows/registration/executions',
  );
  const password = steps.find((step) => step.providerId === 'registration-password-action');
  await admin('POST', `uye/authentication/executions/${password?.id ?? ''}/config`, {
    alias: 'password on the registration page',
    config: { always_set_password_on_register_form: 'true' },
  });
  const terms = steps.find((step) => step.providerId === 'registration-terms-and-conditions');
  await admin('PUT', 'uye/authentication/flows/registration/executions', {
    ...terms,
    requirement: 'REQUIRED',
  });
});
