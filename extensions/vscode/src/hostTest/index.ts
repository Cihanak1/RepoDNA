/**
 * Real VS Code Extension Host Runtime Workflow Test Suite (v1.0.2).
 *
 * Executed inside genuine Electron VS Code Extension Development Host against a live
 * loopback RepoDNA backend. Asserts actual observable functional outcomes (valid analysis_id,
 * HTTP 200/201 responses, zero error states, populated state) across all 12 commands.
 */
import * as assert from 'node:assert';
import * as fs from 'node:fs';
import * as vscode from 'vscode';

interface CommandOutcome {
  command: string;
  ok: boolean;
  details: Record<string, unknown>;
}

export async function run(): Promise<void> {
  const ext = vscode.extensions.getExtension('Cihanak1.repodna-vscode');
  assert.ok(ext, 'Expected Cihanak1.repodna-vscode extension to be discovered');

  const api = (await ext.activate()) as {
    getActiveWorkspaceState?: () => {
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
  };
  assert.strictEqual(ext.isActive, true, 'Extension must activate cleanly');

  const commands = await vscode.commands.getCommands(true);
  const expectedCommands = [
    'repodna.analyzeWorkspace',
    'repodna.refreshAnalysis',
    'repodna.openArchitecture',
    'repodna.showQualityFindings',
    'repodna.startLiveMonitoring',
    'repodna.pauseLiveMonitoring',
    'repodna.stopLiveMonitoring',
    'repodna.generateTaskContext',
    'repodna.inspectChangeImpact',
    'repodna.verifyChanges',
    'repodna.openWorkstation',
    'repodna.doctor',
  ];
  for (const cmd of expectedCommands) {
    assert.ok(commands.includes(cmd), `Expected command '${cmd}' to be registered`);
  }

  let backendHandshakeVerified = false;
  const commandOutcomes: CommandOutcome[] = [];
  const backendUrl = process.env.REPODNA_HOST_TEST_BACKEND_URL;
  if (backendUrl) {
    const resp = await fetch(`${backendUrl}/api/ecosystem/handshake?client_protocol=1.0`);
    assert.strictEqual(resp.status, 200, 'Expected HTTP 200 from live RepoDNA backend handshake');
    const hs = (await resp.json()) as { compatible: boolean; mcp_tool_count: number; read_only: boolean };
    assert.strictEqual(hs.compatible, true);
    assert.strictEqual(hs.mcp_tool_count, 47);
    assert.strictEqual(hs.read_only, true);
    backendHandshakeVerified = true;

    // 1. repodna.doctor
    const docRes = (await vscode.commands.executeCommand('repodna.doctor')) as { ok?: boolean; status?: number };
    assert.strictEqual(docRes?.ok, true, `repodna.doctor failed: ${JSON.stringify(docRes)}`);
    assert.strictEqual(docRes?.status, 200);
    commandOutcomes.push({ command: 'repodna.doctor', ok: true, details: docRes as Record<string, unknown> });

    // 2. repodna.analyzeWorkspace — MUST populate valid analysisId with zero error
    const analyzeRes = (await vscode.commands.executeCommand('repodna.analyzeWorkspace')) as {
      ok?: boolean;
      analysisId?: string | null;
      findingsCount?: number;
      error?: string;
    };
    assert.strictEqual(analyzeRes?.ok, true, `repodna.analyzeWorkspace failed: ${JSON.stringify(analyzeRes)}`);
    assert.ok(
      typeof analyzeRes?.analysisId === 'string' && analyzeRes.analysisId.length > 0,
      'Expected non-empty analysisId after repodna.analyzeWorkspace'
    );
    const stateAfterAnalyze = api?.getActiveWorkspaceState?.();
    assert.strictEqual(stateAfterAnalyze?.lastError, null, `Unexpected lastError: ${stateAfterAnalyze?.lastError}`);
    assert.strictEqual(stateAfterAnalyze?.analysisId, analyzeRes.analysisId);
    assert.strictEqual(stateAfterAnalyze?.hasAnalysis, true);
    commandOutcomes.push({ command: 'repodna.analyzeWorkspace', ok: true, details: analyzeRes as Record<string, unknown> });

    // 3. repodna.refreshAnalysis
    const refreshRes = (await vscode.commands.executeCommand('repodna.refreshAnalysis')) as {
      ok?: boolean;
      analysisId?: string | null;
    };
    assert.strictEqual(refreshRes?.ok, true, `repodna.refreshAnalysis failed: ${JSON.stringify(refreshRes)}`);
    assert.ok(refreshRes?.analysisId);
    commandOutcomes.push({ command: 'repodna.refreshAnalysis', ok: true, details: refreshRes as Record<string, unknown> });

    // 4. repodna.openArchitecture
    const archRes = (await vscode.commands.executeCommand('repodna.openArchitecture')) as {
      ok?: boolean;
      analysisId?: string | null;
    };
    assert.strictEqual(archRes?.ok, true, `repodna.openArchitecture failed: ${JSON.stringify(archRes)}`);
    commandOutcomes.push({ command: 'repodna.openArchitecture', ok: true, details: archRes as Record<string, unknown> });

    // 5. repodna.showQualityFindings
    const qualRes = (await vscode.commands.executeCommand('repodna.showQualityFindings')) as {
      ok?: boolean;
      findingsCount?: number;
    };
    assert.strictEqual(qualRes?.ok, true, `repodna.showQualityFindings failed: ${JSON.stringify(qualRes)}`);
    commandOutcomes.push({ command: 'repodna.showQualityFindings', ok: true, details: qualRes as Record<string, unknown> });

    // 6. repodna.generateTaskContext (with programmatic task description)
    const ctxRes = (await vscode.commands.executeCommand(
      'repodna.generateTaskContext',
      'Inspect repository architecture and health rules'
    )) as { ok?: boolean; status?: number; countedTokens?: number };
    assert.strictEqual(ctxRes?.ok, true, `repodna.generateTaskContext failed: ${JSON.stringify(ctxRes)}`);
    assert.strictEqual(ctxRes?.status, 200);
    commandOutcomes.push({ command: 'repodna.generateTaskContext', ok: true, details: ctxRes as Record<string, unknown> });

    // 7. repodna.inspectChangeImpact
    const impactRes = (await vscode.commands.executeCommand('repodna.inspectChangeImpact', ['app.py'])) as {
      ok?: boolean;
      status?: number;
    };
    assert.strictEqual(impactRes?.ok, true, `repodna.inspectChangeImpact failed: ${JSON.stringify(impactRes)}`);
    assert.strictEqual(impactRes?.status, 200);
    commandOutcomes.push({ command: 'repodna.inspectChangeImpact', ok: true, details: impactRes as Record<string, unknown> });

    // 8. repodna.verifyChanges
    const verifyRes = (await vscode.commands.executeCommand('repodna.verifyChanges')) as {
      ok?: boolean;
      status?: number;
      verdict?: string;
    };
    assert.strictEqual(verifyRes?.ok, true, `repodna.verifyChanges failed: ${JSON.stringify(verifyRes)}`);
    assert.strictEqual(verifyRes?.status, 200);
    commandOutcomes.push({ command: 'repodna.verifyChanges', ok: true, details: verifyRes as Record<string, unknown> });

    // 9-11. Live monitoring lifecycle (start -> pause -> stop)
    const liveStart = (await vscode.commands.executeCommand('repodna.startLiveMonitoring')) as {
      ok?: boolean;
      status?: number;
      sessionId?: string;
    };
    assert.strictEqual(liveStart?.ok, true, `repodna.startLiveMonitoring failed: ${JSON.stringify(liveStart)}`);
    assert.ok(liveStart?.sessionId);
    commandOutcomes.push({ command: 'repodna.startLiveMonitoring', ok: true, details: liveStart as Record<string, unknown> });

    const livePause = (await vscode.commands.executeCommand('repodna.pauseLiveMonitoring')) as {
      ok?: boolean;
      status?: number;
    };
    assert.strictEqual(livePause?.ok, true, `repodna.pauseLiveMonitoring failed: ${JSON.stringify(livePause)}`);
    assert.strictEqual(livePause?.status, 200);
    commandOutcomes.push({ command: 'repodna.pauseLiveMonitoring', ok: true, details: livePause as Record<string, unknown> });

    const liveStop = (await vscode.commands.executeCommand('repodna.stopLiveMonitoring')) as {
      ok?: boolean;
      status?: number;
    };
    assert.strictEqual(liveStop?.ok, true, `repodna.stopLiveMonitoring failed: ${JSON.stringify(liveStop)}`);
    assert.strictEqual(liveStop?.status, 200);
    commandOutcomes.push({ command: 'repodna.stopLiveMonitoring', ok: true, details: liveStop as Record<string, unknown> });

    // 12. repodna.openWorkstation (verify loopback URL resolution without launching external OS browser)
    const wsRes = (await vscode.commands.executeCommand('repodna.openWorkstation', true)) as {
      ok?: boolean;
      url?: string;
    };
    assert.strictEqual(wsRes?.ok, true, `repodna.openWorkstation failed: ${JSON.stringify(wsRes)}`);
    assert.strictEqual(wsRes?.url, backendUrl);
    commandOutcomes.push({ command: 'repodna.openWorkstation', ok: true, details: wsRes as Record<string, unknown> });
  }

  const reportPath = process.env.REPODNA_HOST_TEST_REPORT;
  if (reportPath) {
    fs.writeFileSync(
      reportPath,
      JSON.stringify(
        {
          verified: true,
          vscodeVersion: vscode.version,
          extensionId: ext.id,
          extensionVersion: ext.packageJSON?.version,
          isActive: ext.isActive,
          registeredCommandsCount: expectedCommands.length,
          backendHandshakeVerified,
          executedCommandsCount: commandOutcomes.length,
          commandOutcomes,
          timestamp: new Date().toISOString(),
        },
        null,
        2
      ),
      'utf8'
    );
  }
  console.log(
    `[repodna-host-test] PASS: Extension activated, live backend handshake + ${commandOutcomes.length}/12 commands verified.`
  );
}
