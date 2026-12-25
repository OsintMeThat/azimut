/**
 * A real Azimut behind the page, for what only two computers can show: the page is the dev
 * server's, and what it asks of the app is answered by a server with a workspace of its own, in a
 * folder that goes with the test. The other specs answer the page themselves (`app.fixture.js`).
 *
 * It takes the backend's Python: `AZIMUT_PYTHON`, else the checkout's `.venv` (`uv sync`). Where
 * there is none, a job that installs the frontend alone, the spec says so and is skipped.
 */
import { spawn } from 'node:child_process';
import { existsSync, mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { createServer, request as httpRequest } from 'node:http';
import { connect } from 'node:net';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = join(dirname(fileURLToPath(import.meta.url)), '../..');
const venv = join(root, '.venv', process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python');

export const PYTHON = process.env.AZIMUT_PYTHON || (existsSync(venv) ? venv : '');

const pause = (ms) => new Promise((done) => setTimeout(done, ms));

function listen(server) {
  return new Promise((done, failed) => {
    server.once('error', failed);
    server.listen(0, '127.0.0.1', () => done(server.address().port));
  });
}

async function freePort() {
  const probe = createServer();
  const port = await listen(probe);
  await new Promise((done) => probe.close(done));
  return port;
}

/**
 * One address for a page and its server, as the app has: the app's own paths go to that computer's
 * server, the rest, the hot-reload socket with it, to the dev server.
 */
async function door(azimut, pages) {
  const dev = Number(new URL(pages).port);
  const server = createServer((request, response) => {
    const port = /^\/(api|files|plugins)\//.test(request.url) ? azimut : dev;
    const asked = httpRequest({ host: '127.0.0.1', port, method: request.method, path: request.url, headers: request.headers }, (answer) => {
      response.writeHead(answer.statusCode, answer.headers);
      answer.pipe(response);
    });
    asked.on('error', () => response.destroy());
    response.on('close', () => asked.destroy());
    request.pipe(asked);
  });
  server.on('upgrade', (request, socket, head) => {
    const onward = connect(dev, '127.0.0.1', () => {
      const lines = Object.entries(request.headers).map(([name, value]) => `${name}: ${value}`);
      onward.write(`${request.method} ${request.url} HTTP/1.1\r\n${lines.join('\r\n')}\r\n\r\n`);
      onward.write(head);
      onward.pipe(socket).pipe(onward);
    });
    for (const side of [onward, socket]) side.on('error', () => (onward.destroy(), socket.destroy()));
  });
  const port = await listen(server);
  return {
    url: `http://127.0.0.1:${port}`,
    close: () => {
      server.closeAllConnections();
      server.close();
    },
  };
}

/** One disk: what every computer started on it sees as its home folder, gone with `clear`. */
export function disk() {
  const at = mkdtempSync(join(tmpdir(), 'azimut-e2e-'));
  const home = join(at, 'home');
  mkdirSync(home);
  return { at, home, clear: () => rmSync(at, { recursive: true, force: true, maxRetries: 5 }) };
}

/**
 * One computer: an Azimut with its own workspace on that disk, its page at `page`. `pages` is the
 * dev server's address and `me` the name on its saves.
 */
export async function startAzimut(on, name, { pages, me = '' }) {
  const workspace = join(on.at, name);
  mkdirSync(join(workspace, '.azimut/settings'), { recursive: true });
  writeFileSync(join(workspace, '.azimut/settings/settings.json'), JSON.stringify({ update_check_on_start: false, saves_name: me }));
  const port = await freePort();
  const server = spawn(PYTHON, ['-m', 'azimut', '--port', String(port), '--no-browser'], {
    cwd: on.at,
    // its own home: neither the drives nor the settings of whoever runs the tests
    env: { ...process.env, AZIMUT_HOME: workspace, HOME: on.home, USERPROFILE: on.home, PYTHONPATH: join(root, 'src') },
    stdio: ['ignore', 'ignore', 'pipe'],
  });
  let said = '';
  server.stderr.on('data', (chunk) => (said = (said + chunk).slice(-4000)));
  const url = `http://127.0.0.1:${port}`;

  /** Ask this server something, as a program would: what is the analyst's own press is left to the page. */
  async function ask(method, path, body) {
    const response = await fetch(`${url}${path}`, {
      method,
      headers: body ? { 'content-type': 'application/json' } : {},
      body: body && JSON.stringify(body),
    });
    if (!response.ok) throw new Error(`${method} ${path}: ${response.status} ${await response.text()}`);
    return response.json();
  }

  for (const end = Date.now() + 60_000; ; await pause(200)) {
    if (server.exitCode !== null) throw new Error(`Azimut did not start:\n${said}`);
    const up = await fetch(`${url}/api/health`).then((answer) => answer.json(), () => null);
    if (up) {
      // the tour and the notices are other specs' to show
      await ask('PUT', '/api/settings/prefs', { tour: 'done', whats_new_seen: up.version, find_beta_seen: true });
      break;
    }
    if (Date.now() > end) throw new Error(`Azimut did not answer:\n${said}`);
  }

  const way = await door(port, pages);
  return {
    name,
    page: way.url,
    workspace,
    ask,
    async stop() {
      way.close();
      if (server.exitCode !== null) return;
      const gone = new Promise((done) => server.once('exit', done));
      server.kill();
      await Promise.race([gone, pause(5000).then(() => server.kill('SIGKILL'))]);
    },
  };
}
