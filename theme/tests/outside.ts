/* What a browser loads from Cloudflare and Google. ../../tests/outside.py plays their servers for
   Keycloak: it answers with whatever the token of Turnstile or the code of Google says. */
import type { Route } from '@playwright/test';

export const CLOUDFLARE = 'https://challenges.cloudflare.com';

/** Draws a box of the real size in a frame, as api.js does, and leaves the answer in the form. */
const draw = `
  for (const box of document.querySelectorAll('.cf-turnstile')) {
    const { action, sitekey } = box.dataset;
    const answer = { success: SUCCESS, hostname: location.hostname, action, sitekey };
    const [input, frame] = [document.createElement('input'), document.createElement('iframe')];
    Object.assign(input, { type: 'hidden', name: 'cf-turnstile-response', value: JSON.stringify(answer) });
    Object.assign(frame, { src: '${CLOUDFLARE}/frame', title: 'Turnstile', width: 300, height: 65 });
    frame.style.border = '0';
    box.append(input, frame);
  }`;
const frame =
  '<!doctype html><html lang="en"><title>Turnstile</title><body style="background:#eee;color:#000">box';

export async function cloudflare(route: Route, success: boolean): Promise<void> {
  await route.fulfill(
    route.request().url() === `${CLOUDFLARE}/turnstile/v0/api.js`
      ? { contentType: 'text/javascript', body: draw.replace('SUCCESS', String(success)) }
      : { contentType: 'text/html', body: frame },
  );
}

/** The button for Google: somebody picks an account there and comes back. Playwright does not see where
    a redirect leads, so this answers the request to Keycloak and skips the page of Google. */
export async function google(route: Route, email: string): Promise<void> {
  const answer = await route.fetch({ maxRedirects: 0 });
  const asked = new URL(answer.headers()['location'] ?? '');
  if (asked.origin !== 'https://accounts.google.com') throw new Error(`not Google: ${asked.href}`);
  const get = (name: string) => asked.searchParams.get(name) ?? '';
  const back = new URL(get('redirect_uri'));
  back.searchParams.set('state', get('state'));
  const code = { nonce: get('nonce'), challenge: get('code_challenge'), sub: email, email };
  back.searchParams.set('code', JSON.stringify({ ...code, email_verified: true }));
  await route.fulfill({ response: answer, headers: { ...answer.headers(), location: back.href } });
}
