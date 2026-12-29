import { authEnabled, getToken } from './auth';

export type Kind = 'blank' | 'shape' | 'homophone' | 'okurigana';

export const KIND_LABELS: Record<Kind, string> = {
  blank: '書けない',
  shape: '形が違う',
  homophone: '別の字を書く',
  okurigana: '送りがな',
};

export interface ChildInput {
  nickname: string;
  grade: number;
}

export interface Child extends ChildInput {
  id: string;
}

export interface Entry {
  id: string;
  word: string;
  reading: string;
  sentence: string;
  kind: Kind | null;
  miss_count: number;
  last_missed_at: string;
  last_printed_at: string | null;
}

export interface Sheet {
  id: string;
  created_at: string;
  question_count: number;
}

export interface Candidate {
  word: string;
  reading: string;
}

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
  }
}

async function request(method: string, path: string, body?: unknown): Promise<Response> {
  const headers: Record<string, string> = {};
  if (body !== undefined) headers['Content-Type'] = 'application/json';
  if (authEnabled) {
    const token = await getToken();
    if (!token) throw new ApiError('ログインしてください', 401);
    headers.Authorization = `Bearer ${token}`;
  }
  let response: Response;
  try {
    response = await fetch(`/api${path}`, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError('通信できませんでした。接続を確かめてください', 0);
  }
  if (!response.ok) {
    const detail = await response.json().then(
      (data: { detail?: unknown }) => data.detail,
      () => undefined,
    );
    throw new ApiError(typeof detail === 'string' ? detail : 'うまくいきませんでした', response.status);
  }
  return response;
}

async function json<T>(method: string, path: string, body?: unknown): Promise<T> {
  return (await request(method, path, body)).json() as Promise<T>;
}

export const api = {
  children: () => json<Child[]>('GET', '/children'),
  createChild: (body: ChildInput) => json<Child>('POST', '/children', body),
  updateChild: (id: string, body: ChildInput) => json<Child>('PUT', `/children/${id}`, body),
  deleteChild: (id: string) => request('DELETE', `/children/${id}`),
  entries: (child: string) => json<Entry[]>('GET', `/children/${child}/entries`),
  record: (child: string, body: { word: string; reading: string; sentence: string; kind: Kind | null }) =>
    json<Entry>('POST', `/children/${child}/entries`, body),
  updateSentence: (child: string, id: string, sentence: string) =>
    json<Entry>('PUT', `/children/${child}/entries/${id}`, { sentence }),
  deleteEntry: (child: string, id: string) => request('DELETE', `/children/${child}/entries/${id}`),
  suggest: (child: string, word: string) =>
    json<{ reading: string; sentences: string[] }>('POST', `/children/${child}/suggest`, { word }),
  candidates: (char: string) => json<Candidate[]>('GET', `/kanji/${encodeURIComponent(char)}`),
  sheets: (child: string) => json<Sheet[]>('GET', `/children/${child}/sheets`),
  createSheet: (child: string, body: { entry_ids?: string[]; limit?: number }) =>
    json<Sheet & { skipped: string[] }>('POST', `/children/${child}/sheets`, body),
  sheetHtml: async (child: string, id: string) =>
    (await request('GET', `/children/${child}/sheets/${id}/html`)).text(),
};

export function messageOf(error: unknown): string {
  return error instanceof Error ? error.message : 'うまくいきませんでした';
}
