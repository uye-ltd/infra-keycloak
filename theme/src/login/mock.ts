/* `pnpm dev`: pages without a Keycloak, for example
   http://localhost:5173/?theme=lexikon&page=login-otp.ftl&error=1 */
import { createGetKcContextMock } from 'keycloakify/login/KcContext';
import { kcEnvDefaults, themeNames } from '../kc.gen';
import type { KcContext, KcContextExtensionPerPage } from './KcContext';
import { RADIO_NAME } from './ui/forms';

const NAME = {
  name: RADIO_NAME,
  required: true,
  readOnly: false,
  validators: {},
  annotations: {},
  html5DataAnnotations: {},
};

export function pickMock(search: string): KcContext {
  const query = new URLSearchParams(search);
  const themeName = themeNames.find((name) => name === query.get('theme')) ?? 'uye';
  const { getKcContextMock } = createGetKcContextMock({
    kcContextExtension: { themeName, properties: { ...kcEnvDefaults } },
    kcContextExtensionPerPage: {
      'register.ftl': {},
      'login-reset-password.ftl': {},
      'login-update-password.ftl': { passwordPolicies: { length: 12 } },
    } satisfies KcContextExtensionPerPage,
    overrides: {
      realm: { registrationEmailAsUsername: true, internationalizationEnabled: false },
      client: { name: 'Lexikon' },
    },
    overridesPerPage: {
      'login.ftl': {
        enableWebAuthnConditionalUI: true,
        realm: { registrationAllowed: true },
        social: {
          displayInfo: true,
          providers: [
            { alias: 'google', providerId: 'google', displayName: 'Google', loginUrl: '/google' },
          ],
        },
      },
      'register.ftl': {
        passwordPolicies: { length: 12 },
        termsAcceptanceRequired: true,
        ...(themeName === 'uyeradio' && { profile: { attributesByName: { [RADIO_NAME]: NAME } } }),
      },
      'login-otp.ftl': {
        auth: {
          showUsername: true,
          attemptedUsername: 'name@example.com',
          showTryAnotherWayLink: true,
        },
      },
      'login-verify-email.ftl': { user: { email: 'name@example.com' } },
    },
  });
  document.body.className = themeName;
  const page = query.get('page') ?? 'login.ftl';
  const failed = query.has('error');
  const context = getKcContextMock({
    pageId: page as KcContext['pageId'],
    overrides: failed
      ? {
          messagesPerField: {
            existsError: () => true,
            get: () => 'Wrong email or password',
            getFirstError: () => 'Wrong email or password',
          },
        }
      : {},
  });
  if (themeName === 'uyeradio' && context.pageId === 'login-update-profile.ftl')
    context.profile.attributesByName = { [RADIO_NAME]: NAME };
  return context;
}
