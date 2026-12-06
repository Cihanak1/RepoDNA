import { ChildProcess, spawn } from 'node:child_process';
import * as crypto from 'node:crypto';
import * as fs from 'node:fs';
import * as net from 'node:net';
import * as path from 'node:path';
import { AnalysisResultDTO, CLIENT_PROTOCOL_VERSION, EcosystemHandshake, QualityFindingDTO } from './types';

const LOOPBACK_HOSTS = new Set(['127.0.0.1', 'localhost', '::1', '[::1]']);

export function isLoopbackUrl(rawUrl: string): boolean {
  try {
    const parsed = new URL(rawUrl);
    if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') {
      return false;
    }
    return LOOPBACK_HOSTS.has(parsed.hostname.toLowerCase());
  } catch {
    return false;
  }
}

export function redactLogLine(line: string): string {
  return line
    .replace(/\bgh[pousr]_[A-Za-z0-9_]{20,}\b/g, '[REDACTED_TOKEN]')
    .replace(/\bsk-(?:proj-|ant-)?[A-Za-z0-9_-]{20,}\b/g, '[REDACTED_API_KEY]')
    .replace(/\b(?:AKIA|ASIA)[0-9A-Z]{16}\b/g, '[REDACTED_AWS_KEY]');
}

export function discoverPythonExecutable(
  explicitPythonPath: string,
  workspaceRoot?: string
): string {
  const cleaned = explicitPythonPath.trim();
  if (cleaned) {
    return cleaned;
  }
  if (workspaceRoot) {
    const candidates =
      process.platform === 'win32'
        ? [
            path.join(workspaceRoot, '.venv', 'Scripts', 'python.exe'),
            path.join(workspaceRoot, 'venv', 'Scripts', 'python.exe'),
          ]
        : [
            path.join(workspaceRoot, '.venv', 'bin', 'python'),
            path.join(workspaceRoot, 'venv', 'bin', 'python'),
          ];
    for (const cand of candidates) {
      if (fs.existsSync(cand)) {
        return cand;
      }
    }
  }
  return process.platform === 'win32' ? 'python' : 'python3';
}

export async function findFreeLoopbackPort(): Promise<number> {
  return new Promise<number>((resolve, reject) => {
    const server = net.createServer();
    server.unref();
    server.on('error', reject);
    server.listen(0, '127.0.0.1', () => {
      const addr = server.address();
      if (!addr || typeof addr === 'string') {
        server.close(() => reject(new Error('Unable to allocate loopback port')));
        return;
      }
      const port = addr.port;
      server.close(() => resolve(port));
    });
  });
}

export async function verifyBackendHandshake(
  baseUrl: string,
  timeoutMs: number = 3000,
  expectedToken?: string
): Promise<EcosystemHandshake> {
  if (!isLoopbackUrl(baseUrl)) {
    throw new Error(`Refusing to connect to non-loopback backend URL: ${baseUrl}`);
  }
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  const clientNonce = crypto.randomBytes(16).toString('hex');
  try {
    const resp = await fetch(
      `${baseUrl.replace(/\/$/, '')}/api/ecosystem/handshake?client_protocol=${encodeURIComponent(CLIENT_PROTOCOL_VERSION)}&client_nonce=${encodeURIComponent(clientNonce)}`,
      { signal: controller.signal, redirect: 'error' }
    );
    if (!resp.ok) {
      throw new Error(`Handshake endpoint returned HTTP ${resp.status}`);
    }
    const data = (await resp.json()) as EcosystemHandshake;
    if (data.service !== 'repodna-backend') {
      throw new Error(`Port impersonation rejected: service='${String(data.service)}' is not repodna-backend`);
    }
    if (!data.compatible) {
      throw new Error(data.compatibility_message || 'Incompatible RepoDNA backend protocol version');
    }
    if (expectedToken) {
      const expectedProof = crypto
        .createHmac('sha256', expectedToken)
        .update(clientNonce)
        .digest('hex');
      const actualProof = typeof data.instance_proof === 'string' ? data.instance_proof : '';
      const expectedBuf = Buffer.from(expectedProof, 'utf8');
      const actualBuf = Buffer.from(actualProof, 'utf8');
      if (
        expectedBuf.length !== actualBuf.length ||
        !crypto.timingSafeEqual(expectedBuf, actualBuf)
      ) {
        throw new Error('Backend instance authentication proof mismatch (possible port takeover rejected).');
      }
    }
    return data;
  } finally {
    clearTimeout(timer);
  }
}

export class BackendManager {
  private ownedProcess: ChildProcess | null = null;
  private activeUrl: string | null = null;
  private activeHandshake: EcosystemHandshake | null = null;
  private sessionToken: string | null = null;
  private readonly logFn: (msg: string) => void;

  constructor(logFn: (msg: string) => void) {
    this.logFn = logFn;
  }

  public get url(): string | null {
    return this.activeUrl;
  }

  public get handshake(): EcosystemHandshake | null {
    return this.activeHandshake;
  }

  public getAuthHeaders(extra?: Record<string, string>): Record<string, string> {
    const headers: Record<string, string> = { ...(extra ?? {}) };
    if (this.sessionToken) {
      headers['Authorization'] = `Bearer ${this.sessionToken}`;
    }
    return headers;
  }

  public async authorizedFetch(urlOrPath: string, init: RequestInit = {}): Promise<Response> {
    const fullUrl = urlOrPath.startsWith('http://') || urlOrPath.startsWith('https://')
      ? urlOrPath
      : `${(this.activeUrl ?? '').replace(/\/$/, '')}${urlOrPath}`;
    if (!isLoopbackUrl(fullUrl)) {
      throw new Error(`Refusing to send request to non-loopback URL: ${fullUrl}`);
    }
    const mergedHeaders = new Headers(init.headers);
    if (this.sessionToken) {
      mergedHeaders.set('Authorization', `Bearer ${this.sessionToken}`);
    }
    return fetch(fullUrl, {
      ...init,
      headers: mergedHeaders,
      redirect: 'error',
    });
  }

  public isOwnedProcessRunning(): boolean {
    return this.ownedProcess !== null && this.ownedProcess.exitCode === null;
  }

  /**
   * Ensures a verified loopback RepoDNA backend is available.
   * Refuses to spawn or connect automatically in untrusted workspaces.
   */
  public async ensureConnected(options: {
    isWorkspaceTrusted: boolean;
    configuredBackendUrl: string;
    configuredPythonPath: string;
    autoStartBackend: boolean;
    workspaceRoot?: string;
    startupTimeoutMs?: number;
  }): Promise<{ url: string; handshake: EcosystemHandshake; owned: boolean }> {
    if (!options.isWorkspaceTrusted) {
      throw new Error(
        'Workspace is in Restricted Mode (Untrusted). RepoDNA will not start a backend process or analyze files until workspace trust is granted.'
      );
    }

    // 1. Reuse existing verified connection
    if (this.activeUrl) {
      try {
        const hs = await verifyBackendHandshake(this.activeUrl, 2000);
        this.activeHandshake = hs;
        return { url: this.activeUrl, handshake: hs, owned: this.isOwnedProcessRunning() };
      } catch {
        this.activeUrl = null;
        this.activeHandshake = null;
      }
    }

    // 2. Try user-configured loopback backend URL (never owned by extension)
    const cfgUrl = options.configuredBackendUrl.trim();
    if (cfgUrl) {
      const hs = await verifyBackendHandshake(cfgUrl, 3000);
      this.activeUrl = cfgUrl.replace(/\/$/, '');
      this.activeHandshake = hs;
      this.logFn(`Connected to user-managed RepoDNA backend at ${this.activeUrl} (v${hs.product_version})`);
      return { url: this.activeUrl, handshake: hs, owned: false };
    }

    if (!options.autoStartBackend) {
      throw new Error(
        'No RepoDNA backend URL configured and repodna.autoStartBackend is disabled.'
      );
    }

    // 3. Spawn extension-owned local loopback backend with shell: false & per-launch HMAC token in env
    const pythonExec = discoverPythonExecutable(options.configuredPythonPath, options.workspaceRoot);
    const port = await findFreeLoopbackPort();
    const candidateUrl = `http://127.0.0.1:${port}`;
    const ephemeralToken = crypto.randomBytes(32).toString('base64url');
    this.logFn(`Starting local RepoDNA backend on ${candidateUrl} using '${pythonExec}'`);

    const child = spawn(
      pythonExec,
      ['-m', 'uvicorn', 'repodna.api.app:app', '--host', '127.0.0.1', '--port', String(port)],
      {
        shell: false,
        windowsHide: true,
        stdio: ['ignore', 'pipe', 'pipe'],
        env: {
          ...process.env,
          REPODNA_API_TOKEN: ephemeralToken,
        },
      }
    );

    child.stdout?.on('data', (buf: Buffer) => {
      this.logFn(`[backend] ${redactLogLine(buf.toString('utf8').trim())}`);
    });
    child.stderr?.on('data', (buf: Buffer) => {
      this.logFn(`[backend] ${redactLogLine(buf.toString('utf8').trim())}`);
    });
    child.on('exit', (code) => {
      this.logFn(`Owned RepoDNA backend exited with code ${String(code)}`);
      if (this.ownedProcess === child) {
        this.ownedProcess = null;
        this.activeUrl = null;
        this.activeHandshake = null;
      }
    });

    this.ownedProcess = child;

    const deadline = Date.now() + (options.startupTimeoutMs ?? 15000);
    while (Date.now() < deadline) {
      if (child.exitCode !== null) {
        this.ownedProcess = null;
        throw new Error(
          `RepoDNA backend failed to start (exit code ${child.exitCode}). Ensure RepoDNA is installed in '${pythonExec}' from the official GitHub Release wheel or source checkout (do NOT install the unrelated 'repodna' package from PyPI).`
        );
      }
      try {
        const hs = await verifyBackendHandshake(candidateUrl, 1200, ephemeralToken);
        this.activeUrl = candidateUrl;
        this.activeHandshake = hs;
        this.sessionToken = ephemeralToken;
        return { url: candidateUrl, handshake: hs, owned: true };
      } catch {
        await new Promise((r) => setTimeout(r, 300));
      }
    }

    this.dispose();
    throw new Error(`Timed out waiting for RepoDNA backend startup on ${candidateUrl}`);
  }

  /**
   * Terminates ONLY the child process owned by this extension instance.
   * Never terminates external user-managed backends.
   */
  public dispose(): void {
    if (this.ownedProcess && this.ownedProcess.exitCode === null) {
      this.logFn(`Stopping extension-owned RepoDNA backend (PID ${String(this.ownedProcess.pid)})`);
      try {
        this.ownedProcess.kill();
      } catch {
        // Ignore already-exited process errors
      }
    }
    this.ownedProcess = null;
    this.activeUrl = null;
    this.activeHandshake = null;
    this.sessionToken = null;
  }

  /**
   * Executes a local static repository scan against POST /api/scan and retrieves
   * paginated quality findings when available. Validates response structure and
   * non-empty analysis_id to prevent silent or malformed analysis state.
   */
  public async executeWorkspaceScan(
    workspacePath: string,
    useCache = true
  ): Promise<{
    analysis: AnalysisResultDTO;
    qualityFindings: QualityFindingDTO[];
    qualityFreshness: 'fresh' | 'unavailable';
  }> {
    if (!this.activeUrl) {
      throw new Error('RepoDNA backend is not connected.');
    }
    const scanResp = await this.authorizedFetch(`${this.activeUrl}/api/scan`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        source_type: 'local',
        target: workspacePath,
        use_cache: useCache,
      }),
    });
    if (!scanResp.ok) {
      throw new Error(`Analyze request failed (HTTP ${scanResp.status})`);
    }
    let rawAnalysis: unknown;
    try {
      rawAnalysis = await scanResp.json();
    } catch {
      throw new Error('Analyze response was not valid JSON.');
    }
    const analysis = rawAnalysis as Partial<AnalysisResultDTO> | null;
    if (
      !analysis ||
      typeof analysis !== 'object' ||
      typeof analysis.analysis_id !== 'string' ||
      analysis.analysis_id.trim().length === 0
    ) {
      throw new Error('Analyze response missing a valid analysis_id.');
    }

    let qualityFindings: QualityFindingDTO[] = [];
    let qualityFreshness: 'fresh' | 'unavailable' = 'unavailable';
    const qResp = await this.authorizedFetch(
      `${this.activeUrl}/api/analyses/${encodeURIComponent(analysis.analysis_id)}/findings?limit=200`
    );
    if (qResp.ok) {
      try {
        const qData = (await qResp.json()) as { items?: QualityFindingDTO[] };
        qualityFindings = Array.isArray(qData.items) ? qData.items : [];
        qualityFreshness = 'fresh';
      } catch {
        qualityFindings = [];
      }
    }

    return {
      analysis: analysis as AnalysisResultDTO,
      qualityFindings,
      qualityFreshness,
    };
  }

  /**
   * Analyzes an explicit repodna-workspace.yml manifest via the connected loopback backend.
   * Never auto-enrolls VS Code multi-root folders without explicit user manifest configuration.
   */
  public async analyzeWorkspaceManifest(
    manifestPath: string,
    useIncrementalCache = true
  ): Promise<Record<string, unknown>> {
    if (!this.activeUrl) {
      throw new Error('RepoDNA backend is not connected.');
    }
    const resp = await this.authorizedFetch(`${this.activeUrl}/api/workspaces/analyze`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        manifest_path: manifestPath,
        use_incremental_cache: useIncrementalCache,
      }),
    });
    if (!resp.ok) {
      throw new Error(`Workspace analysis failed with HTTP ${resp.status}`);
    }
    return (await resp.json()) as Record<string, unknown>;
  }

  /**
   * Computes bounded cross-repository change impact for a changed repository alias.
   */
  public async computeWorkspaceImpact(
    manifestPath: string,
    changedAlias: string
  ): Promise<Record<string, unknown>> {
    if (!this.activeUrl) {
      throw new Error('RepoDNA backend is not connected.');
    }
    const resp = await this.authorizedFetch(`${this.activeUrl}/api/workspaces/impact`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        manifest_path: manifestPath,
        changed_alias: changedAlias,
      }),
    });
    if (!resp.ok) {
      throw new Error(`Workspace impact failed with HTTP ${resp.status}`);
    }
    return (await resp.json()) as Record<string, unknown>;
  }
}

/**
 * Verifies a candidate evidence file path is strictly contained within one of the
 * explicitly authorized repository roots (prevents cross-root leakage in multi-root VS Code).
 */
export function isPathWithinAuthorizedRoots(
  authorizedRoots: string[],
  candidateFilePath: string
): boolean {
  const resolvedCandidate = path.resolve(candidateFilePath);
  return authorizedRoots.some((root) => {
    const resolvedRoot = path.resolve(root);
    const rel = path.relative(resolvedRoot, resolvedCandidate);
    return rel !== '' && !rel.startsWith('..') && !path.isAbsolute(rel);
  });
}
