import * as http from 'node:http';
import * as path from 'node:path';
import { describe, expect, it } from 'vitest';
import {
  BackendManager,
  isLoopbackUrl,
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
