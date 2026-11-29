export async function request(path: string, key?: string, data?: object) {
  const headers = new Headers();
  if (key) headers.set('X-Review-Key', key);
  if (data) headers.set('Content-Type', 'application/json');
  const response = await fetch(path, {
    method: data ? 'POST' : 'GET', headers, cache: 'no-store',
    body: data ? JSON.stringify(data) : undefined,
  });
  if (!response.ok) {
    const failure = await response.json().catch(() => null);
    throw Error(failure?.error?.message || 'The local QuoteAI service could not complete the request.');
  }
  return response;
}

export async function api(path: string, key?: string, data?: object) {
  return (await request(path, key, data)).json();
}
