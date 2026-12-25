import { afterEach, describe, expect, it, vi } from 'vitest';
import { ApiError, api } from './api.js';
import { holdStamp } from './caseStamp.js';
import { onEvent } from './events.js';

function answers(status, body) {
  vi.stubGlobal(
    'fetch',
    vi.fn().mockResolvedValue({
      ok: status < 400,
      status,
      json: async () => body,
    })
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('API errors', () => {
  it('reads a refusal the backend wrote as a sentence', async () => {
    answers(409, { detail: 'a case named “Rooftop” already exists' });
    await expect(api.get('/api/cases')).rejects.toThrow('a case named “Rooftop” already exists');
  });

  it('reads a schema rejection, which arrives as the validator’s list of objects', async () => {
    // FastAPI answers 422 with `detail` as an array. Handed straight to Error,
    // every validation failure in the app surfaced as "[object Object]".
    answers(422, {
      detail: [
        { loc: ['body', 'lon'], msg: 'Input should be less than or equal to 180', type: 'less_than_equal' },
      ],
    });
    await expect(api.post('/api/satellite/capture', {})).rejects.toThrow(
      'lon: Input should be less than or equal to 180'
    );
  });

  it('joins several rejected fields into one line', async () => {
    answers(422, {
      detail: [
        { loc: ['body', 'lat'], msg: 'field required' },
        { loc: ['body', 'zoom'], msg: 'must be an integer' },
      ],
    });
    await expect(api.post('/api/x', {})).rejects.toThrow('lat: field required; zoom: must be an integer');
  });

  it('falls back to the status when the body says nothing usable', async () => {
    answers(404, { detail: [] });
    await expect(api.get('/api/x')).rejects.toThrow('HTTP 404');
  });

  it('says a server crash is one, rather than a bare status', async () => {
    answers(500, { detail: [] });
    await expect(api.get('/api/x')).rejects.toThrow('Azimut hit an unexpected error (HTTP 500). Settings → System → Report an issue has its log.');
  });

  it('carries the status for callers that branch on it', async () => {
    answers(404, { detail: 'case not found' });
    await expect(api.get('/api/cases/nope')).rejects.toMatchObject({
      status: 404,
      constructor: ApiError,
    });
  });
});

describe('a request that reaches no server', () => {
  it('says the app is not running, not the browser’s “Failed to fetch”', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('Failed to fetch')));
    const failure = await api.put('/api/cases/c/notes/n', { text: 'x' }).catch((error) => error);
    expect(failure).toBeInstanceOf(ApiError);
    expect(failure.status).toBe(0);
    expect(failure.message).toBe('Azimut is not running. Start it again, then reload this tab.');
  });

  it('lets a cancelled request stay a cancellation', async () => {
    const aborted = Object.assign(new Error('The operation was aborted.'), { name: 'AbortError' });
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(aborted));
    await expect(api.get('/api/cases')).rejects.toBe(aborted);
  });
});

describe('a body that is not JSON', () => {
  it('hands back the bytes and the headers, and sends the request as JSON', async () => {
    const bytes = new Uint8Array([37, 80, 68, 70]).buffer;
    const fetch = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      arrayBuffer: async () => bytes,
      headers: new Headers({ 'X-Note-Pages': '[0]' }),
    });
    vi.stubGlobal('fetch', fetch);
    const answer = await api.postBytes('/api/templates/note/preview', { text: 'x' });
    expect(answer.data).toBe(bytes);
    expect(answer.headers.get('X-Note-Pages')).toBe('[0]');
    const [, init] = fetch.mock.calls[0];
    expect(init.body).toBe('{"text":"x"}');
    expect('bytes' in init).toBe(false);
  });

  it('says why a refusal was one, as any request does', async () => {
    answers(422, { detail: 'look.style: unknown style' });
    await expect(api.postBytes('/api/templates/note/preview', {})).rejects.toThrow('look.style: unknown style');
  });
});

describe('headers a caller adds', () => {
  it('join the JSON body\'s own, on a delete too, and the rest still reaches fetch', async () => {
    const fetch = vi.fn().mockResolvedValue({ ok: true, status: 200, json: async () => ({ ok: true }) });
    vi.stubGlobal('fetch', fetch);
    const signal = new AbortController().signal;
    await api.post('/api/cases/c1/geolocating/leads', { lat: 1, lon: 2 }, { signal, headers: { 'X-Azimut-Plugin': 'scout' } });
    await api.del('/api/cases/c1/geolocating/leads/ld1', { headers: { 'X-Azimut-Plugin': 'scout' } });
    const [[, posted], [, deleted]] = fetch.mock.calls;
    expect(posted).toMatchObject({ method: 'POST', signal, body: '{"lat":1,"lon":2}' });
    expect(posted.headers).toEqual({ 'X-Azimut-Plugin': 'scout', 'Content-Type': 'application/json' });
    expect(deleted).toMatchObject({ method: 'DELETE', headers: { 'X-Azimut-Plugin': 'scout' } });
  });
});

describe('the page writing in a case', () => {
  it('is told to whoever follows the case, and reads, saves online and refusals are not', async () => {
    const heard = [];
    const stop = onEvent('wrote', (event) => heard.push(event.case_id));
    const answer = (status) => vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: status < 400, status, json: async () => ({}) }));
    answer(200);
    await api.put('/api/cases/north%20quay/notes/n1', {});
    await api.get('/api/cases/quay/notes');
    await api.post('/api/cases/quay/online/save', {});
    await api.put('/api/settings/prefs', {});
    answer(409);
    await expect(api.post('/api/cases/quay/notes', {})).rejects.toThrow();
    stop();
    expect(heard).toEqual(['north quay']);
  });
});

describe('the stamp of a case', () => {
  const sent = () => fetch.mock.calls.at(-1)[1].headers['X-Azimut-Case-Stamp'];

  it('goes with every write to a case this window read, and with nothing else', async () => {
    answers(200, {});
    await api.put('/api/cases/dune/notes/n1', { text: 'a' });
    expect(sent()).toBeUndefined();
    holdStamp('dune', '');
    await api.put('/api/cases/dune/notes/n1', { text: 'a' });
    expect(sent()).toBe('none');
    holdStamp('dune', 'a1b2');
    await api.del('/api/cases/dune/entities/e1');
    expect(sent()).toBe('a1b2');
    await api.get('/api/cases/dune/notes/n1');
    expect(sent()).toBeUndefined();
    await api.post('/api/cases/dune/online/save', {});
    expect(sent()).toBeUndefined();
    await api.post('/api/cases/reef/entities', {});
    expect(sent()).toBeUndefined();
  });

  it('says so when another save came into the case since', async () => {
    const heard = [];
    const stop = onEvent('replaced', (event) => heard.push(event));
    holdStamp('dune', 'a1b2');
    answers(412, { detail: 'another save was brought into this case since this window read it' });
    await expect(api.put('/api/cases/dune/notes/n1', { text: 'a' })).rejects.toThrow('another save was brought');
    expect(heard).toEqual([{ type: 'replaced', case_id: 'dune', stamp: 'a1b2' }]);
    stop();
  });
});
