/** Cognito のログイン画面を使うログイン(認可コード + PKCE)。 */

const domain = import.meta.env.VITE_COGNITO_DOMAIN as string | undefined;
const clientId = import.meta.env.VITE_COGNITO_CLIENT_ID as string | undefined;

/** 設定がなければログインなしで動く。API 側は設定に関係なく必ずログインを確かめる。 */
export const authEnabled = Boolean(domain && clientId);

const redirectUri = `${window.location.origin}/callback`;
const ID_TOKEN = 'kanji.idToken';
const REFRESH_TOKEN = 'kanji.refreshToken';
const LOGIN = 'kanji.login';

function base64Url(bytes: Uint8Array): string {
  return btoa(String.fromCharCode(...bytes)).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
}

function random(): string {
  return base64Url(crypto.getRandomValues(new Uint8Array(32)));
}

export async function login(): Promise<void> {
  const verifier = random();
  const state = random();
  sessionStorage.setItem(LOGIN, JSON.stringify({ verifier, state }));
  const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(verifier));
  const params = new URLSearchParams({
    client_id: clientId ?? '',
    response_type: 'code',
    scope: 'openid email profile',
    redirect_uri: redirectUri,
    state,
    code_challenge_method: 'S256',
    code_challenge: base64Url(new Uint8Array(digest)),
  });
  window.location.assign(`${domain}/oauth2/authorize?${params}`);
}

export function logout(): void {
  sessionStorage.removeItem(ID_TOKEN);
  localStorage.removeItem(REFRESH_TOKEN);
  const params = new URLSearchParams({ client_id: clientId ?? '', logout_uri: `${window.location.origin}/` });
  window.location.assign(`${domain}/logout?${params}`);
}

async function requestToken(values: Record<string, string>): Promise<string | null> {
  const response = await fetch(`${domain}/oauth2/token`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
    body: new URLSearchParams({ client_id: clientId ?? '', ...values }),
  });
  if (!response.ok) return null;
  const data = (await response.json()) as { id_token: string; refresh_token?: string };
  sessionStorage.setItem(ID_TOKEN, data.id_token);
  if (data.refresh_token) localStorage.setItem(REFRESH_TOKEN, data.refresh_token);
  return data.id_token;
}

/** ログイン画面から戻ってきたときの処理。 */
export async function finishLogin(): Promise<void> {
  if (window.location.pathname !== '/callback') return;
  const params = new URLSearchParams(window.location.search);
  const saved = JSON.parse(sessionStorage.getItem(LOGIN) ?? 'null') as { verifier: string; state: string } | null;
  sessionStorage.removeItem(LOGIN);
  window.history.replaceState(null, '', '/');
  const code = params.get('code');
  if (!code || !saved || params.get('state') !== saved.state) return;
  await requestToken({
    grant_type: 'authorization_code',
    redirect_uri: redirectUri,
    code,
    code_verifier: saved.verifier,
  });
}

function isFresh(token: string): boolean {
  try {
    const payload = (token.split('.')[1] ?? '').replace(/-/g, '+').replace(/_/g, '/');
    const { exp } = JSON.parse(atob(payload)) as { exp: number };
    return Date.now() < (exp - 60) * 1000;
  } catch {
    return false;
  }
}

let refreshing: Promise<string | null> | null = null;

/** 使える ID トークンを返す。期限が切れていれば取り直す。null ならログインが必要。 */
export async function getToken(): Promise<string | null> {
  const token = sessionStorage.getItem(ID_TOKEN);
  if (token && isFresh(token)) return token;
  const refreshToken = localStorage.getItem(REFRESH_TOKEN);
  if (!refreshToken) return null;
  refreshing ??= requestToken({ grant_type: 'refresh_token', refresh_token: refreshToken }).finally(() => {
    refreshing = null;
  });
  return refreshing;
}
