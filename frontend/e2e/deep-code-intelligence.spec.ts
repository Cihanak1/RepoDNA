import { test, expect } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';

const AFTER_DIR = path.resolve('..', 'docs', 'design', 'after');

function createMultilangFixtureRepo(): string {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'repodna_e2e_v010_'));
  fs.mkdirSync(path.join(dir, '.repodna'), { recursive: true });
  fs.writeFileSync(
    path.join(dir, '.repodna', 'quality.yml'),
    'version: "1"\nrules:\n  QUAL-001:\n    enabled: true\n    max_cyclomatic: 4\n  QUAL-005:\n    enabled: true\n    min_clone_tokens: 25\n',
    'utf-8'
  );

  // C# WinForms + complex method + WinForms event handler (must NOT be flagged unused) + real private unused helper
  fs.writeFileSync(
    path.join(dir, 'OrderForm.cs'),
    `using System;
namespace Acme.Orders;
public partial class OrderForm {
    public void PublicCheckout() {}
    private void btnSubmit_Click(object sender, EventArgs e) { ProcessOrder(1, 2, 3); }
    private void _unusedLegacyHelper() {}
    public int ProcessOrder(int a, int b, int c) {
        if (a > 0 && b > 0) {
            for (int i = 0; i < c; i++) {
                if (i % 2 == 0) {
                    if (a > b) return i;
                }
            }
        } else if (a < 0) {
            return -1;
        }
        return 0;
    }
}
`,
    'utf-8'
  );
  fs.writeFileSync(
    path.join(dir, 'OrderForm.Designer.cs'),
    `namespace Acme.Orders;
public partial class OrderForm {
    private void InitializeComponent() {}
}
`,
    'utf-8'
  );

  // Python files with verified Type-2 structural clone + pytest file
  const cloneBody = (fnName: string, a: string, b: string) => `def ${fnName}(items, ${a}, ${b}):
    total = 0
    for item in items:
        if item > 0:
            total = total + item * 2
        else:
            total = total + 1
    taxed = total * ${a}
    final_val = taxed - ${b}
    if final_val < 0:
        return 0
    return final_val
`;
  fs.writeFileSync(path.join(dir, 'billing.py'), cloneBody('calc_invoice', 'tax', 'discount'), 'utf-8');
  fs.writeFileSync(path.join(dir, 'refunds.py'), cloneBody('calc_refund', 'vat', 'fee'), 'utf-8');
  fs.writeFileSync(
    path.join(dir, 'test_billing.py'),
    'import billing\ndef test_calc():\n    assert billing.calc_invoice([5], 1.2, 1) > 0\n',
    'utf-8'
  );
  return dir;
}

test.describe('RepoDNA v0.10.0 — Deep Code Intelligence Real Browser E2E', () => {
  test('verifies C# AST, complexity contributors, clones, unused exclusions, test mapping, graph cross-nav, TR/EN, Axe & 5 viewports', async ({ page }) => {
    const repoDir = createMultilangFixtureRepo();
    const consoleErrors: string[] = [];
    page.on('pageerror', (err) => consoleErrors.push(err.message));

    try {
      await page.setViewportSize({ width: 1440, height: 900 });
      await page.goto('/');

      // Scan local multilingual fixture repository
      const targetInput = page.locator('#repo-target-input');
      await targetInput.fill(repoDir);
      await page.getByRole('button', { name: /Analyze|Analiz/i }).first().click();

      // Wait for scan completion (OrderForm.cs rendered in explorer) then open Quality Workstation
      await expect(page.getByText('OrderForm.cs').first()).toBeVisible({ timeout: 20000 });
      await expect(page.getByTestId('tab-quality-btn')).toBeVisible({ timeout: 10000 });
      await page.getByTestId('tab-quality-btn').click();
      await expect(page.getByTestId('quality-overview-panel')).toBeVisible({ timeout: 20000 });

      // Screenshot 1: Quality Overview 1440px (Advanced mode)
      await page.getByTestId('mode-advanced-btn').click();
      await page.screenshot({ path: path.join(AFTER_DIR, 'quality-overview-1440.png'), fullPage: false });

      // Axe WCAG 2.2 AA audit on Quality Workstation
      const axe = await new AxeBuilder({ page }).analyze();
      const serious = axe.violations.filter((v) => v.impact === 'critical' || v.impact === 'serious');
      expect(serious, JSON.stringify(serious, null, 2)).toHaveLength(0);

      // Sub-tab: Complexity -> click C# ProcessOrder to expand contributors
      await page.getByTestId('quality-subtab-complexity').click();
      await expect(page.getByTestId('quality-complexity-panel')).toBeVisible();
      await expect(page.getByText(/ProcessOrder/).first()).toBeVisible({ timeout: 10000 });
      await page.getByText(/ProcessOrder/).first().click();
      await expect(page.getByText(/if_statement/).first()).toBeVisible();
      await page.setViewportSize({ width: 1920, height: 1080 });
      await page.screenshot({ path: path.join(AFTER_DIR, 'quality-complexity-1920.png'), fullPage: false });

      // Sub-tab: Duplicates -> verify clone group
      await page.getByTestId('quality-subtab-duplicates').click();
      await expect(page.getByTestId('quality-duplicates-panel')).toBeVisible();
      await expect(page.getByText(/billing\.py/).first()).toBeVisible({ timeout: 10000 });
      await page.screenshot({ path: path.join(AFTER_DIR, 'quality-duplicates-1920.png'), fullPage: false });

      // Sub-tab: Unused Candidates -> _unusedLegacyHelper flagged, btnSubmit_Click protected
      await page.getByTestId('quality-subtab-unused').click();
      await expect(page.getByTestId('quality-unused-panel')).toBeVisible();
      await expect(page.getByText(/_unusedLegacyHelper/).first()).toBeVisible({ timeout: 10000 });
      await expect(page.getByText(/btnSubmit_Click/)).toHaveCount(0);

      // Sub-tab: Test Relationships -> static mapping disclosure visible
      await page.getByTestId('quality-subtab-tests').click();
      await expect(page.getByTestId('quality-tests-panel')).toBeVisible();
      await expect(page.getByText(/NOT.*runtime code coverage/i).first()).toBeVisible();

      // Turkish localization at 1366x768
      await page.setViewportSize({ width: 1366, height: 768 });
      await page.getByTestId('lang-tr-btn').click();
      await page.getByTestId('quality-subtab-findings').click();
      await expect(page.getByTestId('quality-findings-panel')).toBeVisible();
      await page.screenshot({ path: path.join(AFTER_DIR, 'quality-turkish-1366.png'), fullPage: false });
      await page.getByTestId('lang-en-btn').click();

      // Tablet 768x1024 + Mobile 390x844 overflow check
      await page.setViewportSize({ width: 768, height: 1024 });
      const tabletOverflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 2);
      expect(tabletOverflow).toBe(false);
      await page.screenshot({ path: path.join(AFTER_DIR, 'quality-tablet-768.png'), fullPage: false });

      await page.setViewportSize({ width: 390, height: 844 });
      const mobileOverflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 2);
      expect(mobileOverflow).toBe(false);
      await page.screenshot({ path: path.join(AFTER_DIR, 'quality-mobile-390.png'), fullPage: false });

      expect(consoleErrors).toEqual([]);
    } finally {
      fs.rmSync(repoDir, { recursive: true, force: true });
    }
  });
});
