/* What the released realms do not have: one client per theme. Only for this throwaway stack. */
import { test } from '@playwright/test';
import { admin, SITE, THEMES } from './keycloak.ts';

// Keycloak compares the scopes of the user profile with the name of the client too, so no `uyeradio` here.
const NAMES = { uye: 'UYE', lexikon: 'Lexikon', uyepress: 'uyepress', uyeradio: 'Radio' };

test('prepare the realms', async () => {
  for (const realm of ['uye', 'uye-internal'])
    for (const theme of THEMES)
      await admin('POST', `${realm}/clients`, {
        clientId: `theme-${theme}`,
        name: NAMES[theme],
        publicClient: true,
        baseUrl: SITE,
        redirectUris: [SITE],
        attributes: {
          login_theme: theme,
          'post.logout.redirect.uris': SITE,
          ...(theme === 'lexikon' && { email_theme: theme }),
        },
      });
  // The clients above have no scope of a site. This one asks for a name, as the client uyeradio does.
  await admin('POST', 'uye/clients', {
    clientId: 'named-uyeradio',
    name: 'Radio',
    publicClient: true,
    baseUrl: SITE,
    redirectUris: [SITE],
    attributes: { login_theme: 'uyeradio' },
    defaultClientScopes: ['basic', 'acr', 'email', 'uyeradio'],
  });
});
