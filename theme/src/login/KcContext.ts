import type { ExtendKcContext } from 'keycloakify/login';
import type { ThemeName } from '../kc.gen';

export interface KcContextExtension {
  themeName: ThemeName;
  properties: Record<string, string>;
}

// Set by the provider that checks Cloudflare Turnstile; the README says how.
interface WithTurnstile {
  turnstileSiteKey?: string;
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
