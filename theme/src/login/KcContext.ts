import type { ExtendKcContext } from 'keycloakify/login';
import type { ThemeName } from '../kc.gen';

export interface KcContextExtension {
  themeName: ThemeName;
  properties: Record<string, string>;
}

// Set by ../../providers/turnstile when the page needs an answer of Cloudflare Turnstile.
export interface WithTurnstile {
  turnstileSiteKey?: string;
  turnstileAction?: string;
}

export type KcContextExtensionPerPage = {
  'register.ftl': WithTurnstile & Record<string, unknown>;
  'login-reset-password.ftl': WithTurnstile & Record<string, unknown>;
  'login-update-password.ftl': { passwordPolicies?: { length?: number } } & Record<string, unknown>;
};

export type KcContext = ExtendKcContext<KcContextExtension, KcContextExtensionPerPage>;

export type PageContext<PageId extends KcContext['pageId']> = Extract<
  KcContext,
  { pageId: PageId }
>;
