/* Pages that say something and offer the next step. */
import type { ReactNode } from 'react';
import type { PageContext } from '../KcContext';
import { usePage } from '../page';
import { Screen } from '../Screen';
import { ButtonLink, Html, Link, PostForm, Button } from '../ui/controls';
import { CancelAction, Consent } from '../ui/forms';

export function CheckMail({ kcContext }: { kcContext: PageContext<'login-verify-email.ftl'> }) {
  const { t } = usePage();
  const { user, url } = kcContext;
  return (
    <Screen
      view={{
        kind: 'info',
        title: t('mailTitle'),
        tab: t('messageTab'),
        messages: 'errors',
        notes: [
          <>
            {t('mailSent')} <b>{user?.email}</b>. {t('mailOpen')}
          </>,
          t('mailSpam'),
        ],
        others: {
          items: [
            // From the account pages Keycloak expects a form, at sign-in a plain link.
            kcContext.isAppInitiatedAction ? (
              <PostForm key="again" id="kc-verify-email-form" action={url.loginAction}>
                <Button kind="s">{t('sendAgain')}</Button>
                <CancelAction />
              </PostForm>
            ) : (
              <ButtonLink key="again" href={url.loginAction}>
                {t('sendAgain')}
              </ButtonLink>
            ),
          ],
        },
        foot: !kcContext.isAppInitiatedAction && (
          <Link href={url.loginRestartFlowUrl}>{t('backToSignIn')}</Link>
        ),
      }}
    />
  );
}

/** Somebody came with Google, and an account with the same address exists already. */
export function CheckLinkMail({
  kcContext,
}: {
  kcContext: PageContext<'login-idp-link-email.ftl'>;
}) {
  const { t } = usePage();
  const { brokerContext, idpAlias, url } = kcContext;
  return (
    <Screen
      view={{
        kind: 'info',
        title: t('mailTitle'),
        tab: t('messageTab'),
        messages: 'errors',
        notes: [
          <>
            {t('mailSent')} <b>{brokerContext.username}</b>. {t('linkMailOpen', idpAlias)}
          </>,
          t('linkMailElsewhere'),
          t('mailSpam'),
        ],
        others: {
          tab: t('messageTab'),
          text: '',
          items: [
            // Keycloak has one address for both: it goes on after the link was opened, or sends it again.
            <a key="on" className="btn p" href={url.loginAction}>
              <span>{t('continue')}</span>
            </a>,
            <ButtonLink key="again" href={url.loginAction}>
              {t('sendAgain')}
            </ButtonLink>,
          ],
        },
        foot: <Link href={url.loginRestartFlowUrl}>{t('backToSignIn')}</Link>,
      }}
    />
  );
}

/** After the first login with Google; the registration page has a checkbox instead. */
export function Terms({ kcContext }: { kcContext: PageContext<'terms.ftl'> }) {
  const { t } = usePage();
  return (
    <Screen
      view={{
        kind: 'info',
        title: t('continueTitle'),
        lead: <Consent />,
        tab: t('messageTab'),
        messages: 'none',
        form: {
          action: kcContext.url.loginAction,
          fields: <input type="hidden" name="accept" value="on" />,
          submit: t('createAccount'),
        },
        others: {
          items: [
            <PostForm key="no" action={kcContext.url.loginAction}>
              <Button kind="s" name="cancel" value="on">
                {t('cancel')}
              </Button>
            </PostForm>,
          ],
        },
      }}
    />
  );
}

/** A link back to the site the user came from, when Keycloak knows it. */
function useBack(client: { baseUrl?: string; name?: string } | undefined, skip = false): ReactNode {
  const { i18n, t } = usePage();
  if (skip || !client?.baseUrl) return undefined;
  const name = client.name ? i18n.advancedMsgStr(client.name) : new URL(client.baseUrl).host;
  return <Link href={client.baseUrl}>{t('backTo', name)}</Link>;
}

export function Info({ kcContext }: { kcContext: PageContext<'info.ftl'> }) {
  const { i18n, t } = usePage();
  const { actionUri, client, message, messageHeader, pageRedirectUri, requiredActions, skipLink } =
    kcContext;
  const next = !skipLink && !pageRedirectUri && actionUri;
  const back = useBack(client, skipLink);
  return (
    <Screen
      view={{
        kind: 'info',
        title: messageHeader
          ? i18n.advancedMsgStr(messageHeader)
          : t(next ? 'continueTitle' : 'doneTitle'),
        tab: t('messageTab'),
        messages: 'none',
        notes: [
          <>
            <Html html={message.summary} />
            {requiredActions?.length ? (
              <b>
                {' '}
                {requiredActions.map((a) => i18n.advancedMsgStr(`requiredAction.${a}`)).join(', ')}
              </b>
            ) : null}
          </>,
        ],
        others: next
          ? {
              items: [
                <a key="next" className="btn p" href={actionUri}>
                  <span>{t('continue')}</span>
                </a>,
              ],
            }
          : undefined,
        foot:
          !skipLink && pageRedirectUri ? (
            <Link href={pageRedirectUri}>{t('continue')}</Link>
          ) : next ? undefined : (
            back
          ),
      }}
    />
  );
}

export function Failure({ kcContext }: { kcContext: PageContext<'error.ftl'> }) {
  const { t } = usePage();
  const { client, message, skipLink } = kcContext;
  const back = useBack(client, skipLink);
  return (
    <Screen
      view={{
        kind: 'info',
        title: t('errorPageTitle'),
        tab: t('messageTab'),
        messages: 'none',
        notes: [<Html key="text" html={message.summary} />],
        foot: back,
      }}
    />
  );
}

export function SignOut({ kcContext }: { kcContext: PageContext<'logout-confirm.ftl'> }) {
  const { t } = usePage();
  const { client, logoutConfirm, url } = kcContext;
  const back = useBack(client, logoutConfirm.skipLink);
  return (
    <Screen
      view={{
        kind: 'login',
        title: t('signOutTitle'),
        lead: t('signOutLead'),
        tab: t('signOutTitle'),
        form: {
          action: url.logoutConfirmAction,
          fields: (
            <>
              <input type="hidden" name="session_code" value={logoutConfirm.code} />
              <input type="hidden" name="confirmLogout" value="on" />
            </>
          ),
          submit: t('signOut'),
        },
        foot: back,
      }}
    />
  );
}

export function PageExpired({ kcContext }: { kcContext: PageContext<'login-page-expired.ftl'> }) {
  const { t } = usePage();
  const { url } = kcContext;
  return (
    <Screen
      view={{
        kind: 'login',
        title: t('expiredTitle'),
        lead: t('expiredLead'),
        tab: t('messageTab'),
        others: {
          items: [
            <ButtonLink key="on" id="loginContinueLink" href={url.loginAction}>
              {t('continue')}
            </ButtonLink>,
            <ButtonLink key="again" id="loginRestartLink" href={url.loginRestartFlowUrl}>
              {t('startAgain')}
            </ButtonLink>,
          ],
        },
      }}
    />
  );
}
