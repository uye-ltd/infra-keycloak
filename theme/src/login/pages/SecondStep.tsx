/* What follows the password, or a link from a mail when the account has a second factor. */
import { useScript } from 'keycloakify/login/pages/WebauthnAuthenticate.useScript';
import type { PageContext } from '../KcContext';
import { usePage } from '../page';
import { Screen } from '../Screen';
import { Button, Check, Field, PostForm } from '../ui/controls';
import { PasskeyForms } from '../ui/forms';
import { KeyIcon } from '../ui/icons';

export function LoginOtp({ kcContext }: { kcContext: PageContext<'login-otp.ftl'> }) {
  const { t } = usePage();
  const { messagesPerField, otpLogin, url } = kcContext;
  const error = messagesPerField.get('totp');
  return (
    <Screen
      view={{
        kind: 'otp',
        title: t('codeTitle'),
        lead: t('codeLead'),
        tab: t('codeTab'),
        messages: error ? 'none' : 'all',
        form: {
          id: 'kc-otp-login-form',
          action: url.loginAction,
          fields: (
            <>
              {otpLogin.userOtpCredentials.length > 1 && (
                <fieldset className="choice">
                  <legend>{t('device')}</legend>
                  {otpLogin.userOtpCredentials.map(({ id, userLabel }) => (
                    <Check
                      key={id}
                      type="radio"
                      name="selectedCredentialId"
                      value={id}
                      defaultChecked={id === otpLogin.selectedCredentialId}
                      label={userLabel}
                    />
                  ))}
                </fieldset>
              )}
              <Field
                id="otp"
                label={t('codeLabel')}
                autoComplete="one-time-code"
                inputMode="numeric"
                error={error || undefined}
                autoFocus
                required
              />
            </>
          ),
          submit: t('confirm'),
        },
      }}
    />
  );
}

export function RecoveryCode({
  kcContext,
}: {
  kcContext: PageContext<'login-recovery-authn-code-input.ftl'>;
}) {
  const { t } = usePage();
  const { messagesPerField, recoveryAuthnCodesInputBean, url } = kcContext;
  const error = messagesPerField.get('recoveryCodeInput');
  const number = String(recoveryAuthnCodesInputBean.codeNumber);
  return (
    <Screen
      view={{
        kind: 'otp',
        title: t('codeTitle'),
        lead: t('recoveryLead', number),
        tab: t('codeTab'),
        messages: error ? 'none' : 'all',
        form: {
          id: 'kc-recovery-code-login-form',
          action: url.loginAction,
          fields: (
            <Field
              id="recoveryCodeInput"
              label={t('recoveryLabel', number)}
              autoComplete="off"
              error={error || undefined}
              autoFocus
              required
            />
          ),
          submit: t('confirm'),
        },
        others: { tab: t('otherMethod'), text: '', items: [] },
      }}
    />
  );
}

export function Passkey({ kcContext }: { kcContext: PageContext<'webauthn-authenticate.ftl'> }) {
  const { i18n, t } = usePage();
  useScript({ authButtonId: 'authenticateWebAuthnButton', kcContext, i18n });
  return (
    <Screen
      view={{
        kind: 'otp',
        title: t('passkeyTitle'),
        lead: t('passkeyLead'),
        tab: t('passkeyTab'),
        others: {
          tab: undefined,
          text: undefined,
          items: [
            <div key="passkey">
              <PasskeyForms authenticators={kcContext.authenticators} />
              <Button type="button" id="authenticateWebAuthnButton" icon={<KeyIcon />} autoFocus>
                {t('usePasskey')}
              </Button>
            </div>,
          ],
        },
      }}
    />
  );
}

export function ChooseMethod({
  kcContext,
}: {
  kcContext: PageContext<'select-authenticator.ftl'>;
}) {
  const { i18n, t } = usePage();
  const { auth, url } = kcContext;
  return (
    <Screen
      view={{
        kind: 'otp',
        title: t('chooseTitle'),
        tab: t('chooseTab'),
        others: {
          items: [
            <PostForm key="methods" id="kc-select-credential-form" action={url.loginAction}>
              {auth.authenticationSelections.map(({ authExecId, displayName, helpText }) => (
                <Button
                  key={authExecId}
                  kind="s"
                  className="method"
                  name="authenticationExecution"
                  value={authExecId}
                >
                  {i18n.advancedMsgStr(displayName)}
                  <small>{i18n.advancedMsgStr(helpText)}</small>
                </Button>
              ))}
            </PostForm>,
          ],
        },
      }}
    />
  );
}
