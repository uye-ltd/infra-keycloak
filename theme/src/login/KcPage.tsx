import { lazy, Suspense } from 'react';
import DefaultPage from 'keycloakify/login/DefaultPage';
import type { ClassKey, TemplateProps } from 'keycloakify/login/TemplateProps';
import { type I18n, useI18n } from './i18n';
import type { KcContext } from './KcContext';
import { PageContext } from './page';
import { Screen } from './Screen';
import Login from './pages/Login';
import {
  CheckLinkMail,
  CheckMail,
  Failure,
  Info,
  PageExpired,
  SignOut,
  Terms,
} from './pages/Messages';
import { NewPassword, ResetPassword } from './pages/Password';
import Register from './pages/Register';
import { ChooseMethod, LoginOtp, Passkey, RecoveryCode } from './pages/SecondStep';
import {
  AddPasskey,
  ChooseName,
  ConfirmProfile,
  ConnectApp,
  PasskeyFailed,
  RemoveMethod,
  SaveRecoveryCodes,
} from './pages/Setup';
import { RADIO_NAME } from './ui/forms';

const UserProfileFormFields = lazy(() => import('keycloakify/login/UserProfileFormFields'));

export default function KcPage({ kcContext }: { kcContext: KcContext }) {
  const { i18n } = useI18n({ kcContext });
  return (
    <Suspense>
      <PageContext value={{ kcContext, i18n }}>
        <Page kcContext={kcContext} i18n={i18n} />
      </PageContext>
    </Suspense>
  );
}

function Page({ kcContext, i18n }: { kcContext: KcContext; i18n: I18n }) {
  if (kcContext.pageId === 'login-update-profile.ftl') {
    // Keycloakify would ask for a name when the profile has nothing to fill in, as in the realm uye.
    const attributes = Object.values(kcContext.profile.attributesByName);
    if (!attributes.length) return <ConfirmProfile kcContext={kcContext} />;
    const [first] = attributes;
    if (attributes.length === 1 && first?.name === RADIO_NAME)
      return <ChooseName kcContext={kcContext} attribute={first} />;
  }

  switch (kcContext.pageId) {
    case 'login.ftl':
      return <Login kcContext={kcContext} />;
    case 'register.ftl':
      return <Register kcContext={kcContext} />;
    case 'login-otp.ftl':
      return <LoginOtp kcContext={kcContext} />;
    case 'login-recovery-authn-code-input.ftl':
      return <RecoveryCode kcContext={kcContext} />;
    case 'webauthn-authenticate.ftl':
      return <Passkey kcContext={kcContext} />;
    case 'select-authenticator.ftl':
      return <ChooseMethod kcContext={kcContext} />;
    case 'login-reset-password.ftl':
      return <ResetPassword kcContext={kcContext} />;
    case 'login-update-password.ftl':
      return <NewPassword kcContext={kcContext} />;
    case 'login-config-totp.ftl':
      return <ConnectApp kcContext={kcContext} />;
    case 'login-recovery-authn-code-config.ftl':
      return <SaveRecoveryCodes kcContext={kcContext} />;
    case 'webauthn-register.ftl':
      return <AddPasskey kcContext={kcContext} />;
    case 'webauthn-error.ftl':
      return <PasskeyFailed kcContext={kcContext} />;
    case 'delete-credential.ftl':
      return <RemoveMethod kcContext={kcContext} />;
    case 'login-verify-email.ftl':
      return <CheckMail kcContext={kcContext} />;
    case 'login-idp-link-email.ftl':
      return <CheckLinkMail kcContext={kcContext} />;
    case 'terms.ftl':
      return <Terms kcContext={kcContext} />;
    case 'info.ftl':
      return <Info kcContext={kcContext} />;
    case 'error.ftl':
      return <Failure kcContext={kcContext} />;
    case 'logout-confirm.ftl':
      return <SignOut kcContext={kcContext} />;
    case 'login-page-expired.ftl':
      return <PageExpired kcContext={kcContext} />;
    default:
      return (
        <DefaultPage
          kcContext={kcContext}
          i18n={i18n}
          classes={classes}
          Template={Template}
          doUseDefaultCss={false}
          UserProfileFormFields={UserProfileFormFields}
          doMakeUserConfirmPassword
        />
      );
  }
}

/* Pages that our flows do not reach keep the content of Keycloakify inside our shell. */
const classes = {
  kcFormGroupClass: 'field',
  kcInputClass: 'in',
  kcTextareaClass: 'in',
  kcInputErrorMessageClass: 'err',
  kcInputHelperTextBeforeClass: 'hint',
  kcInputHelperTextAfterClass: 'hint',
  kcButtonClass: 'btn',
  kcButtonPrimaryClass: 'p',
  kcButtonDefaultClass: 's',
  kcButtonSecondaryClass: 's',
} satisfies { [Key in ClassKey]?: string };

function Template(props: TemplateProps<KcContext, I18n>) {
  const { children, displayInfo, displayMessage = true, headerNode, infoNode, i18n } = props;
  return (
    <Screen
      view={{
        kind: 'info',
        title: props.documentTitle ?? i18n.msgStr('continueTitle'),
        lead: headerNode,
        tab: i18n.msgStr('messageTab'),
        messages: displayMessage ? 'all' : 'none',
        others: {
          items: [
            <div key="page" className="standard">
              {children}
            </div>,
          ],
        },
        foot: displayInfo && infoNode,
      }}
    />
  );
}
