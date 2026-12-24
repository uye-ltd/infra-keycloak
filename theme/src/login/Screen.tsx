import { type ComponentType, lazy, useEffect } from 'react';
import { useInitialize } from 'keycloakify/login/Template.useInitialize';
import type { ThemeName } from '../kc.gen';
import { usePage } from './page';
import { Button, Link, PostForm } from './ui/controls';
import type { FullView, View } from './view';

const SHELLS: Record<ThemeName, ComponentType<{ view: FullView }>> = {
  uye: lazy(() => import('./shells/Uye')),
  lexikon: lazy(() => import('./shells/Lexikon')),
  uyepress: lazy(() => import('./shells/Uyepress')),
  uyeradio: lazy(() => import('./shells/Uyeradio')),
};
const SITES: Record<ThemeName, string> = {
  uye: 'UYE',
  lexikon: 'Lexikon',
  uyepress: 'uyepress',
  uyeradio: 'UYEBAR RADIO',
};

/** Adds what Keycloak may put on any page: messages, the current user, the way to other methods. */
export function Screen({ view }: { view: View }) {
  const { kcContext, theme, t } = usePage();
  const { auth, message, url } = kcContext;
  useInitialize({ kcContext, doUseDefaultCss: false });

  const title = `${view.title} - ${SITES[theme]}`;
  useEffect(() => {
    document.title = title;
  }, [title]);

  const full: FullView = { ...view };

  const show = view.messages ?? 'all';
  if (message && (show === 'all' || (show === 'errors' && message.type === 'error')))
    full.status = { type: message.type, html: message.summary };

  if (auth?.showUsername && !auth.showResetCredentials && auth.attemptedUsername)
    full.who = {
      name: auth.attemptedUsername,
      restart: <Link href={url.loginRestartFlowUrl}>{t('otherAccount')}</Link>,
    };

  if (auth?.showTryAnotherWayLink)
    full.others = {
      tab: t('noPhone'),
      text: t('noPhoneText'),
      ...view.others,
      items: [
        ...(view.others?.items ?? []),
        <PostForm key="other" id="kc-select-try-another-way-form" action={url.loginAction}>
          <input type="hidden" name="tryAnotherWay" value="on" />
          <Button kind="s">{t('otherMethod')}</Button>
        </PostForm>,
      ],
    };

  if (full.others?.items.length === 0) full.others = undefined;

  const Shell = SHELLS[theme];
  return <Shell view={full} />;
}
