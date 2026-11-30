import * as fs from 'node:fs';
import * as path from 'node:path';
import type * as vscode from 'vscode';
import { AnalysisResultDTO, QualityFindingDTO } from './types';
import { toSafeUtf16Range } from './unicodeRange';

/**
 * Resolves a repository-relative path safely inside `workspaceRoot`.
 * Returns null if the path escapes the workspace boundary or contains traversal.
 */
export function resolveSafeWorkspacePath(workspaceRoot: string, relativePath: string): string | null {
  const cleaned = relativePath.replace(/\\/g, '/').trim();
  if (!cleaned || cleaned.startsWith('/') || /^[A-Za-z]:/.test(cleaned)) {
    return null;
  }
  if (cleaned.split('/').includes('..')) {
    return null;
  }
  const rootResolved = fs.existsSync(workspaceRoot)
    ? fs.realpathSync(workspaceRoot)
    : path.resolve(workspaceRoot);
  const fullPath = path.resolve(rootResolved, cleaned);
  const rel = path.relative(rootResolved, fullPath);
  if (rel.startsWith('..') || path.isAbsolute(rel)) {
    return null;
  }
  if (fs.existsSync(fullPath)) {
    const realFull = fs.realpathSync(fullPath);
    const realRel = path.relative(rootResolved, realFull);
    if (realRel.startsWith('..') || path.isAbsolute(realRel)) {
      return null;
    }
    return realFull;
  }
  return fullPath;
}

/**
 * Maps RepoDNA finding category + severity to honest VS Code DiagnosticSeverity:
 * - Unused candidates are ALWAYS Hint (never compiler Error).
 * - Security signals are Warning/Information (never proven confirmed vulnerability).
 * - Architecture contract violations respect severity (Error/Warning).
 */
export function mapFindingSeverity(
  category: string,
  severity: string,
  vscodeSeverity: typeof vscode.DiagnosticSeverity
): vscode.DiagnosticSeverity {
  const cat = (category || '').toLowerCase();
  const sev = (severity || '').toLowerCase();
  if (cat.includes('unused')) {
    return vscodeSeverity.Hint;
  }
  if (cat.includes('duplicate')) {
    return vscodeSeverity.Information;
  }
  if (cat.includes('security')) {
    return vscodeSeverity.Warning;
  }
  if (sev === 'critical' || sev === 'error') {
    return vscodeSeverity.Error;
  }
  if (sev === 'warning' || sev === 'high') {
    return vscodeSeverity.Warning;
  }
  return vscodeSeverity.Information;
}

export class RepoDNADiagnosticsManager {
  private readonly collection: vscode.DiagnosticCollection;
  private readonly vscodeApi: typeof vscode;
  private readonly generationByWorkspace = new Map<string, number>();

  constructor(vscodeApi: typeof vscode) {
    this.vscodeApi = vscodeApi;
    this.collection = vscodeApi.languages.createDiagnosticCollection('repodna');
  }

  public clearWorkspace(workspaceRoot: string): void {
    const rootResolved = path.resolve(workspaceRoot);
    const toDelete: vscode.Uri[] = [];
    this.collection.forEach((uri) => {
      const rel = path.relative(rootResolved, uri.fsPath);
      if (!rel.startsWith('..') && !path.isAbsolute(rel)) {
        toDelete.push(uri);
      }
    });
    for (const uri of toDelete) {
      this.collection.delete(uri);
    }
  }

  public publishFindings(
    workspaceRoot: string,
    generation: number,
    analysis: AnalysisResultDTO,
    qualityFindings: QualityFindingDTO[]
  ): number {
    const prevGen = this.generationByWorkspace.get(workspaceRoot) ?? 0;
    if (generation < prevGen) {
      // Stale job arrived late — refuse to overwrite newer diagnostics
      return 0;
    }
    this.generationByWorkspace.set(workspaceRoot, generation);
    this.clearWorkspace(workspaceRoot);

    const byFile = new Map<string, vscode.Diagnostic[]>();
    const addDiag = (relPath: string, diag: vscode.Diagnostic) => {
      const safeFull = resolveSafeWorkspacePath(workspaceRoot, relPath);
      if (!safeFull) {
        return;
      }
      const list = byFile.get(safeFull) ?? [];
      list.push(diag);
      byFile.set(safeFull, list);
    };

    // 1. Architecture findings
    for (const af of analysis.health_report.findings) {
      const sev = mapFindingSeverity('architecture', af.severity, this.vscodeApi.DiagnosticSeverity);
      for (const relPath of af.affected_files.slice(0, 10)) {
        const range = new this.vscodeApi.Range(0, 0, 0, 1);
        const diag = new this.vscodeApi.Diagnostic(
          range,
          `[${af.rule_id}] ${af.title} — ${af.remediation}`,
          sev
        );
        diag.source = 'RepoDNA Architecture';
        diag.code = af.rule_id;
        addDiag(relPath, diag);
      }
    }

    // 2. Quality findings (with Unicode UTF-16 range conversion)
    for (const qf of qualityFindings) {
      if (qf.status && qf.status.toUpperCase() === 'SUPPRESSED') {
        continue;
      }
      const safeFull = resolveSafeWorkspacePath(workspaceRoot, qf.file_path);
      if (!safeFull) {
        continue;
      }
      let docText = '';
      try {
        docText = fs.readFileSync(safeFull, 'utf8');
      } catch {
        docText = '';
      }
      const r = toSafeUtf16Range(docText, qf.line_start, qf.line_end);
      const range = new this.vscodeApi.Range(
        r.startLine,
        r.startCharacter,
        r.endLine,
        r.endCharacter
      );
      const sev = mapFindingSeverity(qf.category, qf.severity, this.vscodeApi.DiagnosticSeverity);
      const suffix = qf.category.toLowerCase().includes('security')
        ? ' (Static AST signal — verify manually)'
        : qf.category.toLowerCase().includes('unused')
          ? ' (Conservative static candidate — not proven dead code)'
          : '';
      const diag = new this.vscodeApi.Diagnostic(
        range,
        `[${qf.rule_id}] ${qf.explanation}${suffix}`,
        sev
      );
      diag.source = 'RepoDNA Quality';
      diag.code = qf.rule_id;
      addDiag(qf.file_path, diag);
    }

    let publishedCount = 0;
    for (const [fullPath, diags] of byFile.entries()) {
      this.collection.set(this.vscodeApi.Uri.file(fullPath), diags);
      publishedCount += diags.length;
    }
    return publishedCount;
  }

  public dispose(): void {
    this.collection.clear();
    this.collection.dispose();
  }
}
