import { test, expect } from '@playwright/test';

test.describe('RepoDNA v0.14.0 — Professional Workstation E2E', () => {
  test('verifies unified workstation shell, Activity Rail, Unified Findings, Report Center, and Status Bar', async ({
    page,
  }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto('/');

    // Status bar is visible even on initial launchpad
    await expect(page.getByTestId('workstation-status-bar')).toBeVisible();

    // Load bundled demo repository via real backend
    const demoBtn = page.getByRole('button', { name: /Try Demo|Demo/i }).first();
    await demoBtn.click();

    // Wait for Activity Rail to appear after real analysis completes
    await expect(page.getByTestId('workstation-activity-rail')).toBeVisible({ timeout: 30000 });

    // Navigate to Unified Findings via Activity Rail
    await page.getByTestId('rail-findings-btn').click();
    await expect(page.getByTestId('unified-findings-view')).toBeVisible();

    // Navigate to Report Center via Activity Rail
    await page.getByTestId('rail-reports-btn').click();
    await expect(page.getByTestId('report-center-view')).toBeVisible();
    await expect(page.getByTestId('report-download-json')).toBeVisible();
    await expect(page.getByTestId('report-download-sarif')).toBeVisible();

    // Toggle High Contrast from Status Bar
    await page.getByTestId('statusbar-contrast-toggle').click();
    const contrastAttr = await page.evaluate(() => document.documentElement.getAttribute('data-contrast'));
    expect(contrastAttr).toBe('high');
    await page.getByTestId('statusbar-contrast-toggle').click();

    // Navigate to Multi-Repository Workspaces via Activity Rail
    await page.getByTestId('rail-workspace-btn').click();
    await expect(page.getByTestId('workspace-intelligence-view')).toBeVisible();
  });
});
