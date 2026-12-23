import type { PageContext } from '../KcContext';
import { usePage } from '../page';
import { Screen } from '../Screen';
import { Link } from '../ui/controls';
import {
  CancelAction,
  confirmPassword,
  NewPasswordField,
  SignOutOthers,
  Turnstile,
  UserField,
} from '../ui/forms';

export function ResetPassword({
  kcContext,
}: {
  kcContext: PageContext<'login-reset-password.ftl'>;
}) {
  const { t } = usePage();
  const { auth, messagesPerField, url } = kcContext;
  const error = messagesPerField.get('username');
  return (
    <Screen
      view={{
        kind: 'reset',
        title: t('resetTitle'),
        lead: t('resetLead'),
        tab: t('messageTab'),
        messages: error ? 'none' : 'all',
        form: {
          id: 'kc-reset-password-form',
          action: url.loginAction,
          fields: (
            <>
              <UserField value={auth.attemptedUsername} error={error || undefined} />
              <Turnstile siteKey={kcContext.turnstileSiteKey} />
            </>
          ),
          submit: t('sendLink'),
        },
        foot: <Link href={url.loginUrl}>{t('backToSignIn')}</Link>,
      }}
    />
  );
}

export function NewPassword({
  kcContext,
}: {
  kcContext: PageContext<'login-update-password.ftl'>;
}) {
  const { t } = usePage();
  const { messagesPerField, passwordPolicies, url } = kcContext;
  const error = messagesPerField.existsError('password', 'password-confirm');
  return (
    <Screen
      view={{
        kind: 'reset',
        title: t('newPasswordTitle'),
        tab: t('password'),
        messages: error ? 'none' : 'errors',
        form: {
          id: 'kc-passwd-update-form',
          action: url.loginAction,
          onSubmit: (event) => {
            confirmPassword(event.currentTarget, 'password-new');
          },
          fields: (
            <NewPasswordField
              id="password-new"
              label={t('newPasswordLabel')}
              length={passwordPolicies?.length}
              autoFocus
            />
          ),
          option: <SignOutOthers />,
          submit: t('savePassword'),
          cancel: <CancelAction />,
        },
      }}
    />
  );
}
