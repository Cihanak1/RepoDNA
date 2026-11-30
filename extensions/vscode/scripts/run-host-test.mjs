/**
 * Runs the real VS Code Extension Host smoke test using an isolated temporary
 * --user-data-dir and --extensions-dir so the user's VS Code profile is never touched.
 * Requires a verified JSON proof report written from inside the Extension Host.
 */
import { spawnSync } from 'node:child_process';
import * as fs from 'node:fs';
import * as os from 'node:os';
import * as path from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const extRoot = path.resolve(__dirname, '..');
const testEntry = path.join(extRoot, 'dist', 'hostTest', 'index.js');

if (!fs.existsSync(testEntry)) {
  console.error(`Compiled host test entry not found: ${testEntry}. Run 'npm run compile' first.`);
  process.exit(1);
}

const tmpBase = fs.mkdtempSync(path.join(os.tmpdir(), 'repodna-vscode-host-'));
const userDataDir = path.join(tmpBase, 'user-data');
const extensionsDir = path.join(tmpBase, 'extensions');
const workspaceDir = path.join(tmpBase, 'sample-workspace');
const reportFile = path.join(tmpBase, 'host-test-report.json');
fs.mkdirSync(userDataDir, { recursive: true });
fs.mkdirSync(extensionsDir, { recursive: true });
fs.mkdirSync(workspaceDir, { recursive: true });
fs.writeFileSync(path.join(workspaceDir, 'app.py'), 'def hello() -> str:\n    return "ok"\n', 'utf8');

function resolveCodeExecutable() {
  if (process.env.VSCODE_EXECUTABLE_PATH && fs.existsSync(process.env.VSCODE_EXECUTABLE_PATH)) {
    return process.env.VSCODE_EXECUTABLE_PATH;
  }
  if (process.platform === 'win32') {
    const localAppData = process.env.LOCALAPPDATA || '';
    const candidate = path.join(localAppData, 'Programs', 'Microsoft VS Code', 'Code.exe');
    if (fs.existsSync(candidate)) {
      return candidate;
    }
  }
  return process.platform === 'win32' ? 'code.cmd' : 'code';
}

const codeBin = resolveCodeExecutable();
console.log(`[repodna-host-test] Launching ${codeBin} Extension Development Host...`);

const res = spawnSync(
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
    },
  }
);

let verifiedReport = null;
if (fs.existsSync(reportFile)) {
  verifiedReport = JSON.parse(fs.readFileSync(reportFile, 'utf8'));
  console.log('[repodna-host-test] VERIFIED REPORT:', JSON.stringify(verifiedReport, null, 2));
}

try {
  fs.rmSync(tmpBase, { recursive: true, force: true });
} catch {
  // Best-effort cleanup
}

if (!verifiedReport || verifiedReport.verified !== true) {
  console.error(
    `[repodna-host-test] FAILED: Extension Host did not write verified proof report (exit=${String(res.status)}).`
  );
  process.exit(1);
}
process.exit(0);
