import { expect, test, type Page } from '@playwright/test';
import { openSpmExample } from './design-helpers';
import { readFile } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';

// A synthetic table from coilEM's own M350-50A coefficients (backend/iron_loss.py): no supplier data.
const M350 = { kh: 0.023630803879564226, alpha: 2.1133208693341228, kc: 0.0001273839224087156 };
const loss = (f: number, b: number) => M350.kh * f * b ** M350.alpha + M350.kc * f ** 2 * b ** 2;
const FLUX = [0.2, 0.5, 0.8, 1.0, 1.2, 1.5, 1.8];

function table(frequencies: number[]): string {
  return 'f_Hz,B_T,P_W_per_kg\n' + frequencies.flatMap((f) => FLUX.map((b) => `${f},${b},${loss(f, b)}`)).join('\n') + '\n';
}

async function openImport(page: Page) {
  await page.goto('/');
  await openSpmExample(page);
  await page.locator('[data-guide="section-materials"] .param-group-header').click();
  await page.getByRole('button', { name: /Import steel material/ }).click();
  const curve = await readFile(fileURLToPath(new URL('../../materials/electrical-steel/M350-50A.csv', import.meta.url)));
  await page.getByLabel('B–H curve CSV').setInputFiles({ name: 'm350.csv', mimeType: 'text/csv', buffer: curve });
}

test('a loss table is fitted, shown with its coverage, and kept with the steel', async ({ page }, info) => {
  await openImport(page);
  await page.getByLabel('Loss table CSV').setInputFiles({ name: 'loss.csv', mimeType: 'text/csv', buffer: Buffer.from(table([50, 100, 200, 400, 1000, 2000])) });
  await page.getByLabel('Mass density (kg/m³, required)').fill('7650');
  await page.getByRole('button', { name: 'Validate curve and loss table' }).click();

  await expect(page.getByRole('status').filter({ hasText: 'Loss table fitted' })).toHaveText('Loss table fitted · 42 points · up to 2000 Hz and 1.8 T');
  await expect(page.getByRole('img', { name: 'Measured loss and fitted model, 6 frequencies' })).toBeVisible();
  await expect(page.getByText(/Fit error: mean 0\.0%, largest 0\.0%/)).toBeVisible();
  const fit = page.locator('.custom-steel-loss-preview');
  await fit.scrollIntoViewIfNeeded();
  await fit.screenshot({ path: info.outputPath('loss-table-import.png') });
  // The fit preview must fit the narrow Design panel (it once pushed the form 70 px wide).
  const widths = await page.locator('.custom-steel-form').evaluate((form) => [form.scrollWidth, form.clientWidth]);
  expect(widths[0]).toBeLessThanOrEqual(widths[1]);
  await page.screenshot({ path: info.outputPath('loss-table-page.png') });

  const preview = page.waitForRequest((request) => new URL(request.url()).pathname === '/preview'
    && Object.values(request.postDataJSON()?.materials?.custom_steels ?? {}).some((steel: any) => steel.core_loss?.points?.length === 42));
  await page.getByRole('button', { name: 'Add and assign material' }).click();
  await preview;
});

test('a table at one frequency needs thickness and resistivity, and says so', async ({ page }) => {
  await openImport(page);
  await page.getByLabel('Loss table CSV').setInputFiles({ name: 'loss.csv', mimeType: 'text/csv', buffer: Buffer.from(table([50])) });
  await page.getByLabel('Mass density (kg/m³, required)').fill('7650');
  await page.getByRole('button', { name: 'Validate curve and loss table' }).click();
  await expect(page.getByRole('alert')).toContainText('one frequency cannot separate hysteresis from eddy-current loss');

  await page.getByLabel('Lamination thickness (mm, optional)').fill('0.5');
  await page.getByLabel('Resistivity (µΩ·cm, optional)').fill('42.2');
  await page.getByRole('button', { name: 'Validate curve and loss table' }).click();
  await expect(page.getByText(/Eddy-current term from thickness and resistivity/)).toBeVisible();
});

test('a loss table without a density is not sent', async ({ page }) => {
  await openImport(page);
  await page.getByLabel('Loss table CSV').setInputFiles({ name: 'loss.csv', mimeType: 'text/csv', buffer: Buffer.from(table([50, 100])) });
  await page.getByRole('button', { name: 'Validate curve and loss table' }).click();
  await expect(page.getByRole('alert')).toContainText('needs the steel’s mass density');
});

/** Keep one file from finishing its read until the returned function is called. */
async function holdFile(page: Page, name: string): Promise<() => Promise<void>> {
  await page.addInitScript((held) => {
    const text = Blob.prototype.text;
    const released = new Promise<void>((resolve) => { (window as any).releaseFile = resolve; });
    Blob.prototype.text = async function () {
      if ((this as File).name === held) await released;
      return text.call(this);
    };
  }, name);
  return () => page.evaluate(() => (window as any).releaseFile());
}

test('a curve still loading survives a loss table and a name entered meanwhile', async ({ page }) => {
  const release = await holdFile(page, 'm350.csv');
  await openImport(page);
  await page.getByLabel('Loss table CSV').setInputFiles({ name: 'loss.csv', mimeType: 'text/csv', buffer: Buffer.from(table([50, 100])) });
  await page.getByLabel('Mass density (kg/m³, required)').fill('7650');
  await page.getByLabel('Material name').fill('Named while loading');
  await release();
  await expect(page.getByText('m350.csv', { exact: true })).toBeVisible({ timeout: 5_000 });
  await expect(page.getByLabel('Material name')).toHaveValue('Named while loading');
  await page.getByRole('button', { name: 'Validate curve and loss table' }).click();
  await expect(page.getByText(/Loss table fitted · 14 points/)).toBeVisible();
});

test('a loss table that arrives after validation asks for a new validation', async ({ page }) => {
  const release = await holdFile(page, 'loss.csv');
  await openImport(page);
  await expect(page.getByText('m350.csv', { exact: true })).toBeVisible();
  await page.getByLabel('Loss table CSV').setInputFiles({ name: 'loss.csv', mimeType: 'text/csv', buffer: Buffer.from(table([50, 100])) });
  await page.getByRole('button', { name: 'Validate curve', exact: true }).click();
  await expect(page.getByText(/^Curve valid/)).toBeVisible();
  await release();
  await expect(page.getByRole('button', { name: 'Validate curve and loss table' })).toBeEnabled();
  await expect(page.getByRole('button', { name: 'Add and assign material' })).toHaveCount(0, { timeout: 5_000 });
});
