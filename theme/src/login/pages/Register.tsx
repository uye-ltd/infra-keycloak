/* The realm profile has the email and, for uyeradio only, a name (docker/config/realms/uye.yaml), so there
   is no list of other attributes here: one more required attribute would need a field on this page. */
import type { PageContext } from '../KcContext';
import { usePage } from '../page';
import { Screen } from '../Screen';
import { Check, Field, Html, Link } from '../ui/controls';
import {
  confirmPassword,
  Consent,
  NewPasswordField,
  RADIO_NAME,
  RadioNameField,
  Turnstile,
} from '../ui/forms';

export default function Register({ kcContext }: { kcContext: PageContext<'register.ftl'> }) {
  const { t } = usePage();
  const { messagesPerField, passwordPolicies, profile, url } = kcContext;
  const radioName = profile.attributesByName[RADIO_NAME];
  const passwordError = messagesPerField.existsError('password');
  return (
    <Screen
      view={{
        kind: 'register',
        title: t('signUpTitle'),
        lead: t('signUpLead'),
        tab: t('signUpTitle'),
        messages: messagesPerField.exists('global') ? 'all' : 'none',
        form: {
          id: 'kc-register-form',
          action: url.registrationAction,
          onSubmit: (event) => {
            confirmPassword(event.currentTarget, 'password');
          },
          fields: (
            <>
              {radioName && <RadioNameField attribute={radioName} />}
              <Field
                id="email"
                label={t('email')}
                type="email"
                autoComplete="email"
                defaultValue={profile.attributesByName['email']?.value}
                error={messagesPerField.getFirstError('email', 'username') || undefined}
                autoFocus={!passwordError && !radioName}
                required
              />
              {kcContext.passwordRequired && (
                <NewPasswordField
                  id="password"
                  label={t('password')}
                  length={passwordPolicies?.length}
                  autoFocus={passwordError}
                />
              )}
              <Turnstile page={kcContext} />
              {kcContext.termsAcceptanceRequired && (
                <div>
                  <Check
                    id="termsAccepted"
                    name="termsAccepted"
                    aria-invalid={messagesPerField.existsError('termsAccepted') || undefined}
                    label={<Consent />}
                    required
                  />
                  {messagesPerField.existsError('termsAccepted') && (
                    <p className="err" role="alert">
                      <Html html={messagesPerField.get('termsAccepted')} />
                    </p>
                  )}
                </div>
              )}
            </>
          ),
          submit: t('createAccount'),
        },
        foot: (
          <>
            <span>{t('haveAccount')}</span> <Link href={url.loginUrl}>{t('signIn')}</Link>
          </>
        ),
      }}
    />
  );
}
