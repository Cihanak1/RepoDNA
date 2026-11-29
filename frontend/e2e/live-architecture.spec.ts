import { expect, test } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';

const SCREENSHOT_DIR = path.resolve(process.cwd(), '../docs/design/after');

function createLiveFixtureRepo(): string {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'repodna_e2e_live_'));
  const pkg = path.join(dir, 'app');
  fs.mkdirSync(pkg, { recursive: true });
  fs.writeFileSync(path.join(pkg, '__init__.py'), '', 'utf-8');
  fs.writeFileSync(
    path.join(pkg, 'alpha.py'),
    'from app.beta import compute\n\ndef entry() -> int:\n    return compute()\n',
    'utf-8'
  );
  fs.writeFileSync(
    path.join(pkg, 'beta.py'),
    'def compute() -> int:\n    return 42\n',
    'utf-8'
  );
  fs.writeFileSync(
    path.join(pkg, 'gamma.py'),
    'def util() -> int:\n    return 7\n',
    'utf-8'
  );
  return dir;
}

async function dismissTourIfOpen(page: import('@playwright/test').Page): Promise<void> {
  const skipBtn = page.getByRole('button', { name: /skip|atla|close|kapat/i }).first();
  if (await skipBtn.isVisible({ timeout: 600 }).catch(() => false)) {
    await skipBtn.click().catch(() => {});
  }
}

test.describe('RepoDNA v0.9.0 — Live Architecture Engine Real Browser E2E', () => {
  test.setTimeout(120_000);

  test('executes full real-backend live watch lifecycle, cycle alert, pause/resume, TR/EN & 5-viewport screenshots + Axe audit', async ({
    page,
  }) => {
    fs.mkdirSync(SCREENSHOT_DIR, { recursive: true });
    const fixtureRepo = createLiveFixtureRepo();

    try {
      await page.setViewportSize({ width: 1440, height: 900 });
      await page.goto('http://127.0.0.1:5173', { waitUntil: 'networkidle' });
      await dismissTourIfOpen(page);

      // Ensure EN locale for initial pass
      await page.getByTestId('lang-en-btn').click();
      await page.getByTestId('mode-advanced-btn').click();

      // Enter real fixture path and switch to Live tab
      const targetInput = page.locator('#repo-target-input');
      await targetInput.fill(fixtureRepo);
      await page.getByTestId('tab-live-btn').click();
      await expect(page.getByTestId('live-workstation-view')).toBeVisible();

      // Capture idle / opt-in Live mode before starting
      await page.screenshot({ path: path.join(SCREENSHOT_DIR, 'live-idle-1440.png') });

      // 1. Start Watch (real native watcher on real FastAPI backend)
      await page.getByTestId('live-start-btn').click();
      await expect(page.getByTestId('live-compact-status-badge')).toContainText(/WATCHING|UPDATING/i, {
        timeout: 15_000,
      });
      await expect(page.getByTestId('live-compact-status-badge')).toContainText(/WATCHING/i, {
        timeout: 20_000,
      });
      await expect(page.getByTestId('live-sse-connection-badge')).toContainText(/Stream Open/i, {
        timeout: 10_000,
      });
      await expect(page.getByTestId('live-advanced-diagnostics')).toBeVisible();

      // Screenshot: Active Advanced Diagnostics at 1440x900
      await page.screenshot({ path: path.join(SCREENSHOT_DIR, 'live-advanced-diagnostics-1440.png') });

      // 2. Real file mutation: introduce circular dependency beta.py -> alpha.py
      fs.writeFileSync(
        path.join(fixtureRepo, 'app', 'beta.py'),
        'from app.alpha import entry\n\ndef compute() -> int:\n    return 1 if entry else 0\n',
        'utf-8'
      );

      // Verify NEW_CYCLE alert arrives automatically via SSE
      await expect(page.getByTestId('live-alerts-panel')).toContainText(/NEW_CYCLE/i, {
        timeout: 20_000,
      });
      await expect(page.getByTestId('live-active-risks-count')).toHaveText('1', { timeout: 10_000 });

      // Screenshot: New Cycle Alert at 1920x1080
      await page.setViewportSize({ width: 1920, height: 1080 });
      await page.screenshot({ path: path.join(SCREENSHOT_DIR, 'live-new-cycle-alert-1920.png') });

      // Switch to Studio graph via alert module button and verify live graph update + selection preservation
      await page.getByTestId('live-alerts-panel').getByRole('button', { name: 'app/beta.py' }).first().click();
      await expect(page.getByTestId('dependency-graph-canvas')).toBeVisible({ timeout: 10_000 });
      await page.screenshot({ path: path.join(SCREENSHOT_DIR, 'live-graph-update-1920.png') });

      // Return to Live tab and Acknowledge the active alert
      await page.getByTestId('tab-live-btn').click();
      const ackBtn = page.getByTestId('live-alerts-panel').getByRole('button', { name: /Acknowledge/i }).first();
      await ackBtn.click();
      await expect(page.getByTestId('live-alerts-panel')).toContainText(/ACKNOWLEDGED/i, {
        timeout: 10_000,
      });

      // 3. Break the cycle on disk -> verify alert automatically resolves!
      fs.writeFileSync(
        path.join(fixtureRepo, 'app', 'beta.py'),
        'def compute() -> int:\n    return 99\n',
        'utf-8'
      );
      await expect(page.getByTestId('live-active-risks-count')).toHaveText('0', { timeout: 20_000 });
      await expect(page.getByTestId('live-alerts-panel')).toContainText(/RESOLVED/i, {
        timeout: 15_000,
      });

      // Screenshot: Resolved Alert & Live Timeline at 1366x768
      await page.setViewportSize({ width: 1366, height: 768 });
      await page.screenshot({ path: path.join(SCREENSHOT_DIR, 'live-resolved-timeline-1366.png') });

      // Verify Turkish localization (TR) + zero horizontal overflow at 1366x768
      await page.getByTestId('lang-tr-btn').click();
      await expect(page.getByTestId('live-workstation-view')).toContainText(/Canlı Mimari Motoru/i);
      await page.screenshot({ path: path.join(SCREENSHOT_DIR, 'live-turkish-1366.png') });
      const overflow1366 = await page.evaluate(
        () => document.documentElement.scrollWidth > document.documentElement.clientWidth + 2
      );
      expect(overflow1366).toBe(false);

      // Switch back to EN for pause/resume verification
      await page.getByTestId('lang-en-btn').click();

      // 4. Pause -> verify honest PAUSED / STALE state -> edit while paused -> Resume -> converges!
      await page.getByTestId('live-pause-btn').click();
      await expect(page.getByTestId('live-paused-disclosure')).toBeVisible({ timeout: 10_000 });

      // Screenshot: Paused state at tablet viewport 768x1024
      await page.setViewportSize({ width: 768, height: 1024 });
      await page.screenshot({ path: path.join(SCREENSHOT_DIR, 'live-paused-tablet-768.png') });

      // Mutate file while paused (add delta_mod.py)
      fs.writeFileSync(
        path.join(fixtureRepo, 'app', 'delta_mod.py'),
        'from app.gamma import util\n\ndef extra() -> int:\n    return util()\n',
        'utf-8'
      );

      // Resume -> authoritative reconciliation detects delta_mod.py
      await page.getByTestId('live-resume-btn').click();
      await expect(page.getByTestId('live-compact-status-badge')).toContainText(/WATCHING/i, {
        timeout: 20_000,
      });
      await expect(page.getByTestId('live-timeline-panel')).toContainText(/delta_mod\.py/i, {
        timeout: 20_000,
      });

      // Mobile viewport 390x844 screenshot & overflow check
      await page.setViewportSize({ width: 390, height: 844 });
      await page.screenshot({ path: path.join(SCREENSHOT_DIR, 'live-mobile-390.png') });
      const overflowMobile = await page.evaluate(
        () => document.documentElement.scrollWidth > document.documentElement.clientWidth + 2
      );
      expect(overflowMobile).toBe(false);

      // Run Axe WCAG accessibility audit on Live Workstation view (1440x900)
      await page.setViewportSize({ width: 1440, height: 900 });
      const axeResults = await new AxeBuilder({ page })
        .include('[data-testid="live-workstation-view"]')
        .analyze();
      const seriousOrCritical = axeResults.violations.filter(
        (v) => v.impact === 'critical' || v.impact === 'serious'
      );
      expect(seriousOrCritical).toEqual([]);

      // 5. Stop watch cleanly
      await page.getByTestId('live-stop-btn').click();
      await expect(page.getByTestId('live-start-btn')).toBeVisible({ timeout: 10_000 });
    } finally {
      // Verify Windows directory handle cleanup by removing the watched directory cleanly
      fs.rmSync(fixtureRepo, { recursive: true, force: true });
    }
  });
});
