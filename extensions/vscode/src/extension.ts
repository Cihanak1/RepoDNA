import * as vscode from 'vscode';
import { BackendManager } from './backend';
import { RepoDNADiagnosticsManager, resolveSafeWorkspacePath } from './diagnostics';
import {
  AgentContextPackDTO,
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

export function activate(context: vscode.ExtensionContext): {
  getActiveWorkspaceState: () => {
    folderPath: string;
    analysisId: string | null;
    hasAnalysis: boolean;
    findingsCount: number;
    qualityFreshness: string;
    liveSessionId: string | null;
    liveFreshness: string;
    hasContextPack: boolean;
    lastError: string | null;
  } | null;
} {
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

  const runAnalysis = async (): Promise<{
    ok: boolean;
    analysisId: string | null;
    findingsCount: number;
    stale?: boolean;
    error?: string;
  }> => {
    const folder = resolveActiveWorkspaceFolder();
    if (!folder) {
      void vscode.window.showWarningMessage('RepoDNA: Open a local workspace folder first.');
      return { ok: false, analysisId: null, findingsCount: 0, error: 'No local workspace folder open.' };
    }
    const state = getOrCreateState(folder);
    state.generation += 1;
    const myGen = state.generation;

    return vscode.window.withProgress(
      {
        location: vscode.ProgressLocation.Notification,
        title: `RepoDNA: Analyzing ${folder.name}...`,
        cancellable: false,
      },
      async () => {
        try {
          views.setStatusBar('$(sync~spin) RepoDNA: Analyzing...', 'Running static repository analysis');
          await ensureBackend(folder);
          const { analysis, qualityFindings, qualityFreshness } =
            await backendManager!.executeWorkspaceScan(folder.uri.fsPath, true);
          if (myGen < state.generation) {
            return {
              ok: false,
              analysisId: state.analysisId,
              findingsCount: state.qualityFindings.length,
              stale: true,
            }; // Stale job guard
          }
          state.analysisId = analysis.analysis_id;
          state.analysis = analysis;
          state.lastError = null;
          state.qualityFindings = qualityFindings;
          state.qualityFreshness = qualityFreshness;

          diagnosticsManager?.publishFindings(
            folder.uri.fsPath,
            myGen,
            analysis,
            state.qualityFindings
          );
          views.refreshFromState(state, vscode.workspace.isTrusted);
          return {
            ok: true,
            analysisId: state.analysisId,
            findingsCount: state.qualityFindings.length,
          };
        } catch (err) {
          const message = err instanceof Error ? err.message : String(err);
          state.lastError = message;
          views.refreshFromState(state, vscode.workspace.isTrusted);
          void vscode.window.showErrorMessage(`RepoDNA: ${message}`);
          return {
            ok: false,
            analysisId: state.analysisId,
            findingsCount: state.qualityFindings.length,
            error: message,
          };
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
      if (!folder) return { ok: false, error: 'No workspace folder open.' };
      const st = getOrCreateState(folder);
      if (!st.analysis) {
        const res = await runAnalysis();
        if (!res.ok) return { ok: false, error: res.error };
      }
      if (st.analysis) {
        openArchitectureWebview(vscode, context.extensionUri, st.analysis, (fp) =>
          openSafeFile(folder, fp)
        );
        return { ok: true, analysisId: st.analysisId };
      }
      return { ok: false, error: st.lastError ?? 'No analysis available.' };
    }),
    vscode.commands.registerCommand('repodna.showQualityFindings', async () => {
      await vscode.commands.executeCommand('workbench.actions.view.problems');
      const folder = resolveActiveWorkspaceFolder();
      const st = folder ? getOrCreateState(folder) : null;
      return { ok: true, findingsCount: st?.qualityFindings.length ?? 0 };
    }),
    vscode.commands.registerCommand('repodna.startLiveMonitoring', async () => {
      const folder = resolveActiveWorkspaceFolder();
      if (!folder) return { ok: false, error: 'No workspace folder open.' };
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
        return { ok: true, status: resp.status, sessionId: st.liveSessionId, freshness: st.liveFreshness };
      } catch (err) {
        const msg = err instanceof Error ? err.message : String(err);
        void vscode.window.showErrorMessage(`RepoDNA Live: ${msg}`);
        return { ok: false, error: msg };
      }
    }),
    vscode.commands.registerCommand('repodna.pauseLiveMonitoring', async () => {
      const folder = resolveActiveWorkspaceFolder();
      if (!folder) return { ok: false, error: 'No workspace folder open.' };
      const st = getOrCreateState(folder);
      if (!st.liveSessionId || !backendManager?.url) {
        return { ok: false, error: 'No active live monitoring session.' };
      }
      const resp = await backendManager.authorizedFetch(
        `${backendManager.url}/api/live/sessions/${encodeURIComponent(st.liveSessionId)}/pause`,
        { method: 'POST' }
      );
      if (!resp.ok) {
        return { ok: false, status: resp.status, error: `Live pause failed (HTTP ${resp.status})` };
      }
      st.liveFreshness = 'paused';
      views.refreshFromState(st, vscode.workspace.isTrusted);
      return { ok: true, status: resp.status, sessionId: st.liveSessionId, freshness: st.liveFreshness };
    }),
    vscode.commands.registerCommand('repodna.stopLiveMonitoring', async () => {
      const folder = resolveActiveWorkspaceFolder();
      if (!folder) return { ok: false, error: 'No workspace folder open.' };
      const st = getOrCreateState(folder);
      if (!st.liveSessionId || !backendManager?.url || !st.liveSessionOwnedByExtension) {
        return { ok: false, error: 'No extension-owned live monitoring session.' };
      }
      const sessionId = st.liveSessionId;
      const resp = await backendManager.authorizedFetch(
        `${backendManager.url}/api/live/sessions/${encodeURIComponent(sessionId)}`,
        { method: 'DELETE' }
      );
      if (!resp.ok) {
        return { ok: false, status: resp.status, error: `Live stop failed (HTTP ${resp.status})` };
      }
      st.liveSessionId = null;
      st.liveSessionOwnedByExtension = false;
      st.liveFreshness = 'stopped';
      views.refreshFromState(st, vscode.workspace.isTrusted);
      return { ok: true, status: resp.status, sessionId, freshness: st.liveFreshness };
    }),
    vscode.commands.registerCommand('repodna.generateTaskContext', async (taskOverride?: string) => {
      const folder = resolveActiveWorkspaceFolder();
      if (!folder) return { ok: false, error: 'No workspace folder open.' };
      const st = getOrCreateState(folder);
      if (!st.analysisId) {
        const res = await runAnalysis();
        if (!res.ok) return { ok: false, error: res.error };
      }
      if (!st.analysisId || !backendManager?.url) {
        return { ok: false, error: st.lastError ?? 'No analysis available.' };
      }

      const task =
        typeof taskOverride === 'string' && taskOverride.trim().length > 0
          ? taskOverride.trim()
          : await vscode.window.showInputBox({
              prompt: 'RepoDNA: Enter engineering task description (EN / TR)',
              placeHolder: 'e.g. Investigate cache eviction or find authentication handler',
            });
      if (!task) return { ok: false, cancelled: true };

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
        return { ok: false, status: resp.status, error: `RepoDNA Context failed (HTTP ${resp.status})` };
      }
      const pack = (await resp.json()) as AgentContextPackDTO;
      st.lastContextPack = pack;
      views.refreshFromState(st, vscode.workspace.isTrusted);
      await vscode.env.clipboard.writeText(pack.rendered_markdown);
      void vscode.window.showInformationMessage(
        `RepoDNA: Context pack copied (${pack.budget.counted_tokens}/${pack.budget.requested_budget} ${pack.budget.exact_or_estimated} tokens).`
      );
      return {
        ok: true,
        status: resp.status,
        countedTokens: pack.budget.counted_tokens,
        requestedBudget: pack.budget.requested_budget,
      };
    }),
    vscode.commands.registerCommand('repodna.inspectChangeImpact', async (intendedFilesOverride?: string[]) => {
      const folder = resolveActiveWorkspaceFolder();
      if (!folder) return { ok: false, error: 'No workspace folder open.' };
      const st = getOrCreateState(folder);
      if (!st.analysisId) {
        const res = await runAnalysis();
        if (!res.ok) return { ok: false, error: res.error };
      }
      if (!st.analysisId || !backendManager?.url) {
        return { ok: false, error: st.lastError ?? 'No analysis available.' };
      }
      const activeFile = vscode.window.activeTextEditor?.document.uri.fsPath;
      const rel = activeFile ? vscode.workspace.asRelativePath(activeFile, false) : '';
      const intendedFiles =
        Array.isArray(intendedFilesOverride) && intendedFilesOverride.length > 0
          ? intendedFilesOverride
          : rel
            ? [rel]
            : [];
      const resp = await backendManager.authorizedFetch(
        `${backendManager.url}/api/analyses/${encodeURIComponent(st.analysisId)}/agent/preflight`,
        {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ intended_files: intendedFiles }),
        }
      );
      if (!resp.ok) {
        return { ok: false, status: resp.status, error: `Preflight failed (HTTP ${resp.status})` };
      }
      const plan = (await resp.json()) as { directly_affected_modules?: string[]; hypothetical_risks?: unknown[] };
      void vscode.window.showInformationMessage(
        `RepoDNA Preflight: ${(plan.directly_affected_modules ?? []).length} direct dependents, ${(plan.hypothetical_risks ?? []).length} hypothetical risks.`
      );
      return {
        ok: true,
        status: resp.status,
        directDependents: (plan.directly_affected_modules ?? []).length,
        hypotheticalRisks: (plan.hypothetical_risks ?? []).length,
      };
    }),
    vscode.commands.registerCommand('repodna.verifyChanges', async () => {
      const folder = resolveActiveWorkspaceFolder();
      if (!folder) return { ok: false, error: 'No workspace folder open.' };
      const st = getOrCreateState(folder);
      if (!st.analysisId) {
        const res = await runAnalysis();
        if (!res.ok) return { ok: false, error: res.error };
      }
      if (!st.analysisId || !backendManager?.url) {
        return { ok: false, error: st.lastError ?? 'No analysis available.' };
      }
      const resp = await backendManager.authorizedFetch(
        `${backendManager.url}/api/analyses/${encodeURIComponent(st.analysisId)}/agent/postflight`,
        {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({}),
        }
      );
      if (!resp.ok) {
        return { ok: false, status: resp.status, error: `Postflight failed (HTTP ${resp.status})` };
      }
      const res = (await resp.json()) as { verdict?: string };
      void vscode.window.showInformationMessage(
        `RepoDNA Static Postflight Verdict: ${res.verdict ?? 'INCONCLUSIVE'} (static checks only; run project tests separately).`
      );
      return { ok: true, status: resp.status, verdict: res.verdict ?? 'INCONCLUSIVE' };
    }),
    vscode.commands.registerCommand('repodna.openWorkstation', async (skipExternalOpen?: boolean) => {
      const folder = resolveActiveWorkspaceFolder();
      if (!folder) return { ok: false, error: 'No workspace folder open.' };
      const { url } = await ensureBackend(folder);
      if (!skipExternalOpen) {
        await vscode.env.openExternal(vscode.Uri.parse(url));
      }
      return { ok: true, url };
    }),
    vscode.commands.registerCommand('repodna.doctor', async () => {
      const folder = resolveActiveWorkspaceFolder();
      if (!folder) return { ok: false, error: 'No workspace folder open.' };
      try {
        const { url } = await ensureBackend(folder);
        const resp = await backendManager!.authorizedFetch(`${url}/api/ecosystem/doctor`);
        const text = await resp.text();
        output.appendLine('=== RepoDNA Doctor ===');
        output.appendLine(text);
        output.show(true);
        return { ok: resp.ok, status: resp.status };
      } catch (err) {
        const msg = err instanceof Error ? err.message : String(err);
        output.appendLine(`RepoDNA Doctor error: ${msg}`);
        output.show(true);
        return { ok: false, error: msg };
      }
    })
  );

  return {
    getActiveWorkspaceState: () => {
      const folder = resolveActiveWorkspaceFolder();
      if (!folder) return null;
      const st = getOrCreateState(folder);
      return {
        folderPath: st.folderPath,
        analysisId: st.analysisId,
        hasAnalysis: Boolean(st.analysis),
        findingsCount: st.qualityFindings.length,
        qualityFreshness: st.qualityFreshness,
        liveSessionId: st.liveSessionId,
        liveFreshness: st.liveFreshness,
        hasContextPack: Boolean(st.lastContextPack),
        lastError: st.lastError,
      };
    },
  };
}

export function deactivate(): void {
  // Cleanly stop only extension-owned backend child process
  backendManager?.dispose();
  diagnosticsManager?.dispose();
  workspaceStates.clear();
}
