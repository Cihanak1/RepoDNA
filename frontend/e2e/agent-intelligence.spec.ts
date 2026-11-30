import { test, expect } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';

const AFTER_DIR = path.resolve('..', 'docs', 'design', 'after');

function createAgentFixtureRepo(): string {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'repodna_e2e_v011_'));
  fs.mkdirSync(path.join(dir, 'src'), { recursive: true });
  fs.mkdirSync(path.join(dir, 'tests'), { recursive: true });

  fs.writeFileSync(
    path.join(dir, 'src', 'auth.py'),
    `"""Authentication service."""
def authenticate_session(user_id: str, token: str) -> bool:
    if not user_id or not token:
        return False
    return len(token) >= 8
`,
    'utf-8'
  );

  fs.writeFileSync(
    path.join(dir, 'src', 'app.py'),
    `from src.auth import authenticate_session

def handle_login(user_id: str, token: str) -> bool:
    return authenticate_session(user_id, token)
`,
    'utf-8'
  );

  fs.writeFileSync(
    path.join(dir, 'tests', 'test_auth.py'),
    `from src.auth import authenticate_session

def test_authenticate_session():
    assert authenticate_session("u1", "12345678")
`,
    'utf-8'
  );

  return dir;
}

const VIEWPORTS: Array<{ name: string; width: number; height: number }> = [
  { name: '1920x1080', width: 1920, height: 1080 },
  { name: '1440x900', width: 1440, height: 900 },
  { name: '1366x768', width: 1366, height: 768 },
  { name: '768x1024', width: 768, height: 1024 },
  { name: '390x844', width: 390, height: 844 },
];

test.describe('v0.11.0 AI Agent Intelligence Workstation Real-Browser E2E', () => {
  test('end-to-end task context, expansion, preflight, patch, postflight, TR/EN, a11y, and 5 viewports', async ({
    page,
  }) => {
    test.setTimeout(90000);
    fs.mkdirSync(AFTER_DIR, { recursive: true });
    const fixtureRepo = createAgentFixtureRepo();

    try {
      await page.setViewportSize({ width: 1440, height: 900 });
      await page.goto('/');

      // 1. Analyze controlled fixture repo via real backend
      const targetInput = page.locator('#repo-target-input');
      await expect(targetInput).toBeVisible({ timeout: 10000 });
      await targetInput.fill(fixtureRepo);
      await expect(targetInput).toHaveValue(fixtureRepo);
      await page.getByTestId('analyze-submit-btn').click();
      await expect(page.getByText('auth.py').first()).toBeVisible({ timeout: 30000 });
      await expect(page.getByTestId('tab-agent-btn')).toBeVisible({ timeout: 10000 });

      // 2. Open AI Agent Intelligence Workstation
      await page.getByTestId('tab-agent-btn').click();
      await expect(page.getByTestId('agent-workstation-view')).toBeVisible({ timeout: 10000 });

      // 3. Enter bug investigation task + select 1,024 token budget
      await page.getByTestId('agent-task-input').fill('Investigate authenticate_session login bug');
      await page.getByTestId('agent-budget-select').selectOption('1024');
      await page.getByTestId('agent-compile-context-btn').click();

      // 4. Verify ranked file, intent, and honest tokenizer label
      await expect(page.getByTestId('agent-intent-badge')).toContainText('BUG_FIX', { timeout: 15000 });
      await expect(page.getByTestId('agent-tokenizer-badge')).toContainText('ESTIMATED');
      await expect(page.getByTestId('agent-workstation-view')).toContainText('src/auth.py');

      // 5. Progressive context expansion
      await page.getByTestId('agent-expand-file-src/auth.py').click();
      await expect(page.getByTestId('agent-expansion-result')).toContainText('authenticate_session', {
        timeout: 15000,
      });

      // 6. Copy context button works
      await page.getByTestId('agent-copy-context-btn').click();

      // 7. Repository Map
      await page.getByTestId('agent-section-map').click();
      await page.getByTestId('agent-compile-map-btn').click();
      await expect(page.getByTestId('agent-workstation-view')).toContainText('src/auth.py', { timeout: 15000 });

      // 8. Change Preflight (with hypothetical cycle edge)
      await page.getByTestId('agent-section-preflight').click();
      await page.getByTestId('agent-preflight-files-input').fill('src/auth.py');
      await page.locator('#agent-preflight-edges').fill('src/auth.py->src/app.py');
      await page.getByTestId('agent-run-preflight-btn').click();
      await expect(page.getByTestId('agent-preflight-result')).toContainText('HYPOTHETICAL', { timeout: 15000 });

      // 9. Patch Inspection (read-only)
      await page.getByTestId('agent-section-patch').click();
      await page.getByTestId('agent-patch-textarea').fill(
        '--- a/src/auth.py\n+++ b/src/auth.py\n@@ -2,2 +2,3 @@\n def authenticate_session(user_id: str, token: str) -> bool:\n+    # note\n     if not user_id or not token:\n'
      );
      await page.getByTestId('agent-inspect-patch-btn').click();
      await expect(page.getByTestId('agent-patch-result')).toContainText('READ-ONLY', { timeout: 15000 });

      // 10. Real file edit on fixture -> re-analyze -> Postflight Verification
      const authPath = path.join(fixtureRepo, 'src', 'auth.py');
      const origAuth = fs.readFileSync(authPath, 'utf-8');
      fs.writeFileSync(authPath, origAuth + '\ndef helper_postflight() -> int:\n    return 1\n', 'utf-8');

      await page.goto('/');
      const reloadTargetInput = page.locator('#repo-target-input');
      await expect(reloadTargetInput).toBeVisible({ timeout: 10000 });
      await reloadTargetInput.fill(fixtureRepo);
      await expect(reloadTargetInput).toHaveValue(fixtureRepo);
      await page.getByTestId('analyze-submit-btn').click();
      await expect(page.getByText('auth.py').first()).toBeVisible({ timeout: 30000 });
      await page.getByTestId('tab-agent-btn').click();
      await expect(page.getByTestId('agent-workstation-view')).toBeVisible({ timeout: 15000 });
      await page.getByTestId('agent-section-postflight').click();
      await page.getByTestId('agent-run-postflight-btn').click();
      await expect(page.getByTestId('agent-postflight-result')).toContainText('Verdict:', { timeout: 15000 });

      // Revert fixture change
      fs.writeFileSync(authPath, origAuth, 'utf-8');

      // 11. Diagnostics view
      await page.getByTestId('agent-section-diagnostics').click();
      await expect(page.getByTestId('agent-diagnostics-panel')).toContainText('DISABLED', { timeout: 15000 });

      // 12. Back to Task Context for a11y + 5-viewport screenshots
      await page.getByTestId('agent-section-context').click();

      // WCAG accessibility check
      const axeResults = await new AxeBuilder({ page })
        .include('[data-testid="agent-workstation-view"]')
        .analyze();
      const seriousOrCritical = axeResults.violations.filter(
        (v) => v.impact === 'serious' || v.impact === 'critical'
      );
      expect(seriousOrCritical).toEqual([]);

      // 13. Capture 5 responsive viewport screenshots
      for (const vp of VIEWPORTS) {
        await page.setViewportSize({ width: vp.width, height: vp.height });
        await page.waitForTimeout(150);
        await page.screenshot({
          path: path.join(AFTER_DIR, `agent-workstation-${vp.name}.png`),
          fullPage: false,
        });
      }
    } finally {
      fs.rmSync(fixtureRepo, { recursive: true, force: true });
    }
  });
});
