import { expect, test, type Page } from './app-test';

const apiUrl = `http://127.0.0.1:${process.env.COILEM_TEST_API_PORT || 58000}`;
const reportId = '0123456789abcdef';
const report = {
  schema_version: 1,
  version: '0.5.12',
  system: 'Darwin',
  python: '3.12',
  part: 'request',
  errors: [{ error: 'RuntimeError', frames: [['backend/geometry.py', 120, 0, 'build']] }],
};

/** Make one ordinary request fail the way an unexpected backend error does. */
async function failUpdates(page: Page, detail: object) {
  await page.route(`${apiUrl}/updates`, (route) => route.fulfill({ status: 500, json: { detail } }));
}

async function serveReport(page: Page, sent: string[], sendStatus: () => number = () => 200) {
  await page.route(`${apiUrl}/crash-reports/${reportId}`, async (route) => {
    if (route.request().method() === 'DELETE') {
      sent.push('discarded');
      await route.fulfill({ json: { discarded: true } });
    } else {
      await route.fulfill({ json: { report, destination: 'https://coilem.com/api/crash-report' } });
    }
  });
  await page.route(`${apiUrl}/crash-reports/${reportId}/send`, async (route) => {
    const status = sendStatus();
    sent.push(`send ${status}`);
    await route.fulfill(status === 200 ? { json: { sent: true } } : { status, json: { detail: { error_code: 'REPORT_NOT_SENT', message: 'x' } } });
  });
}

test('nothing is asked when an error carries no report', async ({ page }) => {
  await failUpdates(page, { error_code: 'UNEXPECTED_ERROR', message: 'coilEM hit a problem it did not expect.' });
  await page.goto('/');

  await expect(page.locator('.logo-version')).toBeVisible();
  await page.waitForTimeout(500);
  await expect(page.locator('.crash-report')).toHaveCount(0);
});

test('an unexpected error asks before sending, and sends only on the click', async ({ page }) => {
  const sent: string[] = [];
  await serveReport(page, sent);
  await failUpdates(page, { error_code: 'UNEXPECTED_ERROR', message: 'coilEM hit a problem it did not expect.', report_id: reportId });
  await page.goto('/');

  const box = page.getByRole('alertdialog', { name: 'Send a crash report' });
  await expect(box).toContainText('coilEM hit a problem it did not expect.');
  expect(sent).toEqual([]);

  await box.getByRole('button', { name: 'What is sent' }).click();
  await expect(box.locator('pre')).toContainText('"backend/geometry.py"');
  await expect(box.locator('pre')).toContainText('"RuntimeError"');
  expect(sent).toEqual([]);

  await box.getByRole('button', { name: 'Send report' }).click();
  await expect(page.locator('.crash-report')).toHaveText('Report sent. Thank you.');
  expect(sent).toEqual(['send 200']);
  await expect(page.locator('.crash-report')).toHaveCount(0, { timeout: 8000 });
});

test('declining sends nothing and forgets the report', async ({ page }) => {
  const sent: string[] = [];
  await serveReport(page, sent);
  await failUpdates(page, { error_code: 'UNEXPECTED_ERROR', message: 'x', report_id: reportId });
  await page.goto('/');

  await page.getByRole('alertdialog').getByRole('button', { name: 'Don’t send' }).click();

  await expect(page.locator('.crash-report')).toHaveCount(0);
  expect(sent).toEqual(['discarded']);
});

test('a report that could not be sent says so and can be tried again', async ({ page }) => {
  const sent: string[] = [];
  let status = 502;
  await serveReport(page, sent, () => status);
  await failUpdates(page, { error_code: 'UNEXPECTED_ERROR', message: 'x', report_id: reportId });
  await page.goto('/');

  const box = page.getByRole('alertdialog');
  await box.getByRole('button', { name: 'Send report' }).click();
  await expect(box.getByRole('alert')).toHaveText('The report could not be sent.');
  status = 200;
  await box.getByRole('button', { name: 'Try again' }).click();

  await expect(page.locator('.crash-report')).toHaveText('Report sent. Thank you.');
  expect(sent).toEqual(['send 502', 'send 200']);
});

test('an unexpected error in a lesson solve is offered too', async ({ page }) => {
  await serveReport(page, []);
  await page.route('**/tutorials/airgap-tax/solve?*', (route) => route.fulfill({
    status: 500,
    json: { detail: { error_code: 'UNEXPECTED_ERROR', message: 'coilEM hit a problem it did not expect.', report_id: reportId } },
  }));
  await page.goto('/tutorials/lesson-2');
  await page.getByRole('radio', { name: /The two airgaps/ }).click();
  // The lab solves its first gap as it opens.
  await page.getByRole('button', { name: 'Next: Airgap Lab →', exact: true }).click();

  await expect(page.getByRole('alertdialog', { name: 'Send a crash report' })).toBeVisible();
});

test('a request the page cancelled itself is not reported as a crash', async ({ page }) => {
  const posted: unknown[] = [];
  await page.route(`${apiUrl}/crash-reports`, async (route) => {
    posted.push(route.request().postDataJSON());
    await route.fulfill({ json: { report_id: reportId } });
  });
  await page.goto('/');
  await expect(page.locator('.logo-version')).toBeVisible();

  // An aborted fetch nobody awaits: its rejection reaches the page's watcher, with a stack.
  await page.evaluate(() => {
    const controller = new AbortController();
    void fetch(window.location.href, { signal: controller.signal });
    controller.abort();
  });
  await page.waitForTimeout(600);

  expect(posted).toHaveLength(0);
  await expect(page.getByRole('alertdialog', { name: 'Send a crash report' })).toHaveCount(0);
});

test('an error in the page is handed to the local backend and offered', async ({ page }) => {
  const posted: { name: string; stack: string }[] = [];
  await page.route(`${apiUrl}/crash-reports`, async (route) => {
    posted.push(route.request().postDataJSON() as { name: string; stack: string });
    await route.fulfill({ json: { report_id: reportId } });
  });
  await page.goto('/');
  await expect(page.locator('.logo-version')).toBeVisible();

  await page.evaluate(() => { setTimeout(() => { throw new TypeError('magnet_width_mm is undefined'); }, 0); });

  await expect(page.getByRole('alertdialog', { name: 'Send a crash report' })).toBeVisible();
  expect(posted).toHaveLength(1);
  expect(posted[0].name).toBe('TypeError');
  // A second error within the minute is not reported again.
  await page.evaluate(() => { setTimeout(() => { throw new TypeError('again'); }, 0); });
  await page.waitForTimeout(400);
  expect(posted).toHaveLength(1);
});
