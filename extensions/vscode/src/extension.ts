import * as vscode from 'vscode';
import { BackendManager } from './backend';
import { RepoDNADiagnosticsManager, resolveSafeWorkspacePath } from './diagnostics';
import {
  AgentContextPackDTO,
  AnalysisResultDTO,
  QualityFindingDTO,
  WorkspaceState,
} from './types';
import { RepoDNAViewsController } from './views';
import { openArchitectureWebview } from './webview';

let backendManager: BackendManager | null = null;
let diagnosticsManager: RepoDNADiagnosticsManager | null = null;
const workspaceStates = new Map<string, WorkspaceState>();

function resolveActiveWorkspaceFolder(): vscode.WorkspaceFolder | undefined {
  const activeUri = vscode.window.activeTextEditor?.document.uri;
  if (activeUri) {
    const folder = vscode.workspace.getWorkspaceFolder(activeUri);
    if (folder) {
      return folder;
    }
  }
  return vscode.workspace.workspaceFolders?.[0];
}

function getOrCreateState(folder: vscode.WorkspaceFolder): WorkspaceState {
  const key = folder.uri.toString();
  let st = workspaceStates.get(key);
  if (!st) {
    st = {
      folderUri: key,
      folderPath: folder.uri.fsPath,
      generation: 0,
      analysisId: null,
      analysis: null,
      qualityFindings: [],
      lastContextPack: null,
      liveSessionId: null,
      liveSessionOwnedByExtension: false,
      liveFreshness: 'idle',
      qualityFreshness: 'not_evaluated',
      lastError: null,
    };
    workspaceStates.set(key, st);
  }
  return st;
}

export function activate(context: vscode.ExtensionContext): void {
  const output = vscode.window.createOutputChannel('RepoDNA');
  context.subscriptions.push(output);

  backendManager = new BackendManager((msg) => output.appendLine(msg));
  diagnosticsManager = new RepoDNADiagnosticsManager(vscode);
  const views = new RepoDNAViewsController(vscode, context);

  context.subscriptions.push({
    dispose: () => {
      diagnosticsManager?.dispose();
      backendManager?.dispose();
    },
  });

  views.refreshFromState(null, vscode.workspace.isTrusted);

  // Re-evaluate cleanly when user grants Workspace Trust
  context.subscriptions.push(
    vscode.workspace.onDidGrantWorkspaceTrust(() => {
      output.appendLine('Workspace Trust granted; RepoDNA commands are now enabled.');
      const folder = resolveActiveWorkspaceFolder();
      views.refreshFromState(folder ? getOrCreateState(folder) : null, true);
    })
  );

  // Clear diagnostics when workspace folders are removed (multi-root isolation)
  context.subscriptions.push(
    vscode.workspace.onDidChangeWorkspaceFolders((evt) => {
      for (const removed of evt.removed) {
        diagnosticsManager?.clearWorkspace(removed.uri.fsPath);
        workspaceStates.delete(removed.uri.toString());
      }
    })
  );

  const ensureBackend = async (folder: vscode.WorkspaceFolder) => {
    const cfg = vscode.workspace.getConfiguration('repodna', folder.uri);
    if (!backendManager) {
      throw new Error('RepoDNA backend manager is not initialized');
    }
    return backendManager.ensureConnected({
      isWorkspaceTrusted: vscode.workspace.isTrusted,
      configuredBackendUrl: cfg.get<string>('backendUrl', ''),
      configuredPythonPath: cfg.get<string>('pythonPath', ''),
      autoStartBackend: cfg.get<boolean>('autoStartBackend', true),
      workspaceRoot: folder.uri.fsPath,
    });
  };

  const runAnalysis = async () => {
    const folder = resolveActiveWorkspaceFolder();
    if (!folder) {
      void vscode.window.showWarningMessage('RepoDNA: Open a local workspace folder first.');
      return;
    }
    const state = getOrCreateState(folder);
    state.generation += 1;
    const myGen = state.generation;

    await vscode.window.withProgress(
      {
        location: vscode.ProgressLocation.Notification,
        title: `RepoDNA: Analyzing ${folder.name}...`,
        cancellable: false,
      },
      async () => {
        try {
          views.setStatusBar('$(sync~spin) RepoDNA: Analyzing...', 'Running static repository analysis');
          const { url } = await ensureBackend(folder);
          const scanResp = await backendManager!.authorizedFetch(`${url}/api/analyze`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
              source_type: 'local',
              target: folder.uri.fsPath,
              use_cache: true,
            }),
          });
          if (!scanResp.ok) {
            throw new Error(`Analyze request failed (HTTP ${scanResp.status})`);
          }
          const analysis = (await scanResp.json()) as AnalysisResultDTO;
          if (myGen < state.generation) {
            return; // Stale job guard
          }
          state.analysisId = analysis.analysis_id;
          state.analysis = analysis;
          state.lastError = null;

          // Fetch paginated quality findings
          const qResp = await backendManager!.authorizedFetch(
            `${url}/api/analyses/${encodeURIComponent(analysis.analysis_id)}/findings?limit=200`
          );
          if (qResp.ok) {
            const qData = (await qResp.json()) as { items?: QualityFindingDTO[] };
            state.qualityFindings = qData.items ?? [];
            state.qualityFreshness = 'fresh';
          }

          diagnosticsManager?.publishFindings(
            folder.uri.fsPath,
            myGen,
            analysis,
            state.qualityFindings
          );
          views.refreshFromState(state, vscode.workspace.isTrusted);
        } catch (err) {
          state.lastError = err instanceof Error ? err.message : String(err);
          views.refreshFromState(state, vscode.workspace.isTrusted);
          void vscode.window.showErrorMessage(`RepoDNA: ${state.lastError}`);
        }
      }
    );
  };

  const openSafeFile = (folder: vscode.WorkspaceFolder, relPath: string) => {
    const safeFull = resolveSafeWorkspacePath(folder.uri.fsPath, relPath);
    if (!safeFull) {
      void vscode.window.showWarningMessage(`RepoDNA blocked unsafe path navigation: ${relPath}`);
      return;
    }
    void vscode.workspace.openTextDocument(vscode.Uri.file(safeFull)).then((doc) => {
      void vscode.window.showTextDocument(doc);
    });
  };

  // Register all 12 manifest commands
  context.subscriptions.push(
    vscode.commands.registerCommand('repodna.analyzeWorkspace', runAnalysis),
    vscode.commands.registerCommand('repodna.refreshAnalysis', runAnalysis),
    vscode.commands.registerCommand('repodna.openArchitecture', async () => {
      const folder = resolveActiveWorkspaceFolder();
      if (!folder) return;
      const st = getOrCreateState(folder);
      if (!st.analysis) {
        await runAnalysis();
      }
      if (st.analysis) {
        openArchitectureWebview(vscode, context.extensionUri, st.analysis, (fp) =>
          openSafeFile(folder, fp)
        );
      }
    }),
    vscode.commands.registerCommand('repodna.showQualityFindings', async () => {
      await vscode.commands.executeCommand('workbench.actions.view.problems');
    }),
    vscode.commands.registerCommand('repodna.startLiveMonitoring', async () => {
      const folder = resolveActiveWorkspaceFolder();
      if (!folder) return;
      const st = getOrCreateState(folder);
      try {
        const { url } = await ensureBackend(folder);
        const resp = await backendManager!.authorizedFetch(`${url}/api/live/sessions`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ target: folder.uri.fsPath }),
        });
        if (!resp.ok) throw new Error(`Live start failed (HTTP ${resp.status})`);
        const data = (await resp.json()) as { session_id?: string; freshness?: string };
        st.liveSessionId = data.session_id ?? null;
        st.liveSessionOwnedByExtension = true;
        st.liveFreshness = data.freshness ?? 'watching';
        views.refreshFromState(st, vscode.workspace.isTrusted);
      } catch (err) {
        void vscode.window.showErrorMessage(`RepoDNA Live: ${err instanceof Error ? err.message : String(err)}`);
      }
    }),
    vscode.commands.registerCommand('repodna.pauseLiveMonitoring', async () => {
      const folder = resolveActiveWorkspaceFolder();
      if (!folder) return;
      const st = getOrCreateState(folder);
      if (!st.liveSessionId || !backendManager?.url) return;
      await backendManager.authorizedFetch(`${backendManager.url}/api/live/sessions/${encodeURIComponent(st.liveSessionId)}/pause`, {
        method: 'POST',
      });
      st.liveFreshness = 'paused';
      views.refreshFromState(st, vscode.workspace.isTrusted);
    }),
    vscode.commands.registerCommand('repodna.stopLiveMonitoring', async () => {
      const folder = resolveActiveWorkspaceFolder();
      if (!folder) return;
      const st = getOrCreateState(folder);
      if (!st.liveSessionId || !backendManager?.url || !st.liveSessionOwnedByExtension) return;
      await backendManager.authorizedFetch(`${backendManager.url}/api/live/sessions/${encodeURIComponent(st.liveSessionId)}`, {
        method: 'DELETE',
      });
      st.liveSessionId = null;
      st.liveSessionOwnedByExtension = false;
      st.liveFreshness = 'stopped';
      views.refreshFromState(st, vscode.workspace.isTrusted);
    }),
    vscode.commands.registerCommand('repodna.generateTaskContext', async () => {
      const folder = resolveActiveWorkspaceFolder();
      if (!folder) return;
      const st = getOrCreateState(folder);
      if (!st.analysisId) await runAnalysis();
      if (!st.analysisId || !backendManager?.url) return;

      const task = await vscode.window.showInputBox({
        prompt: 'RepoDNA: Enter engineering task description (EN / TR)',
        placeHolder: 'e.g. Investigate cache eviction or find authentication handler',
      });
      if (!task) return;

      const cfg = vscode.workspace.getConfiguration('repodna', folder.uri);
      const budget = cfg.get<number>('defaultTokenBudget', 2048);
      const resp = await backendManager.authorizedFetch(
        `${backendManager.url}/api/analyses/${encodeURIComponent(st.analysisId)}/agent/context`,
        {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ task, token_budget: budget }),
        }
      );
      if (!resp.ok) {
        void vscode.window.showErrorMessage(`RepoDNA Context failed (HTTP ${resp.status})`);
        return;
      }
      const pack = (await resp.json()) as AgentContextPackDTO;
      st.lastContextPack = pack;
      views.refreshFromState(st, vscode.workspace.isTrusted);
      await vscode.env.clipboard.writeText(pack.rendered_markdown);
      void vscode.window.showInformationMessage(
        `RepoDNA: Context pack copied (${pack.budget.counted_tokens}/${pack.budget.requested_budget} ${pack.budget.exact_or_estimated} tokens).`
      );
    }),
    vscode.commands.registerCommand('repodna.inspectChangeImpact', async () => {
      const folder = resolveActiveWorkspaceFolder();
      if (!folder) return;
      const st = getOrCreateState(folder);
      if (!st.analysisId) await runAnalysis();
      if (!st.analysisId || !backendManager?.url) return;
      const activeFile = vscode.window.activeTextEditor?.document.uri.fsPath;
      const rel = activeFile ? vscode.workspace.asRelativePath(activeFile, false) : '';
      const resp = await backendManager.authorizedFetch(
        `${backendManager.url}/api/analyses/${encodeURIComponent(st.analysisId)}/agent/preflight`,
        {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ intended_files: rel ? [rel] : [] }),
        }
      );
      if (resp.ok) {
        const plan = (await resp.json()) as { directly_affected_modules?: string[]; hypothetical_risks?: unknown[] };
        void vscode.window.showInformationMessage(
          `RepoDNA Preflight: ${(plan.directly_affected_modules ?? []).length} direct dependents, ${(plan.hypothetical_risks ?? []).length} hypothetical risks.`
        );
      }
    }),
    vscode.commands.registerCommand('repodna.verifyChanges', async () => {
      const folder = resolveActiveWorkspaceFolder();
      if (!folder) return;
      const st = getOrCreateState(folder);
      if (!st.analysisId) await runAnalysis();
      if (!st.analysisId || !backendManager?.url) return;
      const resp = await backendManager.authorizedFetch(
        `${backendManager.url}/api/analyses/${encodeURIComponent(st.analysisId)}/agent/postflight`,
        {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({}),
        }
      );
      if (resp.ok) {
        const res = (await resp.json()) as { verdict?: string };
        void vscode.window.showInformationMessage(
          `RepoDNA Static Postflight Verdict: ${res.verdict ?? 'INCONCLUSIVE'} (static checks only; run project tests separately).`
        );
      }
    }),
    vscode.commands.registerCommand('repodna.openWorkstation', async () => {
      const folder = resolveActiveWorkspaceFolder();
      if (!folder) return;
      const { url } = await ensureBackend(folder);
      await vscode.env.openExternal(vscode.Uri.parse(url));
    }),
    vscode.commands.registerCommand('repodna.doctor', async () => {
      const folder = resolveActiveWorkspaceFolder();
      if (!folder) return;
      try {
        const { url } = await ensureBackend(folder);
        const resp = await backendManager!.authorizedFetch(`${url}/api/ecosystem/doctor`);
        const text = await resp.text();
        output.appendLine('=== RepoDNA Doctor ===');
        output.appendLine(text);
        output.show(true);
      } catch (err) {
        output.appendLine(`RepoDNA Doctor error: ${err instanceof Error ? err.message : String(err)}`);
        output.show(true);
      }
    })
  );
}

export function deactivate(): void {
  // Cleanly stop only extension-owned backend child process
  backendManager?.dispose();
  diagnosticsManager?.dispose();
  workspaceStates.clear();
}
