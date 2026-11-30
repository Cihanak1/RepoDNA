import type * as vscode from 'vscode';
import { WorkspaceState } from './types';

export class RepoDNATreeItem {
  constructor(
    public readonly label: string,
    public readonly description?: string,
    public readonly tooltip?: string,
    public readonly command?: vscode.Command
  ) {}
}

export class SimpleListTreeProvider implements vscode.TreeDataProvider<RepoDNATreeItem> {
  private readonly emitter: vscode.EventEmitter<RepoDNATreeItem | undefined>;
  public readonly onDidChangeTreeData: vscode.Event<RepoDNATreeItem | undefined>;
  private items: RepoDNATreeItem[] = [];

  constructor(private readonly vscodeApi: typeof vscode) {
    this.emitter = new vscodeApi.EventEmitter<RepoDNATreeItem | undefined>();
    this.onDidChangeTreeData = this.emitter.event;
  }

  public setItems(items: RepoDNATreeItem[]): void {
    this.items = items;
    this.emitter.fire(undefined);
  }

  public getTreeItem(element: RepoDNATreeItem): vscode.TreeItem {
    const ti = new this.vscodeApi.TreeItem(
      element.label,
      this.vscodeApi.TreeItemCollapsibleState.None
    );
    ti.description = element.description;
    ti.tooltip = element.tooltip ?? element.label;
    if (element.command) {
      ti.command = element.command;
    }
    return ti;
  }

  public getChildren(): RepoDNATreeItem[] {
    return this.items;
  }
}

export class RepoDNAViewsController {
  public readonly overview: SimpleListTreeProvider;
  public readonly architecture: SimpleListTreeProvider;
  public readonly quality: SimpleListTreeProvider;
  public readonly live: SimpleListTreeProvider;
  public readonly agent: SimpleListTreeProvider;
  public readonly status: SimpleListTreeProvider;
  private readonly statusBar: vscode.StatusBarItem;

  constructor(vscodeApi: typeof vscode, context: vscode.ExtensionContext) {
    this.overview = new SimpleListTreeProvider(vscodeApi);
    this.architecture = new SimpleListTreeProvider(vscodeApi);
    this.quality = new SimpleListTreeProvider(vscodeApi);
    this.live = new SimpleListTreeProvider(vscodeApi);
    this.agent = new SimpleListTreeProvider(vscodeApi);
    this.status = new SimpleListTreeProvider(vscodeApi);

    context.subscriptions.push(
      vscodeApi.window.registerTreeDataProvider('repodna.overview', this.overview),
      vscodeApi.window.registerTreeDataProvider('repodna.architecture', this.architecture),
      vscodeApi.window.registerTreeDataProvider('repodna.quality', this.quality),
      vscodeApi.window.registerTreeDataProvider('repodna.live', this.live),
      vscodeApi.window.registerTreeDataProvider('repodna.agent', this.agent),
      vscodeApi.window.registerTreeDataProvider('repodna.status', this.status)
    );

    this.statusBar = vscodeApi.window.createStatusBarItem(vscodeApi.StatusBarAlignment.Left, 100);
    this.statusBar.command = 'repodna.analyzeWorkspace';
    this.statusBar.text = '$(pulse) RepoDNA: Idle';
    this.statusBar.tooltip = 'Click to analyze workspace with RepoDNA';
    this.statusBar.show();
    context.subscriptions.push(this.statusBar);
  }

  public setStatusBar(text: string, tooltip: string): void {
    this.statusBar.text = text;
    this.statusBar.tooltip = tooltip;
  }

  public refreshFromState(state: WorkspaceState | null, isTrusted: boolean): void {
    if (!isTrusted) {
      this.setStatusBar('$(shield) RepoDNA: Restricted Mode', 'Workspace Trust required to analyze');
      this.status.setItems([
        new RepoDNATreeItem('Restricted Mode (Untrusted Workspace)', 'Analysis & backend disabled'),
      ]);
      return;
    }
    if (!state || !state.analysis) {
      this.overview.setItems([new RepoDNATreeItem('No analysis yet', 'Run RepoDNA: Analyze Workspace')]);
      this.status.setItems([
        new RepoDNATreeItem('Status', state?.lastError ? `Error: ${state.lastError}` : 'Idle'),
      ]);
      return;
    }

    const a = state.analysis;
    const score =
      a.health_report.overall_score !== null
        ? `${a.health_report.overall_score.toFixed(1)} (${a.health_report.grade})`
        : 'N/A';

    this.overview.setItems([
      new RepoDNATreeItem('Repository', a.repo_name),
      new RepoDNATreeItem('Health Score', score),
      new RepoDNATreeItem('Files / LOC', `${a.total_files} files · ${a.total_lines_code} LOC`),
      new RepoDNATreeItem('Circular Dependencies', `${a.cycles.length} SCC(s)`),
    ]);

    this.architecture.setItems(
      a.files
        .slice(0, 25)
        .map(
          (f) =>
            new RepoDNATreeItem(
              f.id,
              `${f.language} · In:${f.fan_in} Out:${f.fan_out}${f.in_cycle ? ' [CYCLE]' : ''}`
            )
        )
    );

    this.quality.setItems(
      state.qualityFindings.length > 0
        ? state.qualityFindings
            .slice(0, 30)
            .map(
              (q) =>
                new RepoDNATreeItem(
                  `[${q.rule_id}] ${q.file_path}:${q.line_start}`,
                  `${q.severity} · ${q.category}`,
                  q.explanation
                )
            )
        : [new RepoDNATreeItem('No active quality findings', 'Static checks clean')]
    );

    this.live.setItems([
      new RepoDNATreeItem('Live Session', state.liveSessionId ?? 'Stopped'),
      new RepoDNATreeItem('Ownership', state.liveSessionOwnedByExtension ? 'Extension-owned' : 'External/None'),
      new RepoDNATreeItem('Core Freshness', state.liveFreshness),
      new RepoDNATreeItem('Quality Freshness', state.qualityFreshness),
    ]);

    this.agent.setItems(
      state.lastContextPack
        ? [
            new RepoDNATreeItem('Intent', `${state.lastContextPack.task.intent} (heuristic)`),
            new RepoDNATreeItem(
              'Token Budget',
              `${state.lastContextPack.budget.counted_tokens}/${state.lastContextPack.budget.requested_budget} (${state.lastContextPack.budget.exact_or_estimated})`
            ),
            new RepoDNATreeItem('Snapshot', state.lastContextPack.freshness.snapshot_id),
          ]
        : [new RepoDNATreeItem('No context pack compiled', 'Run RepoDNA: Generate Task Context')]
    );

    this.status.setItems([
      new RepoDNATreeItem('Analysis ID', state.analysisId ?? 'None'),
      new RepoDNATreeItem('Generation', String(state.generation)),
      new RepoDNATreeItem('Last Error', state.lastError ?? 'None'),
    ]);

    this.setStatusBar(
      `$(check) RepoDNA: ${score} (${state.qualityFindings.length} findings)`,
      `RepoDNA ${a.repo_name} — Live: ${state.liveFreshness}`
    );
  }
}
