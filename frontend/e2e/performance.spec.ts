import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { expect, test } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';

const artifacts = '../docs/design/after';

test.describe('v0.8.0 Performance Engine Workstation E2E', () => {
  let tempRepoDir: string;

  test.beforeAll(() => {
    tempRepoDir = fs.mkdtempSync(path.join(os.tmpdir(), 'repodna-perf-e2e-'));
    fs.mkdirSync(path.join(tempRepoDir, 'pkg'), { recursive: true });
    fs.writeFileSync(path.join(tempRepoDir, 'pkg', '__init__.py'), '"""demo package"""\n', 'utf-8');
    fs.writeFileSync(
      path.join(tempRepoDir, 'pkg', 'core.py'),
      'def compute(x: int) -> int:\n    return x * 2\n',
      'utf-8'
    );
    fs.writeFileSync(
      path.join(tempRepoDir, 'pkg', 'service.py'),
      'from pkg.core import compute\n\ndef run(x: int) -> int:\n    return compute(x) + 1\n',
      'utf-8'
    );
    fs.writeFileSync(
      path.join(tempRepoDir, 'pkg', 'entry.py'),
      'from pkg.service import run\n\ndef main() -> int:\n    return run(21)\n',
      'utf-8'
    );
  });

  test.afterAll(() => {
    if (tempRepoDir && fs.existsSync(tempRepoDir)) {
      fs.rmSync(tempRepoDir, { recursive: true, force: true });
    }
  });

  test('executes real cold -> warm -> incremental -> cache clear -> full lifecycle with TR/EN verification', async ({
    page,
    request,
  }) => {
    // Ensure a clean persistent cache state for deterministic cold start
    const clearResp = await request.post('http://127.0.0.1:8000/api/cache/clear', {
      data: { scope: 'all' },
    });
    expect(clearResp.ok()).toBeTruthy();

    await page.goto('/');
    await page.getByTestId('lang-en-btn').click();
    await page.getByTestId('mode-advanced-btn').click();

    // 1. Cold full scan of isolated local repository
    const targetInput = page.locator('#repo-target-input');
    await expect(targetInput).toBeVisible();
    await targetInput.fill(tempRepoDir);
    await page.getByTestId('analyze-submit-btn').click();

    await expect(page.getByTestId('summary-performance-diagnostics')).toBeVisible({ timeout: 30000 });
    await expect(page.getByTestId('perf-cache-status-badge')).toHaveText(/Miss/i);
    await expect(page.getByTestId('summary-perf-pill')).toContainText(/Full/i);

    // 2. Warm unchanged re-scan
    await page.getByTestId('toggle-source-controls-btn').click();
    await page.getByTestId('analyze-submit-btn').click();
    await expect(page.getByTestId('perf-cache-status-badge')).toHaveText(/Cache Hit/i, { timeout: 30000 });
    await expect(page.getByTestId('summary-perf-pill')).toContainText(/Warm Cache/i);
    await expect(page.getByTestId('summary-performance-diagnostics')).toContainText(/4 reused \/ 0 parsed/i);

    // 3. Edit single leaf file -> Incremental re-scan
    fs.writeFileSync(
      path.join(tempRepoDir, 'pkg', 'entry.py'),
      'from pkg.service import run\n\ndef main() -> int:\n    return run(99)\n',
      'utf-8'
    );
    await page.getByTestId('analyze-submit-btn').click();
    await expect(page.getByTestId('summary-perf-pill')).toContainText(/Incremental/i, { timeout: 30000 });
    await expect(page.getByTestId('perf-cache-status-badge')).toHaveText(/Partial/i);
    await expect(page.getByTestId('summary-performance-diagnostics')).toContainText(/3 reused \/ 1 parsed/i);

    // Capture Advanced EN diagnostics screenshot
    await page.screenshot({ path: `${artifacts}/perf-advanced-1440.png` });

    // Switch to Turkish and verify localized performance telemetry
    await page.getByTestId('lang-tr-btn').click();
    await expect(page.getByTestId('summary-perf-pill')).toContainText(/Artımlı/i);
    await expect(page.getByTestId('perf-cache-status-badge')).toHaveText(/Kısmi İsabet/i);
    await page.screenshot({ path: `${artifacts}/perf-turkish-1440.png` });

    // Switch back to EN and test Guardrails + Performance Cache modal
    await page.getByTestId('lang-en-btn').click();
    await page.getByTestId('open-guardrails-btn').click();
    await expect(page.getByTestId('performance-settings-section')).toBeVisible();
    await expect(page.getByTestId('cache-stats-summary')).toContainText(/snaps/i);
    await page.screenshot({ path: `${artifacts}/perf-settings-dialog-1440.png` });

    // Clear persistent cache from UI
    await page.getByTestId('clear-cache-btn').click();
    await expect(page.getByTestId('cache-clear-status')).toContainText(/Cache cleared/i);

    // Close modal and trigger re-scan -> must execute clean full scan (Miss)
    await page.getByRole('button', { name: 'Close', exact: true }).click();
    await page.getByTestId('analyze-submit-btn').click();
    await expect(page.getByTestId('perf-cache-status-badge')).toHaveText(/Miss/i, { timeout: 30000 });

    // WCAG 2.2 AA check on performance workstation
    const axeResults = await new AxeBuilder({ page })
      .withTags(['wcag2a', 'wcag2aa', 'wcag21aa', 'wcag22aa'])
      .analyze();
    expect(axeResults.violations).toEqual([]);
  });

  test('verifies layout integrity and zero horizontal overflow across 5 target viewports', async ({
    page,
  }) => {
    await page.goto('/');
    await page.getByTestId('lang-en-btn').click();
    await page.getByTestId('mode-advanced-btn').click();
    await page.locator('#repo-target-input').fill(tempRepoDir);
    await page.getByTestId('analyze-submit-btn').click();
    await expect(page.getByTestId('summary-performance-diagnostics')).toBeVisible({ timeout: 30000 });

    const viewports: Array<{ name: string; width: number; height: number }> = [
      { name: '1920', width: 1920, height: 1080 },
      { name: '1440', width: 1440, height: 900 },
      { name: '1366', width: 1366, height: 768 },
      { name: '768', width: 768, height: 1024 },
      { name: '390', width: 390, height: 844 },
    ];

    for (const vp of viewports) {
      await page.setViewportSize({ width: vp.width, height: vp.height });
      await page.waitForTimeout(150);
      const overflow = await page.evaluate(() => ({
        scrollWidth: document.documentElement.scrollWidth,
        clientWidth: document.documentElement.clientWidth,
      }));
      expect(
        overflow.scrollWidth,
        `Horizontal overflow detected at ${vp.width}x${vp.height}`
      ).toBeLessThanOrEqual(overflow.clientWidth + 2);

      if (vp.name !== '1440') {
        await page.screenshot({ path: `${artifacts}/perf-viewport-${vp.name}.png` });
      }
    }
  });
});
