import { useScript } from 'keycloakify/login/pages/Login.useScript';
import type { PageContext } from '../KcContext';
import { usePage } from '../page';
import { Screen } from '../Screen';
import { Button, ButtonLink, Check, Field, Html, Link } from '../ui/controls';
import { PasskeyForms, UserField } from '../ui/forms';
import { GoogleIcon, KeyIcon } from '../ui/icons';

const PASSKEY_BUTTON = 'authenticateWebAuthnButton';

export default function Login({ kcContext }: { kcContext: PageContext<'login.ftl'> }) {
  const { i18n, t, theme } = usePage();
  const { auth, login, messagesPerField, realm, registrationDisabled, social, url } = kcContext;
  useScript({ webAuthnButtonId: PASSKEY_BUTTON, kcContext, i18n });

  let error = messagesPerField.getFirstError('username', 'password');
  if (error === t('invalidUserMessage') && !realm.registrationEmailAsUsername)
    error = t('wrongUsername');

  const providers = theme === 'uyepress' ? [] : (social?.providers ?? []);
  const others = [
    kcContext.enableWebAuthnConditionalUI && (
      <div key="passkey">
        <PasskeyForms authenticators={kcContext.authenticators} />
        <Button kind="s" type="button" id={PASSKEY_BUTTON} icon={<KeyIcon />}>
          {t('withPasskey')}
        </Button>
      </div>
    ),
    ...providers.map((provider) =>
      provider.providerId === 'google' ? (
        <ButtonLink
          key={provider.alias}
          id={`social-${provider.alias}`}
          className="g"
          href={provider.loginUrl}
          icon={<GoogleIcon sepia={theme === 'uye' || theme === 'uyeradio'} />}
        >
          {t('withGoogle')}
        </ButtonLink>
      ) : (
        <ButtonLink key={provider.alias} id={`social-${provider.alias}`} href={provider.loginUrl}>
          <Html html={t('withProvider', provider.displayName)} />
        </ButtonLink>
      ),
    ),
  ].filter(Boolean);

  return (
    <Screen
      view={{
        kind: 'login',
        title: t('signInTitle'),
        lead: t('signInLead'),
        tab: t('withPassword'),
        messages: error ? 'none' : 'all',
        form: {
          id: 'kc-form-login',
          action: url.loginAction,
          fields: (
            <>
              {!kcContext.usernameHidden && (
                <UserField
                  value={login.username}
                  invalid={Boolean(error)}
                  passkey={kcContext.enableWebAuthnConditionalUI}
                />
              )}
              <Field
                id="password"
                label={t('password')}
                type="password"
                autoComplete="current-password"
                error={error || undefined}
                autoFocus={Boolean(kcContext.usernameHidden ?? login.username)}
                required
              />
              <input type="hidden" name="credentialId" value={auth.selectedCredential} />
            </>
          ),
          option: realm.rememberMe && !kcContext.usernameHidden && (
            <Check
              id="rememberMe"
              name="rememberMe"
              defaultChecked={Boolean(login.rememberMe)}
              label={t('rememberMe')}
            />
          ),
          link: realm.resetPasswordAllowed && (
            <Link href={url.loginResetCredentialsUrl}>{t('forgotPassword')}</Link>
          ),
          submit: t('signIn'),
        },
        others:
          others.length > 0
            ? { tab: t('noPassword'), text: t('passkeyNote'), divider: true, items: others }
            : undefined,
        // uyepress is for the administrator alone, whatever the realm allows.
        foot: realm.registrationAllowed && !registrationDisabled && theme !== 'uyepress' && (
          <>
            <span>{t('noAccountYet')}</span> <Link href={url.registrationUrl}>{t('signUp')}</Link>
          </>
        ),
      }}
    />
  );
}
