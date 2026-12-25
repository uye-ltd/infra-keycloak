/* The Admin API, the mailbox and the authenticator app, as the tests need them. */
import { createHmac, randomBytes } from 'node:crypto';
import { setTimeout as sleep } from 'node:timers/promises';

function env(name: string): string {
  const value = process.env[name];
  if (!value) throw new Error(`${name} is not set; run tests/browser.sh`);
  return value;
}

export const KEYCLOAK = `http://localhost:${env('KEYCLOAK_PORT')}`;
const MAILPIT = `http://localhost:${env('MAILPIT_PORT')}/api/v1`;
export const INVITED = env('TEST_INVITED_EMAIL');
export const SITE_KEY = env('OUTSIDE_TURNSTILE_SITE_KEY');
export const SECRETS = [env('OUTSIDE_TURNSTILE_SECRET_KEY'), env('OUTSIDE_GOOGLE_CLIENT_SECRET')];

export const THEMES = ['uye', 'lexikon', 'uyepress', 'uyeradio'] as const;
export type Theme = (typeof THEMES)[number];
export type Realm = 'uye' | 'uye-internal';

export const PASSWORD = 'correct-horse-battery';
/** The site of the test clients: any page that the browser can open. */
export const SITE = `${KEYCLOAK}/realms/uye`;

/** The Admin API as uye-config. `path` starts below /admin/realms/. */
export async function admin<T = unknown>(method: string, path: string, body?: unknown): Promise<T> {
  const login = await fetch(`${KEYCLOAK}/realms/master/protocol/openid-connect/token`, {
    method: 'POST',
    body: new URLSearchParams({
      grant_type: 'client_credentials',
      client_id: 'uye-config',
      client_secret: env('UYE_CONFIG_CLIENT_SECRET'),
    }),
  });
  const { access_token: token } = (await login.json()) as { access_token: string };
  const answer = await fetch(`${KEYCLOAK}/admin/realms/${path}`, {
    method,
    headers: { authorization: `Bearer ${token}`, 'content-type': 'application/json' },
    ...(body !== undefined && { body: JSON.stringify(body) }),
  });
  const text = await answer.text();
  if (!answer.ok) throw new Error(`${method} ${path}: ${answer.status} ${text.slice(0, 300)}`);
  return (text ? JSON.parse(text) : undefined) as T;
}

/** An address that no earlier run used. */
export const address = (name: string) => `${name}-${randomBytes(4).toString('hex')}@example.com`;

/** `key`: the secret of an authenticator app that is set up already, see App. */
export async function createUser(
  realm: Realm,
  email: string,
  password?: string,
  key?: string,
): Promise<string> {
  const credentials: object[] = password
    ? [{ type: 'password', value: password, temporary: false }]
    : [];
  if (key) {
    const app = { subType: 'totp', digits: 6, period: 30, algorithm: 'HmacSHA1' };
    credentials.push({
      type: 'otp',
      secretData: JSON.stringify({ value: key }),
      credentialData: JSON.stringify(app),
    });
  }
  await admin('POST', `${realm}/users`, {
    username: email,
    email,
    emailVerified: password !== undefined,
    enabled: true,
    credentials,
  });
  const users = await admin<{ id: string }[]>(
    'GET',
    `${realm}/users?exact=true&username=${encodeURIComponent(email)}`,
  );
  const [user] = users;
  if (!user) throw new Error(`${email} was not created`);
  return user.id;
}

export interface Mail {
  Subject: string;
  HTML: string;
  Text: string;
}

/** The newest of `count` messages to an address. */
export async function mail(to: string, count = 1): Promise<Mail & { link: string }> {
  for (let i = 0; i < 60; i++) {
    const query = new URLSearchParams({ query: `to:${to}` });
    const found = (await (await fetch(`${MAILPIT}/search?${query.toString()}`)).json()) as {
      messages: { ID: string }[];
    };
    const [newest] = found.messages;
    if (newest && found.messages.length >= count) {
      const message = (await (await fetch(`${MAILPIT}/message/${newest.ID}`)).json()) as Mail;
      const link = /http\S+\/login-actions\/action-token\?\S+/.exec(message.Text)?.[0];
      if (!link) throw new Error(`no link in: ${message.Text}`);
      return { ...message, link };
    }
    await sleep(250);
  }
  throw new Error(`no message to ${to}`);
}

/** An authenticator app. A code works once, so it waits for the next period when needed. */
export class App {
  private last = 0;
  constructor(private readonly secret: string) {}

  async code(): Promise<string> {
    const now = () => Math.floor(Date.now() / 30_000);
    const period = Math.max(this.last + 1, now());
    // The server accepts one period ahead.
    while (period - now() > 1) await sleep(500);
    this.last = period;
    const counter = Buffer.alloc(8);
    counter.writeBigUInt64BE(BigInt(period));
    const digest = createHmac('sha1', this.secret).update(counter).digest();
    const offset = (digest.at(-1) ?? 0) & 15;
    return String((digest.readUInt32BE(offset) & 0x7fffffff) % 1_000_000).padStart(6, '0');
  }
}
