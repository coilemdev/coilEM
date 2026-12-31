/**
 * The magnets' reverse field on the Results page.
 *
 * The solve is replaced by a fixture, so these run in seconds. The record is built and checked by the real models.
 */
import { execFileSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { expect, test, type Page } from './app-test';
import { openSpmExample } from './design-helpers';

const repository = fileURLToPath(new URL('../..', import.meta.url));

type Run = 'with values' | 'unavailable' | 'saved before the check existed';

function solvedRun(run: Run): string {
  return execFileSync(process.env.COILEM_TEST_PYTHON || 'python', ['-c', `
from backend.demag_screening import STATUS_REASON, unavailable
from backend.models.magnet_reverse_field import MagnetReverseFieldRecord
from tests.test_analysis_options import config, result_for
result = result_for(config(back_emf=True))
levels = {400: 8.16, 600: 0.02, 800: 0, 1000: 0, 1200: 0}
record = {
    "with values": MagnetReverseFieldRecord(
        status="experimental", status_reason=STATUS_REASON, positions=17,
        volume_share_above=[{"threshold_kA_per_m": level, "share_pct": share} for level, share in levels.items()],
        reverse_field_p99_kA_per_m=462.2, reverse_field_max_kA_per_m=481.4, magnet_grade="N38SH", magnet_temperature_C=80,
        remanence_T=1.169, intrinsic_coercivity_kA_per_m=1080.97,
        notes=["The run covers part of an electrical cycle. Another rotor position may push the magnets harder."]),
    "unavailable": unavailable("The magnets are switched off."),
    "saved before the check existed": None,
}[${JSON.stringify(run)}]
summary = result.summary.model_copy(update={"avg_torque_Nm": 3.2, "magnet_reverse_field": record})
print(result.model_copy(update={"summary": summary}).model_dump_json())
`], { cwd: repository, encoding: 'utf8' });
}

async function openResults(page: Page, run: Run) {
  await page.route('**/solve/stream', (route) => route.fulfill({ contentType: 'text/event-stream', body: `event: complete\ndata: ${solvedRun(run)}\n\n` }));
  await page.goto('/');
  await openSpmExample(page);
  await page.getByRole('button', { name: 'Continue to Solve', exact: true }).click();
  const start = page.getByRole('button', { name: '▶ Run analysis', exact: true });
  await expect(start).toBeEnabled({ timeout: 120_000 });
  await start.click();
  await page.getByRole('button', { name: 'Full results →', exact: true }).click();
  await expect(page.locator('.public-result-detail')).toBeVisible();
  return page.getByRole('region', { name: 'Magnet reverse field', exact: true });
}

test('Results show how hard the run pushes its magnets backwards, without a verdict', async ({ page }, info) => {
  const errors: string[] = [];
  page.on('pageerror', (error) => errors.push(error.message));
  const card = await openResults(page, 'with values');
  await expect(card).toContainText('Experimental');
  await expect(card.locator('.reverse-field-shares li')).toHaveText([
    'Above 400 kA/m8.2%', 'Above 600 kA/m<0.1%', 'Above 800 kA/m0%', 'Above 1,000 kA/m0%', 'Above 1,200 kA/m0%',
  ]);
  await expect(card.getByRole('row')).toHaveText([
    '99% of the magnet volume stays below462kA/m', 'Highest single point481kA/m', 'N38SH minimum HcJ at 80 °C1,081kA/m', 'N38SH Br at 80 °C1.17T',
  ]);
  await expect(card).toContainText('Another rotor position may push the magnets harder.');
  await expect(card).toContainText('This is not a safe or unsafe verdict.');

  for (const width of [1440, 1000, 390]) {
    await page.setViewportSize({ width, height: 900 });
    await card.scrollIntoViewIfNeeded();
    expect(await card.evaluate((element) => element.scrollWidth - element.clientWidth), `no sideways scroll at ${width} px`).toBeLessThanOrEqual(0);
    await card.screenshot({ path: info.outputPath(`reverse-field-${width}.png`), animations: 'disabled' });
  }
  expect(errors).toEqual([]);
});

test('a run without a reverse field says why, and an older run shows no card', async ({ page }) => {
  const card = await openResults(page, 'unavailable');
  await expect(card).toContainText('The magnets are switched off.');
  await expect(card.locator('.reverse-field-shares')).toHaveCount(0);
  await expect(card).not.toContainText('safe or unsafe');

  await page.unrouteAll({ behavior: 'wait' });
  await expect(await openResults(page, 'saved before the check existed')).toHaveCount(0);
});
