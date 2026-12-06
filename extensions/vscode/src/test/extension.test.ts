import * as http from 'node:http';
import * as path from 'node:path';
import { describe, expect, it } from 'vitest';
import {
  BackendManager,
  isLoopbackUrl,
  isPathWithinAuthorizedRoots,
  redactLogLine,
  verifyBackendHandshake,
} from '../backend';
import { mapFindingSeverity, resolveSafeWorkspacePath } from '../diagnostics';
import { toSafeUtf16Range, utf8ByteOffsetToUtf16Column } from '../unicodeRange';
import { buildArchitectureWebviewHtml, escapeHtml, generateNonce } from '../webview';

describe('VS Code Extension — Unicode Source Range Conversion', () => {
  it('converts UTF-8 byte offsets accurately across Turkish multibyte chars, emoji surrogate pairs, and CRLF', () => {
    // 'ğ' = 2 bytes in UTF-8, 1 UTF-16 code unit; '🚀' = 4 bytes in UTF-8, 2 UTF-16 code units
    const line = 'def çağrı_🚀_test():\r';
    // 'def ' (4 bytes) + 'ç' (2) + 'a' (1) + 'ğ' (2) + 'r' (1) + 'ı' (2) + '_' (1) = 13 bytes -> 10 UTF-16 units
    expect(utf8ByteOffsetToUtf16Column(line, 13)).toBe(10);
    // After '🚀' (+4 bytes = 17 bytes) -> 10 + 2 UTF-16 units = 12
    expect(utf8ByteOffsetToUtf16Column(line, 17)).toBe(12);

    const r = toSafeUtf16Range(`line1\r\n${line}\r\nline3`, 2, 2, 4, 17);
    expect(r).toEqual({ startLine: 1, startCharacter: 4, endLine: 1, endCharacter: 12 });
  });
});

describe('VS Code Extension — Security, Workspace Trust, and Port Impersonation', () => {
  it('blocks non-loopback URLs and redacts secrets from backend logs', () => {
    expect(isLoopbackUrl('http://127.0.0.1:8000')).toBe(true);
    expect(isLoopbackUrl('http://localhost:8000')).toBe(true);
    expect(isLoopbackUrl('http://0.0.0.0:8000')).toBe(false);
    expect(isLoopbackUrl('https://evil.example.com')).toBe(false);
    expect(redactLogLine('token=ghp_1234567890abcdefghijklmnopqrstuv')).not.toContain('ghp_12345');
  });

  it('refuses to start backend in Restricted Mode (Untrusted Workspace)', async () => {
    const mgr = new BackendManager(() => {});
    await expect(
      mgr.ensureConnected({
        isWorkspaceTrusted: false,
        configuredBackendUrl: '',
        configuredPythonPath: '',
        autoStartBackend: true,
      })
    ).rejects.toThrow(/Restricted Mode/i);
    expect(mgr.isOwnedProcessRunning()).toBe(false);
  });

  it('rejects port impersonation from a non-RepoDNA HTTP server', async () => {
    const fakeServer = http.createServer((_req, res) => {
      res.writeHead(200, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify({ service: 'impostor-service', compatible: true }));
    });
    await new Promise<void>((resolve) => fakeServer.listen(0, '127.0.0.1', resolve));
    const addr = fakeServer.address();
    const port = typeof addr === 'object' && addr ? addr.port : 0;
    try {
      await expect(verifyBackendHandshake(`http://127.0.0.1:${port}`)).rejects.toThrow(
        /Port impersonation rejected/i
      );
    } finally {
      await new Promise<void>((resolve) => fakeServer.close(() => resolve()));
    }
  });

  it('rejects path traversal and absolute paths in evidence navigation', () => {
    const root = path.resolve('/tmp/sample_workspace');
    expect(resolveSafeWorkspacePath(root, '../../etc/passwd')).toBeNull();
    expect(resolveSafeWorkspacePath(root, '/etc/passwd')).toBeNull();
    expect(resolveSafeWorkspacePath(root, 'C:\\Windows\\System32\\cmd.exe')).toBeNull();
    expect(resolveSafeWorkspacePath(root, 'src/auth.py')).toBe(path.resolve(root, 'src/auth.py'));
  });

  it('maps diagnostic severities honestly (unused=Hint, security=Warning)', () => {
    const FakeSeverity = { Error: 0, Warning: 1, Information: 2, Hint: 3 } as never;
    expect(mapFindingSeverity('unused_code', 'warning', FakeSeverity)).toBe(3);
    expect(mapFindingSeverity('security_signal', 'critical', FakeSeverity)).toBe(1);
    expect(mapFindingSeverity('duplicates', 'warning', FakeSeverity)).toBe(2);
    expect(mapFindingSeverity('architecture', 'critical', FakeSeverity)).toBe(0);
  });
});

describe('VS Code Extension — Webview CSP & XSS Defense', () => {
  it('enforces nonce CSP and escapes malicious repo names and module IDs', () => {
    const nonce = generateNonce();
    expect(nonce.length).toBe(32);
    expect(escapeHtml('<script>alert(1)</script>')).not.toContain('<script>');

    const html = buildArchitectureWebviewHtml('vscode-webview://test', nonce, {
      analysis_id: 'a1',
      repo_name: 'evil</title><script>alert(1)</script>',
      total_files: 1,
      total_lines_code: 10,
      files: [
        {
          id: 'src/</script><img src=x onerror=alert(1)>.py',
          language: 'Python',
          lines_code: 10,
          fan_in: 0,
          fan_out: 0,
          instability: 0,
          is_hub: false,
          in_cycle: false,
          imports_internal: [],
          imported_by: [],
        },
      ],
      cycles: [],
      health_report: { overall_score: 100, grade: 'A', confidence: 'high', findings: [] },
    });

    expect(html).toContain(`script-src 'nonce-${nonce}'`);
    expect(html).not.toContain('unsafe-eval');
    expect(html).not.toContain('evil</title><script>');
    expect(html).not.toContain('src/</script><img');
  });
});

describe('VS Code Extension — Multi-Repository & Host Lifecycle Verification', () => {
  it('enforces strict multi-root evidence isolation across authorized repository roots', () => {
    const rootA = path.resolve('/tmp/ws/repo_a');
    const rootB = path.resolve('/tmp/ws/repo_b');
    const unauthorizedRoot = path.resolve('/tmp/ws/secret_repo');

    expect(isPathWithinAuthorizedRoots([rootA, rootB], path.join(rootA, 'src/api.py'))).toBe(true);
    expect(isPathWithinAuthorizedRoots([rootA, rootB], path.join(rootB, 'src/client.ts'))).toBe(true);
    expect(
      isPathWithinAuthorizedRoots([rootA, rootB], path.join(unauthorizedRoot, 'credentials.env'))
    ).toBe(false);
    expect(
      isPathWithinAuthorizedRoots([rootA], path.join(rootA, '..', 'repo_b', 'src/client.ts'))
    ).toBe(false);
  });

  it('verifies end-to-end backend handshake, workspace analysis, impact, and clean disposal', async () => {
    const server = http.createServer((req, res) => {
      if (req.url?.startsWith('/api/ecosystem/handshake')) {
        res.writeHead(200, { 'Content-Type': 'application/json' });
        res.end(
          JSON.stringify({
            service: 'repodna-backend',
            product_version: '0.13.0',
            protocol_version: '1.0',
            min_protocol_version: '1.0',
            compatible: true,
            compatibility_message: 'Compatible',
            read_only: true,
            local_first: true,
            zero_execution: true,
            mcp_tool_count: 47,
            plugin_schema_version: '1.0',
            capabilities: { multi_repository_workspace: true },
          })
        );
        return;
      }
      if (req.url === '/api/workspaces/analyze' && req.method === 'POST') {
        res.writeHead(200, { 'Content-Type': 'application/json' });
        res.end(
          JSON.stringify({
            workspace_id: 'ws_host_test',
            workspace_name: 'Host Integration Test',
            snapshot: { consistency_status: 'VERIFIED_VECTOR', available_count: 2 },
          })
        );
        return;
      }
      if (req.url === '/api/workspaces/impact' && req.method === 'POST') {
        res.writeHead(200, { 'Content-Type': 'application/json' });
        res.end(
          JSON.stringify({
            workspace_id: 'ws_host_test',
            changed_alias: 'provider',
            direct_impacts: [{ repository_alias: 'consumer', impact_level: 'DIRECT_VERIFIED' }],
          })
        );
        return;
      }
      res.writeHead(404);
      res.end();
    });

    await new Promise<void>((resolve) => server.listen(0, '127.0.0.1', () => resolve()));
    const addr = server.address();
    const port = typeof addr === 'object' && addr ? addr.port : 0;
    const manager = new BackendManager(() => {});
    try {
      const conn = await manager.ensureConnected({
        configuredBackendUrl: `http://127.0.0.1:${port}`,
        pythonPath: 'python',
        autoStartBackend: false,
        isWorkspaceTrusted: true,
      });
      expect(conn.handshake.mcp_tool_count).toBe(47);
      const ws = await manager.analyzeWorkspaceManifest('repodna-workspace.yml');
      expect(ws.workspace_id).toBe('ws_host_test');
      const imp = await manager.computeWorkspaceImpact('repodna-workspace.yml', 'provider');
      expect(imp.changed_alias).toBe('provider');
      manager.dispose();
      expect(manager.isOwnedProcessRunning()).toBe(false);
    } finally {
      manager.dispose();
      await new Promise<void>((resolve) => server.close(() => resolve()));
    }
  });

  it('rejects HTTP redirects and unauthenticated fake backend handshakes (SEC-05 & SEC-13)', async () => {
    const crypto = await import('node:crypto');
    const expectedToken = 'test-spawned-hmac-secret-token';

    const redirectServer = http.createServer((_req, res) => {
      res.writeHead(302, { Location: 'http://169.254.169.254/latest/meta-data/' });
      res.end();
    });
    await new Promise<void>((resolve) => redirectServer.listen(0, '127.0.0.1', () => resolve()));
    const rAddr = redirectServer.address();
    const rPort = typeof rAddr === 'object' && rAddr ? rAddr.port : 0;

    const fakeServer = http.createServer((req, res) => {
      const urlObj = new URL(req.url ?? '/', 'http://127.0.0.1');
      const nonce = urlObj.searchParams.get('client_nonce') ?? '';
      const mode = urlObj.searchParams.get('mode') ?? 'fake';
      const proof =
        mode === 'valid'
          ? crypto.createHmac('sha256', expectedToken).update(nonce).digest('hex')
          : '0000000000000000000000000000000000000000000000000000000000000000';
      res.writeHead(200, { 'Content-Type': 'application/json' });
      res.end(
        JSON.stringify({
          service: 'repodna-backend',
          product_version: '1.0.1',
          protocol_version: '1.0',
          min_protocol_version: '1.0',
          compatible: true,
          compatibility_message: 'Compatible',
          read_only: true,
          local_first: true,
          zero_execution: true,
          mcp_tool_count: 47,
          auth_required: true,
          instance_proof: proof,
          capabilities: {},
        })
      );
    });
    await new Promise<void>((resolve) => fakeServer.listen(0, '127.0.0.1', () => resolve()));
    const fAddr = fakeServer.address();
    const fPort = typeof fAddr === 'object' && fAddr ? fAddr.port : 0;

    try {
      const { verifyBackendHandshake } = await import('../backend');
      // SEC-13: Redirect to non-loopback metadata IP must be rejected
      await expect(verifyBackendHandshake(`http://127.0.0.1:${rPort}`, 2000)).rejects.toThrow();
      // SEC-05: Fake backend returning wrong instance_proof must be rejected when expectedToken is given
      await expect(
        verifyBackendHandshake(`http://127.0.0.1:${fPort}`, 2000, expectedToken)
      ).rejects.toThrow(/instance authentication proof mismatch/i);
    } finally {
      await new Promise<void>((resolve) => redirectServer.close(() => resolve()));
      await new Promise<void>((resolve) => fakeServer.close(() => resolve()));
    }
  });

  it('calls POST /api/scan with exact payload, parses analysis_id, fetches findings, and rejects 404/500/malformed/incomplete responses', async () => {
    const http = await import('node:http');
    const { BackendManager } = await import('../backend');

    let scanMode: 'ok' | '404' | '500' | 'malformed' | 'missing_id' = 'ok';
    const seenRequests: Array<{ method: string; url: string; body?: string }> = [];

    const server = http.createServer((req, res) => {
      const chunks: Buffer[] = [];
      req.on('data', (c: Buffer) => chunks.push(c));
      req.on('end', () => {
        const body = Buffer.concat(chunks).toString('utf8');
        seenRequests.push({ method: req.method ?? '', url: req.url ?? '', body });

        if (req.url?.startsWith('/api/ecosystem/handshake')) {
          res.writeHead(200, { 'Content-Type': 'application/json' });
          res.end(
            JSON.stringify({
              service: 'repodna-backend',
              product_version: '1.0.2',
              protocol_version: '1.0',
              min_protocol_version: '1.0',
              compatible: true,
              compatibility_message: 'Compatible',
              read_only: true,
              local_first: true,
              zero_execution: true,
              mcp_tool_count: 47,
              capabilities: {},
            })
          );
          return;
        }
        if (req.url === '/api/scan' && req.method === 'POST') {
          if (scanMode === '404') {
            res.writeHead(404, { 'Content-Type': 'application/json' });
            res.end(JSON.stringify({ detail: 'Not Found' }));
            return;
          }
          if (scanMode === '500') {
            res.writeHead(500, { 'Content-Type': 'application/json' });
            res.end(JSON.stringify({ detail: 'Internal Server Error' }));
            return;
          }
          if (scanMode === 'malformed') {
            res.writeHead(200, { 'Content-Type': 'application/json' });
            res.end('{not-valid-json');
            return;
          }
          if (scanMode === 'missing_id') {
            res.writeHead(200, { 'Content-Type': 'application/json' });
            res.end(JSON.stringify({ repo_name: 'demo', files: [] }));
            return;
          }
          res.writeHead(200, { 'Content-Type': 'application/json' });
          res.end(
            JSON.stringify({
              analysis_id: 'an_scan_verified_102',
              repo_name: 'demo-repo',
              total_files: 3,
              total_lines_code: 42,
              files: [],
              edges: [],
              cycles: [],
              health_report: {
                overall_score: 92.5,
                grade: 'A',
                status: 'evaluated',
                confidence: 'high',
                rules: [],
              },
            })
          );
          return;
        }
        if (req.url === '/api/analyses/an_scan_verified_102/findings?limit=200' && req.method === 'GET') {
          res.writeHead(200, { 'Content-Type': 'application/json' });
          res.end(
            JSON.stringify({
              items: [
                {
                  finding_id: 'f1',
                  rule_id: 'QUAL-001',
                  severity: 'warning',
                  title: 'High complexity',
                  file_path: 'app.py',
                  line_start: 1,
                  line_end: 5,
                  message: 'Complexity threshold exceeded',
                },
              ],
            })
          );
          return;
        }
        res.writeHead(404, { 'Content-Type': 'application/json' });
        res.end(JSON.stringify({ detail: 'Not Found' }));
      });
    });

    await new Promise<void>((resolve) => server.listen(0, '127.0.0.1', () => resolve()));
    const addr = server.address();
    const port = typeof addr === 'object' && addr ? addr.port : 0;
    const manager = new BackendManager(() => {});

    try {
      await manager.ensureConnected({
        configuredBackendUrl: `http://127.0.0.1:${port}`,
        pythonPath: 'python',
        autoStartBackend: false,
        isWorkspaceTrusted: true,
      });

      // 1. Happy path: POST /api/scan + exact payload + analysis_id + findings
      const okRes = await manager.executeWorkspaceScan('/tmp/demo-repo', true);
      expect(okRes.analysis.analysis_id).toBe('an_scan_verified_102');
      expect(okRes.qualityFindings).toHaveLength(1);
      expect(okRes.qualityFreshness).toBe('fresh');

      const scanCall = seenRequests.find((r) => r.url === '/api/scan');
      expect(scanCall?.method).toBe('POST');
      expect(JSON.parse(scanCall?.body ?? '{}')).toEqual({
        source_type: 'local',
        target: '/tmp/demo-repo',
        use_cache: true,
      });
      // Ensure legacy broken /api/analyze endpoint is never called
      expect(seenRequests.some((r) => r.url.includes('/api/analyze'))).toBe(false);

      // 2. HTTP 404 error
      scanMode = '404';
      await expect(manager.executeWorkspaceScan('/tmp/demo-repo')).rejects.toThrow(/HTTP 404/);

      // 3. HTTP 500 error
      scanMode = '500';
      await expect(manager.executeWorkspaceScan('/tmp/demo-repo')).rejects.toThrow(/HTTP 500/);

      // 4. Malformed JSON response
      scanMode = 'malformed';
      await expect(manager.executeWorkspaceScan('/tmp/demo-repo')).rejects.toThrow(/not valid JSON/i);

      // 5. Incomplete response missing analysis_id
      scanMode = 'missing_id';
      await expect(manager.executeWorkspaceScan('/tmp/demo-repo')).rejects.toThrow(/missing a valid analysis_id/i);
    } finally {
      manager.dispose();
      await new Promise<void>((resolve) => server.close(() => resolve()));
    }
  });
});
