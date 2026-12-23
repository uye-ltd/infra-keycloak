import { createContext, use } from 'react';
import type { ThemeName } from '../kc.gen';
import type { KcContext } from './KcContext';
import type { I18n } from './i18n';

interface Page {
  kcContext: KcContext;
  i18n: I18n;
}

export const PageContext = createContext<Page | undefined>(undefined);

/** Texts and theme of the current page. */
export function usePage(): Page & { t: I18n['msgStr']; theme: ThemeName } {
  const page = use(PageContext);
  if (!page) throw new Error('No page context');
  return { ...page, t: page.i18n.msgStr, theme: page.kcContext.themeName };
}
