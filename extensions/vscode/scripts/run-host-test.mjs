/**
 * Runs the real VS Code Extension Host runtime workflow test using an isolated temporary
 * --user-data-dir and --extensions-dir + a live loopback RepoDNA backend on an ephemeral port.
 */
import { spawn, spawnSync } from 'node:child_process';
import * as fs from 'node:fs';
import * as net from 'node:net';
import * as os from 'node:os';
import * as path from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const extRoot = path.resolve(__dirname, '..');
const repoRoot = path.resolve(extRoot, '..', '..');
const testEntry = path.join(extRoot, 'dist', 'hostTest', 'index.js');

if (!fs.existsSync(testEntry)) {
  console.error(`Compiled host test entry not found: ${testEntry}. Run 'npm run compile' first.`);
  process.exit(1);
}

function getFreePort() {
  return new Promise((resolve, reject) => {
    const srv = net.createServer();
    srv.listen(0, '127.0.0.1', () => {
      const addr = srv.address();
      const port = typeof addr === 'object' && addr ? addr.port : 0;
      srv.close(() => resolve(port));
    });
    srv.on('error', reject);
  });
}

function resolvePythonBin() {
  const winVenv = path.join(repoRoot, '.venv', 'Scripts', 'python.exe');
  if (fs.existsSync(winVenv)) return winVenv;
  const nixVenv = path.join(repoRoot, '.venv', 'bin', 'python');
  if (fs.existsSync(nixVenv)) return nixVenv;
  return process.platform === 'win32' ? 'python' : 'python3';
}

function resolveCodeExecutable() {
  if (process.env.VSCODE_EXECUTABLE_PATH && fs.existsSync(process.env.VSCODE_EXECUTABLE_PATH)) {
    return process.env.VSCODE_EXECUTABLE_PATH;
  }
  if (process.platform === 'win32') {
    const localAppData = process.env.LOCALAPPDATA || '';
    const candidate = path.join(localAppData, 'Programs', 'Microsoft VS Code', 'Code.exe');
    if (fs.existsSync(candidate)) return candidate;
  }
  return process.platform === 'win32' ? 'code.cmd' : 'code';
}

async function waitForHealth(url, timeoutMs = 15000) {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    try {
      const r = await fetch(`${url}/api/health`);
      if (r.ok) return true;
    } catch {
      // Wait for startup
    }
    await new Promise((r) => setTimeout(r, 300));
  }
  return false;
}

const port = await getFreePort();
const backendUrl = `http://127.0.0.1:${port}`;
const pythonBin = resolvePythonBin();

const tmpBase = fs.mkdtempSync(path.join(os.tmpdir(), 'repodna-vscode-host-'));
const userDataDir = path.join(tmpBase, 'user-data');
const userSettingsDir = path.join(userDataDir, 'User');
const extensionsDir = path.join(tmpBase, 'extensions');
const workspaceDir = path.join(tmpBase, 'sample-workspace');
const reportFile = path.join(tmpBase, 'host-test-report.json');
fs.mkdirSync(userSettingsDir, { recursive: true });
fs.mkdirSync(extensionsDir, { recursive: true });
fs.mkdirSync(workspaceDir, { recursive: true });
fs.writeFileSync(path.join(workspaceDir, 'app.py'), 'def hello() -> str:\n    return "ok"\n', 'utf8');

console.log(`[repodna-host-test] Starting live RepoDNA backend on ${backendUrl}...`);
const backendProc = spawn(
  pythonBin,
  ['-m', 'uvicorn', 'repodna.api.app:app', '--host', '127.0.0.1', '--port', String(port)],
  {
    cwd: repoRoot,
    env: { ...process.env, REPODNA_ALLOWED_ROOTS: workspaceDir },
    stdio: 'ignore',
    shell: false,
  }
);
fs.writeFileSync(
  path.join(userSettingsDir, 'settings.json'),
  JSON.stringify({
    'repodna.backendUrl': backendUrl,
    'repodna.autoStartBackend': false,
    'security.workspace.trust.enabled': false,
  }),
  'utf8'
);

let verifiedReport = null;
try {
  const ready = await waitForHealth(backendUrl);
  if (!ready) {
    throw new Error(`Live backend did not become healthy at ${backendUrl}`);
  }

  const codeBin = resolveCodeExecutable();
  console.log(`[repodna-host-test] Launching ${codeBin} Extension Development Host...`);
  spawnSync(
    codeBin,
    [
      workspaceDir,
      '--disable-extensions',
      `--extensionDevelopmentPath=${extRoot}`,
      `--extensionTestsPath=${testEntry}`,
      `--user-data-dir=${userDataDir}`,
      `--extensions-dir=${extensionsDir}`,
      '--disable-gpu',
      '--skip-welcome',
      '--skip-release-notes',
    ],
    {
      stdio: 'inherit',
      shell: false,
      timeout: 90_000,
      env: {
        ...process.env,
        REPODNA_HOST_TEST_REPORT: reportFile,
        REPODNA_HOST_TEST_BACKEND_URL: backendUrl,
      },
    }
  );

  if (fs.existsSync(reportFile)) {
    verifiedReport = JSON.parse(fs.readFileSync(reportFile, 'utf8'));
    console.log('[repodna-host-test] VERIFIED REPORT:', JSON.stringify(verifiedReport, null, 2));
  }
} finally {
  if (!backendProc.killed) {
    backendProc.kill();
  }
  try {
    fs.rmSync(tmpBase, { recursive: true, force: true });
  } catch {
    // Best-effort cleanup
  }
}

if (!verifiedReport || verifiedReport.verified !== true || !verifiedReport.backendHandshakeVerified) {
  console.error('[repodna-host-test] FAILED: Extension Host runtime workflow did not complete.');
  process.exit(1);
}
process.exit(0);
