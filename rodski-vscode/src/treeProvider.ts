import * as vscode from 'vscode';
import * as path from 'path';
import { listTables } from './dbManager';

export class DbItem extends vscode.TreeItem {
  constructor(public readonly dbPath: string, public readonly csvDataDir: string = '') {
    super(
      csvDataDir
        ? path.basename(path.dirname(csvDataDir)) + '/data (CSV)'
        : path.basename(path.dirname(dbPath)) + '/data.sqlite',
      vscode.TreeItemCollapsibleState.Expanded
    );
    this.tooltip = csvDataDir ? csvDataDir : dbPath;
    this.contextValue = csvDataDir ? 'rodskiCsvModule' : 'rodskiDb';
    this.description = csvDataDir ? 'CSV 数据表（插件暂仅提示，编辑请用 rodski data）' : '';
  }
}

export class TableItem extends vscode.TreeItem {
  constructor(public readonly dbPath: string, public readonly tableName: string) {
    super(tableName, vscode.TreeItemCollapsibleState.None);
    this.contextValue = 'rodskiTable';
    this.command = { command: 'rodski.openTable', title: 'Open', arguments: [dbPath, tableName] };
  }
}

export class CsvNoticeItem extends vscode.TreeItem {
  constructor(public readonly message: string) {
    super(message, vscode.TreeItemCollapsibleState.None);
    this.contextValue = 'rodskiCsvNotice';
    this.tooltip = message;
  }
}

export const CSV_NOTICE =
  '此模块使用 CSV 数据表（data/_tables.csv + <表名>.csv）。rodski-vscode 插件暂仅支持 data.sqlite，' +
  '请使用 `rodski data list / dump / set / add-row` 查看或编辑；可用 `rodski data convert <module> --to sqlite` 转换。';

type TreeNode = DbItem | TableItem | CsvNoticeItem;

export class RodSkiTreeProvider implements vscode.TreeDataProvider<TreeNode> {
  private _onDidChangeTreeData = new vscode.EventEmitter<TreeNode | undefined | void>();
  readonly onDidChangeTreeData: vscode.Event<TreeNode | undefined | void> = this._onDidChangeTreeData.event;

  private dbPaths: string[] = [];
  private csvDataDirs: string[] = [];
  private watcher: vscode.FileSystemWatcher;

  constructor() {
    this.watcher = vscode.workspace.createFileSystemWatcher('**/data/{data.sqlite,_tables.csv}');
    this.watcher.onDidCreate(() => this.refresh());
    this.watcher.onDidDelete(() => this.refresh());
    this.refresh();
  }

  refresh(): void {
    Promise.all([
      vscode.workspace.findFiles('**/data.sqlite', '**/node_modules/**'),
      vscode.workspace.findFiles('**/data/_tables.csv', '**/node_modules/**'),
    ]).then(([dbUris, csvUris]) => {
      this.dbPaths = dbUris.map(u => u.fsPath);
      this.csvDataDirs = csvUris.map(u => path.dirname(u.fsPath));
      this._onDidChangeTreeData.fire();
    });
  }

  dispose(): void { this.watcher.dispose(); }

  getTreeItem(element: TreeNode): vscode.TreeItem { return element; }

  async getChildren(element?: TreeNode): Promise<TreeNode[]> {
    if (!element) {
      return [
        ...this.dbPaths.map(p => new DbItem(p)),
        ...this.csvDataDirs.map(d => new DbItem('', d)),
      ];
    }
    if (element instanceof DbItem) {
      if (element.csvDataDir) {
        // CSV 模块暂不做完整读写（后续项）：给出明确提示，不报错
        return [new CsvNoticeItem(CSV_NOTICE)];
      }
      try {
        const tables = await listTables(element.dbPath);
        return tables.map(t => new TableItem(element.dbPath, t));
      } catch { return []; }
    }
    return [];
  }
}
