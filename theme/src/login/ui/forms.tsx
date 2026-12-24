/* Pieces of forms that several pages share. */
import type { KcContext, WithTurnstile } from '../KcContext';
import { usePage } from '../page';
import { PRIVACY_POLICY_URL } from '../site';
import { Button, Check, Field, Hidden } from './controls';

/** The field for the user: an email where accounts have no other name, as in the realm uye. */
export function UserField(props: {
  value?: string;
  error?: string;
  invalid?: boolean;
  passkey?: boolean;
}) {
  const { kcContext, t } = usePage();
  const byEmail = kcContext.realm.registrationEmailAsUsername;
  return (
    <Field
      id="username"
      label={t(byEmail ? 'email' : 'usernameOrEmailLabel')}
      type={byEmail ? 'email' : 'text'}
      autoComplete={props.passkey ? 'username webauthn' : 'username'}
      defaultValue={props.value}
      error={props.error}
      invalid={props.invalid}
      autoFocus={!props.value}
      required
    />
  );
}

/** One field for a new password. Keycloak wants it twice; `confirmed` fills in the second. */
export function NewPasswordField(props: {
  id: string;
  label: string;
  length?: number;
  autoFocus?: boolean;
}) {
  const { kcContext, t } = usePage();
  const { messagesPerField } = kcContext;
  const length = props.length ?? 0;
  return (
    <>
      <Field
        id={props.id}
        label={props.label}
        type="password"
        autoComplete="new-password"
        hint={length ? t('passwordHint', String(length)) : undefined}
        minLength={length || undefined}
        error={messagesPerField.getFirstError('password', 'password-confirm') || undefined}
        autoFocus={props.autoFocus}
        required
      />
      <input type="hidden" name="password-confirm" />
    </>
  );
}

export function confirmPassword(form: HTMLFormElement, id: string) {
  const [from, to] = [form.elements.namedItem(id), form.elements.namedItem('password-confirm')];
  if (from instanceof HTMLInputElement && to instanceof HTMLInputElement) to.value = from.value;
}

export function SignOutOthers() {
  const { t } = usePage();
  return (
    <Check id="logout-sessions" name="logout-sessions" value="on" label={t('signOutOthers')} />
  );
}

/** Shown only when the page was opened from the account pages, where the user may change their mind. */
export function CancelAction() {
  const { kcContext, t } = usePage();
  if (!kcContext.isAppInitiatedAction) return null;
  return (
    <Button kind="s" name="cancel-aia" value="true" formNoValidate>
      {t('cancel')}
    </Button>
  );
}

/** What a new user agrees to, on the registration page or after the first login with Google. */
export function Consent() {
  const { t } = usePage();
  return (
    <>
      {t('agree')}{' '}
      <a href={PRIVACY_POLICY_URL} target="_blank" rel="noopener">
        {t('privacyPolicy')}
      </a>
    </>
  );
}

type Attribute = Extract<
  KcContext,
  { pageId: 'register.ftl' }
>['profile']['attributesByName'][string];

/** The attribute of the profile that a client with the scope `uyeradio` asks for. */
export const RADIO_NAME = 'uyeradio_username';

/** The name in uyeradio; the rules are in docker/config/realms/uye.yaml. */
export function RadioNameField({ attribute }: { attribute: Attribute }) {
  const { kcContext, t } = usePage();
  // Before anything was sent Keycloak already reports the missing name as an error.
  const error = attribute.value && kcContext.messagesPerField.getFirstError(RADIO_NAME);
  return (
    <Field
      id={RADIO_NAME}
      label={t('uyeradioUsername')}
      autoComplete="nickname"
      hint={t('uyeradioUsernameHint')}
      defaultValue={attribute.value}
      error={error || undefined}
      minLength={2}
      maxLength={32}
      autoFocus
      required
    />
  );
}

/** The place for Cloudflare Turnstile. The script comes from the provider that checks the answer. */
export function Turnstile({ page }: { page: WithTurnstile }) {
  const { theme } = usePage();
  if (!page.turnstileSiteKey) return null;
  return (
    <div
      className="cf-turnstile turnstile"
      data-sitekey={page.turnstileSiteKey}
      data-action={page.turnstileAction}
      data-theme={theme === 'uye' || theme === 'uyeradio' ? 'dark' : 'auto'}
      data-language="en"
    />
  );
}

type Authenticators = Extract<KcContext, { pageId: 'login.ftl' }>['authenticators'];

/** The forms that the passkey script of Keycloak fills in and sends. */
export function PasskeyForms({ authenticators }: { authenticators: Authenticators }) {
  const { kcContext } = usePage();
  return (
    <>
      <form id="webauth" action={kcContext.url.loginAction} method="post" hidden>
        <Hidden
          values={{
            clientDataJSON: '',
            authenticatorData: '',
            signature: '',
            credentialId: '',
            userHandle: '',
            error: '',
          }}
        />
      </form>
      {authenticators && (
        <form id="authn_select" hidden>
          {authenticators.authenticators.map(({ credentialId }) => (
            <input
              key={credentialId}
              type="hidden"
              name="authn_use_chk"
              value={credentialId}
              readOnly
            />
          ))}
        </form>
      )}
    </>
  );
}
