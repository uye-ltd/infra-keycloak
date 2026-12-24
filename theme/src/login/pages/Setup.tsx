/* Adding and removing ways to sign in: asked for at sign-in, or opened from the account pages. */
import { type ComponentProps, useState } from 'react';
import { useScript } from 'keycloakify/login/pages/WebauthnRegister.useScript';
import type { PageContext } from '../KcContext';
import { usePage } from '../page';
import { Screen } from '../Screen';
import { Button, Check, Field, Hidden, Link, PostForm } from '../ui/controls';
import { CancelAction, RadioNameField, SignOutOthers } from '../ui/forms';

export function ConnectApp({ kcContext }: { kcContext: PageContext<'login-config-totp.ftl'> }) {
  const { t } = usePage();
  const { messagesPerField, mode, totp, url } = kcContext;
  const manual = mode === 'manual';
  const codeError = messagesPerField.get('totp');
  const nameError = messagesPerField.get('userLabel');
  const nameRequired = totp.otpCredentials.length > 0;
  return (
    <Screen
      view={{
        kind: 'otp',
        title: t('appTitle'),
        lead: t(manual ? 'appLeadManual' : 'appLead'),
        tab: t('appTab'),
        messages: codeError || nameError ? 'none' : 'errors',
        form: {
          id: 'kc-totp-settings-form',
          action: url.loginAction,
          fields: (
            <>
              {manual ? (
                <p>
                  {t('appKey')} <b className="key">{totp.totpSecretEncoded}</b>
                </p>
              ) : (
                <img
                  className="qr"
                  src={`data:image/png;base64,${totp.totpSecretQrCode}`}
                  alt={t('appQr')}
                  width="200"
                  height="200"
                />
              )}
              <Field
                id="totp"
                label={t('appCode')}
                autoComplete="one-time-code"
                inputMode="numeric"
                error={codeError || undefined}
                required
              />
              <Field
                id="userLabel"
                label={t('deviceName')}
                hint={t(nameRequired ? 'deviceNameRequired' : 'deviceNameHint')}
                autoComplete="off"
                error={nameError || undefined}
                required={nameRequired}
              />
              <Hidden values={{ totpSecret: totp.totpSecret, ...(mode && { mode }) }} />
              <SignOutOthers />
            </>
          ),
          link: manual ? (
            <Link href={totp.qrUrl}>{t('scanInstead')}</Link>
          ) : (
            <Link href={totp.manualUrl}>{t('cannotScan')}</Link>
          ),
          submit: t('saveApp'),
          cancel: <CancelAction />,
        },
      }}
    />
  );
}

export function SaveRecoveryCodes({
  kcContext,
}: {
  kcContext: PageContext<'login-recovery-authn-code-config.ftl'>;
}) {
  const { t } = usePage();
  const [copied, setCopied] = useState(false);
  const { recoveryAuthnCodesConfigBean: bean, url } = kcContext;
  const codes = bean.generatedRecoveryAuthnCodesList.map(
    (code) => `${code.slice(0, 4)}-${code.slice(4, 8)}-${code.slice(8)}`,
  );
  const text = codes.map((code, i) => `${i + 1}: ${code}`).join('\n');
  return (
    <Screen
      view={{
        kind: 'otp',
        title: t('codesTitle'),
        lead: t('codesLead'),
        tab: t('codesTab'),
        messages: 'errors',
        form: {
          id: 'kc-recovery-codes-settings-form',
          action: url.loginAction,
          fields: (
            <>
              <ol className="codes" id="kc-recovery-codes-list">
                {codes.map((code, i) => (
                  <li key={code}>
                    <span>{i + 1}:</span> {code}
                  </li>
                ))}
              </ol>
              <div className="tools">
                <Button
                  kind="s"
                  type="button"
                  onClick={() => {
                    void navigator.clipboard.writeText(text).then(() => {
                      setCopied(true);
                    });
                  }}
                >
                  {t(copied ? 'codesCopied' : 'codesCopy')}
                </Button>
                <a
                  className="btn s"
                  download="recovery-codes.txt"
                  href={`data:text/plain;charset=utf-8,${encodeURIComponent(`${t('codesFile')}\n\n${text}\n`)}`}
                >
                  <span>{t('codesDownload')}</span>
                </a>
              </div>
              <input
                type="hidden"
                name="generatedRecoveryAuthnCodes"
                value={bean.generatedRecoveryAuthnCodesAsString}
              />
              <input type="hidden" name="generatedAt" value={bean.generatedAt} />
              <input type="hidden" name="userLabel" value={t('codesTitle')} />
              <Check id="kcRecoveryCodesConfirmationCheck" label={t('codesSaved')} required />
              <SignOutOthers />
            </>
          ),
          submit: t('finish'),
          cancel: <CancelAction />,
        },
      }}
    />
  );
}

export function AddPasskey({ kcContext }: { kcContext: PageContext<'webauthn-register.ftl'> }) {
  const { i18n, t } = usePage();
  const { isSetRetry, url } = kcContext;
  useScript({ authButtonId: 'registerWebAuthn', kcContext, i18n });
  return (
    <Screen
      view={{
        kind: 'otp',
        title: t('addPasskeyTitle'),
        lead: t('addPasskeyLead'),
        tab: t('passkeyTab'),
        messages: 'errors',
        others: {
          items: [
            <form key="register" id="register" action={url.loginAction} method="post">
              <Hidden
                values={{
                  clientDataJSON: '',
                  attestationObject: '',
                  publicKeyCredentialId: '',
                  authenticatorLabel: '',
                  transports: '',
                  authenticatorAttachment: '',
                  error: '',
                }}
              />
              <SignOutOthers />
              <Button type="button" id="registerWebAuthn">
                {t('addPasskey')}
              </Button>
            </form>,
            !isSetRetry && kcContext.isAppInitiatedAction && (
              <PostForm key="cancel" id="kc-webauthn-settings-form" action={url.loginAction}>
                <CancelAction />
              </PostForm>
            ),
          ],
        },
      }}
    />
  );
}

export function PasskeyFailed({ kcContext }: { kcContext: PageContext<'webauthn-error.ftl'> }) {
  const { t } = usePage();
  const { execution, url } = kcContext;
  return (
    <Screen
      view={{
        kind: 'otp',
        title: t('passkeyFailedTitle'),
        tab: t('passkeyTab'),
        form: {
          id: 'kc-error-credential-form',
          action: url.loginAction,
          fields: (
            <>
              <input type="hidden" name="authenticationExecution" value={execution} />
              <input type="hidden" name="isSetRetry" value="retry" />
            </>
          ),
          submit: t('tryAgain'),
        },
        others: kcContext.isAppInitiatedAction
          ? {
              items: [
                <PostForm key="cancel" id="kc-webauthn-settings-form" action={url.loginAction}>
                  <CancelAction />
                </PostForm>,
              ],
            }
          : undefined,
      }}
    />
  );
}

/** The profile step when Keycloak has no field to ask for. */
export function ConfirmProfile({
  kcContext,
}: {
  kcContext: PageContext<'login-update-profile.ftl'>;
}) {
  const { t } = usePage();
  return (
    <Screen
      view={{
        kind: 'info',
        title: t('profileTitle'),
        lead: t('profileLead'),
        tab: t('profileTitle'),
        messages: 'none',
        form: {
          id: 'kc-update-profile-form',
          action: kcContext.url.loginAction,
          submit: t('continue'),
          cancel: kcContext.isAppInitiatedAction && <CancelAction />,
        },
      }}
    />
  );
}

/** An account that comes to uyeradio for the first time and has no name there yet. */
export function ChooseName({
  kcContext,
  attribute,
}: {
  kcContext: PageContext<'login-update-profile.ftl'>;
  attribute: ComponentProps<typeof RadioNameField>['attribute'];
}) {
  const { t } = usePage();
  return (
    <Screen
      view={{
        kind: 'info',
        title: t('chooseNameTitle'),
        lead: t('chooseNameLead'),
        tab: t('chooseNameTitle'),
        messages: 'none',
        form: {
          id: 'kc-update-profile-form',
          action: kcContext.url.loginAction,
          fields: <RadioNameField attribute={attribute} />,
          submit: t('continue'),
          cancel: kcContext.isAppInitiatedAction && <CancelAction />,
        },
      }}
    />
  );
}

export function RemoveMethod({ kcContext }: { kcContext: PageContext<'delete-credential.ftl'> }) {
  const { i18n, t } = usePage();
  return (
    <Screen
      view={{
        kind: 'info',
        title: t('removeTitle', i18n.advancedMsgStr(kcContext.credentialLabel)),
        lead: t('removeLead'),
        tab: t('remove'),
        messages: 'none',
        form: {
          action: kcContext.url.loginAction,
          fields: <input type="hidden" name="accept" value="true" />,
          submit: t('remove'),
          cancel: <CancelAction />,
        },
      }}
    />
  );
}
