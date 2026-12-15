export class RequestError extends Error {
  readonly status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

export async function request<T>(url: string, method?: 'GET' | 'POST', body?: object): Promise<T>;
export async function request(url: string, method: 'PUT', body: object): Promise<void>;
export async function request<T>(url: string, method = 'GET', body?: object): Promise<T | void> {
  const response = await fetch(url, {
    method,
    headers: { 'Content-Type': 'application/json' },
    body: body && JSON.stringify(body),
  });
  if (response.ok && method === 'PUT') return;

  const contentType = response.headers.get('content-type') ?? '';
  const payload = contentType.includes('application/json')
    ? await response.json().catch(() => undefined)
    : undefined;

  if (!response.ok) {
    const message = typeof payload?.error === 'string' ? payload.error : undefined;
    throw new RequestError(message || 'Request failed (HTTP ' + response.status + ').', response.status);
  }
  if (payload === undefined) throw new Error('The server returned an unreadable response.');
  return payload as T;
}

export function newTrialId(source: Pick<Crypto, 'getRandomValues'> = crypto): string {
  const bytes = source.getRandomValues(new Uint8Array(16));
  return 'TS-' + Array.from(bytes, value => value.toString(16).padStart(2, '0')).join('');
}
