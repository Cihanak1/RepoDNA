import * as crypto from 'node:crypto';
import type * as vscode from 'vscode';
import { AnalysisResultDTO } from './types';

export function escapeHtml(raw: string): string {
  return String(raw)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

export function generateNonce(): string {
  return crypto.randomBytes(16).toString('hex');
}

export function buildArchitectureWebviewHtml(
  cspSource: string,
  nonce: string,
  analysis: AnalysisResultDTO
): string {
  const safeRepo = escapeHtml(analysis.repo_name);
  const score =
    analysis.health_report.overall_score !== null
      ? `${analysis.health_report.overall_score.toFixed(1)} (${escapeHtml(analysis.health_report.grade)})`
      : 'N/A';

  // Safe JSON serialization escaping '<' to prevent closing </script> injection
  const graphDataJson = JSON.stringify({
    nodes: analysis.files.slice(0, 120).map((f) => ({
      id: f.id,
      language: f.language,
      lines: f.lines_code,
      fanIn: f.fan_in,
      fanOut: f.fan_out,
      isHub: f.is_hub,
      inCycle: f.in_cycle,
      imports: f.imports_internal.slice(0, 10),
    })),
    cycles: analysis.cycles.slice(0, 20),
  }).replace(/</g, '\\u003c');

  return `<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src ${cspSource} 'nonce-${nonce}'; script-src 'nonce-${nonce}';" />
  <title>RepoDNA Architecture — ${safeRepo}</title>
  <style nonce="${nonce}">
    body {
      font-family: var(--vscode-font-family);
      color: var(--vscode-editor-foreground);
      background: var(--vscode-editor-background);
      margin: 0;
      padding: 16px;
    }
    .header {
      display: flex;
      justify-content: space-between;
      align-items: center;
      border-bottom: 1px solid var(--vscode-panel-border);
      padding-bottom: 10px;
      margin-bottom: 12px;
    }
    .badge {
      padding: 2px 8px;
      border-radius: 4px;
      background: var(--vscode-badge-background);
      color: var(--vscode-badge-foreground);
      font-size: 12px;
    }
    #search {
      width: 100%;
      max-width: 360px;
      padding: 6px 10px;
      margin-bottom: 12px;
      background: var(--vscode-input-background);
      color: var(--vscode-input-foreground);
      border: 1px solid var(--vscode-input-border);
    }
    .grid {
      display: grid;
      grid-template-columns: repeat(auto-fill, minmax(260px, 1fr));
      gap: 10px;
    }
    .card {
      border: 1px solid var(--vscode-panel-border);
      border-radius: 6px;
      padding: 10px;
      background: var(--vscode-sideBar-background);
      cursor: pointer;
    }
    .card.cycle { border-color: var(--vscode-editorError-foreground); }
    .card.hub { border-color: var(--vscode-editorWarning-foreground); }
    .meta { font-size: 12px; opacity: 0.8; margin-top: 4px; }
  </style>
</head>
<body>
  <div class="header">
    <div>
      <strong>RepoDNA Architecture</strong> — ${safeRepo}
      <div class="meta">Files: ${analysis.total_files} · Cycles: ${analysis.cycles.length}</div>
    </div>
    <span class="badge">Health: ${score}</span>
  </div>
  <input id="search" type="search" placeholder="Filter modules..." aria-label="Filter modules" />
  <div id="nodes" class="grid" role="list"></div>
  <script nonce="${nonce}">
    (function() {
      const vscode = acquireVsCodeApi();
      const data = ${graphDataJson};
      const container = document.getElementById('nodes');
      const search = document.getElementById('search');

      function render(filter) {
        container.textContent = '';
        const q = (filter || '').toLowerCase();
        for (const n of data.nodes) {
          if (q && !n.id.toLowerCase().includes(q)) continue;
          const card = document.createElement('div');
          card.className = 'card' + (n.inCycle ? ' cycle' : (n.isHub ? ' hub' : ''));
          card.setAttribute('role', 'listitem');
          card.tabIndex = 0;

          const title = document.createElement('div');
          title.textContent = n.id;
          card.appendChild(title);

          const meta = document.createElement('div');
          meta.className = 'meta';
          meta.textContent = n.language + ' · ' + n.lines + ' LOC · In:' + n.fanIn + ' Out:' + n.fanOut;
          card.appendChild(meta);

          const openFn = () => vscode.postMessage({ type: 'openFile', filePath: n.id });
          card.addEventListener('click', openFn);
          card.addEventListener('keydown', (e) => { if (e.key === 'Enter') openFn(); });
          container.appendChild(card);
        }
      }

      search.addEventListener('input', () => render(search.value));
      render('');
    })();
  </script>
</body>
</html>`;
}

export function openArchitectureWebview(
  vscodeApi: typeof vscode,
  extensionUri: vscode.Uri,
  analysis: AnalysisResultDTO,
  onOpenSafeFile: (filePath: string) => void
): vscode.WebviewPanel {
  const panel = vscodeApi.window.createWebviewPanel(
    'repodnaArchitecture',
    `RepoDNA: ${analysis.repo_name}`,
    vscodeApi.ViewColumn.One,
    {
      enableScripts: true,
      localResourceRoots: [extensionUri],
    }
  );
  const nonce = generateNonce();
  panel.webview.html = buildArchitectureWebviewHtml(panel.webview.cspSource, nonce, analysis);

  // Strict typed message validation (never executes arbitrary commands)
  panel.webview.onDidReceiveMessage((msg: unknown) => {
    if (!msg || typeof msg !== 'object') {
      return;
    }
    const typed = msg as { type?: unknown; filePath?: unknown };
    if (typed.type === 'openFile' && typeof typed.filePath === 'string' && typed.filePath.length <= 500) {
      onOpenSafeFile(typed.filePath);
    }
  });
  return panel;
}
