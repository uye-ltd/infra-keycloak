/* What the released realms do not have: one client per theme. Only for this throwaway stack. */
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
        attributes: {
          login_theme: theme,
          'post.logout.redirect.uris': SITE,
          ...(theme === 'lexikon' && { email_theme: theme }),
        },
      });
});
