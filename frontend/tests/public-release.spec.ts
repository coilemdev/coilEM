/** Real local release rehearsal. Requires the documented Python and Rust setup. */
import { mkdir, open, readFile, stat, writeFile } from 'node:fs/promises';
import { dirname } from 'node:path';
import { execFileSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { expect, test, type Page, type TestInfo } from './app-test';
import { checkPerformanceRegressions } from './performance-regressions';
import { configureSection, openSpmExample } from './design-helpers';
import { parseCsv } from '../scripts/csv-test-helpers.mjs';
import { drawingBytes } from '../scripts/field-drawing-bytes.mjs';

const apiUrl = `http://127.0.0.1:${process.env.COILEM_TEST_API_PORT || 58000}`;
const viewportHarness = fileURLToPath(new URL('./viewport-harness.tsx', import.meta.url)).replaceAll('\\', '/');
const landingScreenshot = fileURLToPath(new URL('../test-results/landing-page.png', import.meta.url));
type Excitation = 'sinusoidal' | 'ideal_six_step_120';
type RunRecord = { project_slug: string; run_id: string; status: string };

async function openViewportHarness(page: Page, view: 'mesh' | 'field' | 'mesh-menu' | 'docked-mesh' | 'docked-field' | 'saturated-field' | 'winding' | 'phases' | 'tooth-poles' | 'field-axes' | 'image-playback' | 'pruned-field' | 'losses-unavailable' | 'losses-split' | 'tutorial-scale' | 'horizontal-legend' | 'run-comparison' | 'run-comparison-with-history') {
  await page.route('**/__viewport_test__?*', route => route.fulfill({ contentType: 'text/html', body: `
    <!doctype html><div id="root"></div><script type="module">
    import RefreshRuntime from '/@react-refresh';
    RefreshRuntime.injectIntoGlobalHook(window);
    window.$RefreshReg$ = () => {};
    window.$RefreshSig$ = () => type => type;
    window.__vite_plugin_react_preamble_installed__ = true;
    await import('/@fs/${viewportHarness}');
    </script>` }));
  await page.goto(`/__viewport_test__?view=${view}`);
}

test('winding layout zoom redraws SVG detail and preserves the pointer anchor and pan', async ({ page }, info) => {
  await openViewportHarness(page, 'winding');
  const svg = page.locator('.wl-ring-svg');
  const ring = page.locator('.wl-ring');
  const marker = svg.locator('.wl-ring-marker-disc').first();
  await expect(marker).toBeVisible();
  const before = (await marker.boundingBox())!;
  const initialCenter = { x: before.x + before.width / 2, y: before.y + before.height / 2 };
  // Wheel events report whole CSS pixels; preserve the marker's subpixel offset.
  const anchor = { x: Math.round(initialCenter.x), y: Math.round(initialCenter.y) };
  const zoomedCenter = { x: anchor.x + (initialCenter.x - anchor.x) * 16, y: anchor.y + (initialCenter.y - anchor.y) * 16 };
  const initialBox = await svg.getAttribute('viewBox');
  const initialScale = await svg.evaluate((s: SVGSVGElement) => s.getCTM()!.a);
  await page.mouse.move(anchor.x, anchor.y);
  await page.mouse.wheel(0, -Math.log(16) / 0.0012);
  await expect(page.locator('.public-viewport-nav-controls')).toContainText('16x');
  await expect.poll(() => svg.evaluate((s: SVGSVGElement) => s.getCTM()!.a)).toBeCloseTo(initialScale * 16, 3);
  const center = async () => { const b = (await marker.boundingBox())!; return { x: b.x + b.width / 2, y: b.y + b.height / 2 }; };
  expect(Math.abs((await center()).x - zoomedCenter.x)).toBeLessThan(1.5);
  expect(Math.abs((await center()).y - zoomedCenter.y)).toBeLessThan(1.5);
  await page.mouse.down();
  await page.mouse.move(anchor.x + 60, anchor.y - 30, { steps: 6 });
  await page.mouse.up();
  await expect.poll(async () => (await center()).x).toBeCloseTo(zoomedCenter.x + 60, 0);
  await ring.screenshot({ path: info.outputPath('crisp-winding-zoom.png') });
  await page.getByRole('button', { name: 'Fit winding to view', exact: true }).click();
  await expect(svg).toHaveAttribute('viewBox', initialBox!);
});

test('layout dock highlights, traces and exports the winding', async ({ page }) => {
  await page.goto('/');
  await expect(page.getByRole('status', { name: 'Local backend: ready', exact: true })).toBeVisible();
  // The SPM example: 12 slots, 8 poles, a coil on every other tooth, two paths.
  await openSpmExample(page);
  await page.getByRole('button', { name: 'Show layout view', exact: true }).click();
  const view = page.locator('.public-winding-layout');
  const dock = page.locator('.public-layout-dock-rows');
  await expect(view.locator('.wl-ring-side')).toHaveCount(12);
  await expect(view.locator('.wl-ring-coil')).toHaveCount(6);
  await expect(view.locator('.is-dim')).toHaveCount(0);
  await expect(dock.getByRole('button', { name: 'Highlight the whole winding', exact: true })).toHaveAttribute('aria-pressed', 'true');

  // A phase, then one of its paths, stays lit in the ring and the wiring; the rest dims.
  await dock.getByRole('button', { name: 'Highlight phase A', exact: true }).click();
  await expect(view.locator('.wl-ring-side.is-dim')).toHaveCount(8);
  await expect(view.locator('.wl-ring-coil.is-dim')).toHaveCount(4);
  await expect(view.locator('.wl-wiring-coil-group.is-dim')).toHaveCount(4);
  await dock.getByRole('button', { name: 'Highlight path 2', exact: true }).click();
  await expect(view.locator('.wl-ring-side:not(.is-dim)')).toHaveCount(2);
  await expect(view.locator('.wl-wiring-coil-group:not(.is-dim)')).toHaveCount(1);
  await expect(view.locator('.wl-wiring-coil-group:not(.is-dim) .wl-wiring-coil')).toHaveText('9–10');
  await dock.getByRole('button', { name: 'Highlight the whole winding', exact: true }).click();
  await expect(view.locator('.is-dim')).toHaveCount(0);

  // A coil picked in the wiring is picked in the ring, and named beside it.
  const coilBox = view.getByRole('button', { name: 'Phase A coil in slots 9 and 10', exact: true });
  await coilBox.click();
  await expect(coilBox).toHaveAttribute('aria-pressed', 'true');
  await expect(view.locator('.wl-ring-coil.is-picked')).toHaveCount(1);
  await expect(view.locator('.wl-ring-side.is-picked title')).toHaveText([/^Slot 9: phase A/, /^Slot 10: phase A/]);
  await expect(view.locator('.wl-ring-side.is-dim')).toHaveCount(10);
  await expect(view.locator('.wl-picked')).toContainText('Phase A · coil 1 of 1 in path 2 · slots 9 → 10 · 15 turns');
  // A slot side picked in the ring is picked in the wiring. Its marker sits at its centre.
  const side = view.locator('.wl-ring-side').filter({ has: page.locator('title', { hasText: /^Slot 5: phase C/ }) });
  const marker = (await side.locator('.wl-ring-marker').first().boundingBox())!;
  await page.mouse.click(marker.x + marker.width / 2, marker.y + marker.height / 2);
  await expect(view.getByRole('button', { name: 'Phase C coil in slots 5 and 6', exact: true })).toHaveAttribute('aria-pressed', 'true');
  await expect(coilBox).toHaveAttribute('aria-pressed', 'false');
  await expect(view.locator('.wl-picked')).toContainText('Phase C · coil 1 of 1 in path 1 · slots 5 → 6');
  // The keyboard picks a coil too, and the corner's button lets go of it.
  await coilBox.focus();
  await page.keyboard.press('Enter');
  await expect(coilBox).toHaveAttribute('aria-pressed', 'true');
  await view.getByRole('button', { name: 'Let go of the picked coil', exact: true }).click();
  await expect(view.locator('.is-dim')).toHaveCount(0);
  await expect(view.locator('.wl-picked.is-picked')).toHaveCount(0);

  // Show switches the ring's layers.
  for (const [name, layer, shown] of [
    ['End turns', '.wl-ring-end-turn', 6],
    ['Direction', '.wl-ring-marker', 12],
    ['Slot numbers', '.wl-ring-number', 12],
  ] as const) {
    const toggle = dock.getByRole('button', { name, exact: true });
    await expect(toggle).toHaveAttribute('aria-pressed', 'true');
    await expect(view.locator(layer)).toHaveCount(shown);
    await toggle.click();
    await expect(view.locator(layer)).toHaveCount(0);
    await toggle.click();
    await expect(view.locator(layer)).toHaveCount(shown);
  }
  await expect(view.locator('.wl-ring-order')).toHaveCount(0);
  await dock.getByRole('button', { name: 'Coil order', exact: true }).click();
  await expect(view.locator('.wl-ring-order')).toHaveCount(6);
  await expect(view.locator('.wl-ring-lead')).toHaveCount(0);
  await dock.getByRole('button', { name: 'Leads', exact: true }).click();
  await expect(view.locator('.wl-ring-lead.is-lead')).toHaveCount(6);
  await expect(view.locator('.wl-ring-lead.is-tail')).toHaveCount(6);
  await expect(view.locator('.wl-ring-lead.is-lead title').first()).toHaveText('Phase A lead, path 1: into slot 3');
  await expect(view.locator('.wl-ring-lead.is-tail title').first()).toHaveText('Phase A far end, path 1: out of slot 4 to the star point');

  // The winding's figures, and the winding as a table.
  const figures = dock.getByRole('group', { name: 'Winding numbers', exact: true }).locator('.public-layout-number');
  await expect(figures.filter({ hasText: 'Slots/pole/phase' }).locator('b')).toHaveText('0.5');
  await expect(figures.filter({ hasText: 'k_w' }).locator('b')).toHaveText('0.866');
  await expect(figures.filter({ hasText: 'k_w' }).locator('small')).toHaveText('= k_d 1.000 × k_p 0.866');
  await expect(figures.filter({ hasText: 'Even paths' }).locator('b')).toHaveText('1, 2');
  await expect(figures.filter({ hasText: 'Line-to-line R' }).locator('b')).toHaveText(/Ω$/);
  const pendingDownload = page.waitForEvent('download');
  await dock.getByRole('button', { name: 'Winding table (.csv)', exact: true }).click();
  const download = await pendingDownload;
  expect(download.suggestedFilename()).toBe('coilem-winding-12s-8p.csv');
  const table = (await readFile((await download.path())!, 'utf8')).trimEnd().split('\n');
  expect(table).toEqual([
    'coil,phase,path,order_in_path,go_slot,return_slot,layer,turns,go_side_current',
    '2,A,1,1,3,4,1,15,into page',
    '5,A,2,1,9,10,1,15,into page',
    '1,B,1,1,1,2,1,15,into page',
    '4,B,2,1,7,8,1,15,into page',
    '3,C,1,1,5,6,1,15,into page',
    '6,C,2,1,11,12,1,15,into page',
  ]);
  // The dock's three rows fit the height every Design tab shares.
  expect(await page.locator('.viewport-bottom-bar').evaluate((bar) => bar.scrollHeight <= bar.clientHeight + 1)).toBe(true);
});

test('phase chart is a hard boundary for motor drawing, zoom and pan', async ({ page }, info) => {
  await openViewportHarness(page, 'phases');
  const canvas = page.locator('.motor-canvas');
  await expect(canvas).toBeVisible();
  const box = (await canvas.boundingBox())!;
  const frame = await page.evaluate(([w, h]) => (window as any).viewportTest.phaseDriveFrame(w, h), [box.width, box.height]);
  // Reading the live canvas can switch Chromium to software rasterization on
  // the next redraw. Compare copies so the measurement leaves rendering alone.
  const trackChanges = async (rect: { x: number; y: number; width: number; height: number }) => {
    const diff = await canvas.evaluateHandle((c: HTMLCanvasElement, r) => {
      const x = Math.ceil(r.x), y = Math.ceil(r.y);
      const w = Math.floor(r.width), h = Math.floor(r.height);
      const copy = new OffscreenCanvas(w, h).getContext('2d', { willReadFrequently: true })!;
      copy.globalCompositeOperation = 'copy';
      const pixels = () => {
        copy.drawImage(c, x, y, w, h, 0, 0, w, h);
        return new Uint32Array(copy.getImageData(0, 0, w, h).data.buffer);
      };
      const before = pixels();
      return () => {
        const after = pixels();
        let changed = 0;
        for (let i = 0; i < before.length; i++) if (before[i] !== after[i]) changed++;
        return changed;
      };
    }, rect);
    return () => diff.evaluate(count => count());
  };
  const chart = { ...frame.panel, width: frame.panel.width - 30 };
  const chartChanges = await trackChanges(chart);
  const chartPoint = { x: box.x + frame.panel.x + 30, y: box.y + frame.panel.y + 50 };
  const controls = page.locator('.public-viewport-nav-controls');
  await page.mouse.move(chartPoint.x, chartPoint.y);
  await page.mouse.wheel(0, -Math.log(4) / 0.0012);
  await expect(controls.locator('span[aria-live]')).toHaveText('1x');
  const motorPoint = { x: box.x + frame.motor.x + frame.motor.width / 2, y: box.y + frame.motor.y + frame.motor.height / 2 };
  await page.mouse.move(motorPoint.x, motorPoint.y);
  await page.mouse.wheel(0, -Math.log(8) / 0.0012);
  await expect(controls.locator('span[aria-live]')).toHaveText('8x');
  const panChanges = await trackChanges(frame.motor);
  await page.mouse.down();
  await page.mouse.move(box.x + 10, motorPoint.y + 80, { steps: 10 });
  await page.mouse.up();
  await expect.poll(panChanges).toBeGreaterThan(100);
  // GPU antialiasing can change a single waveform edge pixel after a pan.
  expect(await chartChanges()).toBeLessThanOrEqual(1);
  const motorChanges = await trackChanges(frame.motor);
  await page.mouse.move(chartPoint.x, chartPoint.y);
  await page.mouse.down();
  await page.mouse.move(chartPoint.x + 50, chartPoint.y + 50, { steps: 6 });
  await page.mouse.up();
  // Let a stray drag redraw reach the canvas before checking for movement.
  await page.evaluate(() => new Promise<void>(resolve => requestAnimationFrame(() => requestAnimationFrame(() => resolve()))));
  expect(await motorChanges()).toBe(0);
  await canvas.screenshot({ path: info.outputPath('phase-chart-boundary.png') });
});

test('rotated mesh hit targets follow the rotor and leave stator targets fixed', async ({ page }) => {
  test.setTimeout(45_000);
  await openViewportHarness(page, 'mesh');
  const canvas = page.locator('.motor-canvas');
  await expect(canvas).toBeVisible();
  const box = (await canvas.boundingBox())!;
  // 600px fit => 25.5 px/mm. The rotor centroid [8, 2/3] turns to [317, 504].
  await page.mouse.click(box.x + 317, box.y + 504);
  await expect.poll(() => page.evaluate(() => (window as any).viewportTest.state.selection?.index)).toBe(0);
  await page.mouse.click(box.x + 504, box.y + 283);
  await expect.poll(() => page.evaluate(() => (window as any).viewportTest.state.selection)).toBeNull();
  await page.mouse.click(box.x + 121.5, box.y + 283);
  await expect.poll(() => page.evaluate(() => (window as any).viewportTest.state.selection?.index)).toBe(1);
});

test('field tooth poles reverse on stationary teeth while magnet labels turn with the rotor', async ({ page }) => {
  // Exercise the numerical fallback and hold the next field until the slider has moved.
  await page.context().route('**/fieldPlaybackWorker.ts?*', route => route.fulfill({
    contentType: 'text/javascript',
    body: 'self.onmessage = ({data}) => postMessage({requestId: data.requestId, ok: false});',
  }));
  let releaseFrame!: () => void;
  const blockedFrame = new Promise<void>(resolve => { releaseFrame = resolve; });
  await page.context().route('**/solve/field-frame/tooth-test-*', async route => {
    if (route.request().url().endsWith('tooth-test-180')) await blockedFrame;
    const frame = await page.evaluate(() => (window as any).toothPoleFixture.frame);
    await route.fulfill({ json: { field_line_frame: frame } });
  });
  await openViewportHarness(page, 'tooth-poles');
  await page.getByRole('button', { name: /^Stator-current-only field/ }).click();
  const menu = page.locator('details.public-field-layer-menu');
  await menu.locator('summary').click();
  const teeth = page.locator('.public-field-tooth-pole');
  const magnets = page.locator('.public-field-result-magnet-label');
  const toothToggle = menu.getByRole('button', { name: 'Tooth poles', exact: true });
  const magnetToggle = menu.getByRole('button', { name: 'Magnet labels', exact: true });
  await expect(magnetToggle).toBeDisabled();
  await toothToggle.click();
  await expect(teeth.locator('text')).toHaveText(['N', 'S']);
  await expect(magnets).toHaveCount(0);
  await menu.getByRole('button', { name: 'PM reference', exact: true }).click();
  await magnetToggle.click();
  await expect(magnets).toHaveText(['N']);
  const toothPaths = await teeth.locator('path').evaluateAll(paths => paths.map(path => path.getAttribute('d')));
  const labelAnchors = () => teeth.locator('text').evaluateAll(labels => labels.map(label => {
    const text = label as SVGTextElement;
    const anchor = new DOMPoint(text.x.baseVal[0]?.value ?? 0, text.y.baseVal[0]?.value ?? 0).matrixTransform(text.getScreenCTM()!);
    return [anchor.x, anchor.y];
  }));
  const anchors = await labelAnchors();
  const magnetStart = await magnets.boundingBox();
  await page.evaluate(() => (window as any).toothPoleFixture.positionLink.requestAngle(180));
  // The waveform requests 180° but the 0° frame is still the one on screen.
  await expect.poll(() => page.evaluate(() => (window as any).toothPoleFixture.positionLink.getPlayhead())).toBe(180);
  await expect(teeth.locator('text')).toHaveText(['N', 'S']);
  expect(await magnets.boundingBox()).toEqual(magnetStart);
  releaseFrame();
  await expect(teeth.locator('text')).toHaveText(['S', 'N']);
  // The nearest stator-only solve was actually at 150°.
  await expect(page.locator('.viewport-cad-status')).toContainText('150.0° elec');
  expect(await teeth.locator('path').evaluateAll(paths => paths.map(path => path.getAttribute('d')))).toEqual(toothPaths);
  expect(await labelAnchors()).toEqual(anchors);
  expect(await magnets.boundingBox()).not.toEqual(magnetStart);
  await toothToggle.click();
  await expect(teeth).toHaveCount(0);
  await expect(magnets).toHaveText(['N']);
  await page.getByRole('button', { name: /^Resultant field/ }).click();
  await page.getByRole('button', { name: /^PM-only field/ }).click();
  await menu.locator('summary').click();
  await expect(toothToggle).toBeDisabled();
});

test('the magnifier shows the magnets as the main view does, dimmed as a PM reference', async ({ page }) => {
  await page.context().route('**/solve/field-frame/tooth-test-*', async route => {
    const frame = await page.evaluate(() => (window as any).toothPoleFixture.frame);
    await route.fulfill({ json: { field_line_frame: frame } });
  });
  await openViewportHarness(page, 'tooth-poles');
  await page.getByRole('button', { name: /^Stator-current-only field/ }).click();
  const menu = page.locator('details.public-field-layer-menu');
  await menu.locator('summary').click();
  const loupe = page.locator('.public-field-loupe canvas');
  // Beside the cross that marks the pointer.
  const besidePointer = () => loupe.evaluate((canvas: HTMLCanvasElement) => Array.from(canvas.getContext('2d')!
    .getImageData(Math.round(canvas.width * 0.5 + 6), Math.round(canvas.height * 0.5 + 12), 1, 1).data.slice(0, 3)));
  const whitePixels = () => loupe.evaluate((canvas: HTMLCanvasElement) => {
    const { data } = canvas.getContext('2d')!.getImageData(0, 0, canvas.width, canvas.height);
    let count = 0;
    for (let index = 0; index < data.length; index += 4) if (Math.min(data[index], data[index + 1], data[index + 2]) > 200) count += 1;
    return count;
  });
  const magnetToggle = menu.getByRole('button', { name: /^(PM reference|Magnets)$/ });
  await magnetToggle.click();
  const box = (await page.locator('.public-field-result-magnet').boundingBox())!;
  const pointAtMagnet = () => page.mouse.move(box.x + box.width * 0.5, box.y + box.height * 0.25);
  await magnetToggle.click();
  await expect(page.locator('.public-field-result-magnet')).toHaveCount(0);
  await pointAtMagnet();
  await expect(loupe).toHaveAttribute('data-render-mode', 'exact');
  // This mesh leaves the magnet's place empty: the magnifier's own background.
  const field = [11, 13, 18];
  await expect.poll(besidePointer).toEqual(field);
  const tinted = (opacity: number) => [239, 68, 68].map((red, channel) => Math.round(field[channel] * (1 - opacity) + red * opacity));
  const differs = async (expected: number[]) => (await besidePointer()).reduce((most, value, channel) => Math.max(most, Math.abs(value - expected[channel])), 0);
  await magnetToggle.click();
  await pointAtMagnet();
  await expect.poll(() => differs(tinted(0.4 * 0.86))).toBeLessThanOrEqual(2);
  const unlabelled = await whitePixels();
  await menu.getByRole('button', { name: 'Magnet labels', exact: true }).click();
  await page.getByRole('button', { name: /^Resultant field/ }).click();
  await pointAtMagnet();
  await expect.poll(whitePixels).toBeGreaterThan(unlabelled + 20);
  // The label's outline can cover the sampled pixel, depending on the system's font.
  await menu.locator('summary').click();
  await menu.getByRole('button', { name: 'Magnet labels', exact: true }).click();
  await pointAtMagnet();
  await expect.poll(whitePixels).toBeLessThanOrEqual(unlabelled + 20);
  await expect.poll(async () => { const [red, , blue] = await besidePointer(); return red - blue; }).toBeGreaterThan(120);
});

test('combined multipole field shows one aligned axis arrow per source as the rotor turns', async ({ page }) => {
  await page.context().route('**/solve/field-frame/tooth-test-*', async route => {
    const frame = await page.evaluate(() => (window as any).toothPoleFixture.frame);
    await route.fulfill({ json: { field_line_frame: frame } });
  });
  await openViewportHarness(page, 'field-axes');
  await page.getByRole('button', { name: /^Stator-current-only field/ }).click();
  await page.getByRole('button', { name: /^PM-only field/ }).click();
  const axes = page.locator('.public-field-axes');
  const alignedRays = async () => {
    const rays: string[] = [];
    for (const source of ['pm', 'stator']) {
      const arrow = axes.locator(`.public-field-axis.is-${source}`);
      await expect(arrow).toHaveCount(1);
      const ray = axes.locator(`.public-field-axis-ray.is-${source}`);
      const end = await ray.evaluate((path: SVGPathElement) => {
        const point = path.getPointAtLength(path.getTotalLength());
        return { x: point.x, y: point.y };
      });
      const shaft = await arrow.locator('.public-field-axis-shaft').evaluate((path: SVGPathElement) => {
        const start = path.getPointAtLength(0);
        const tip = path.getPointAtLength(path.getTotalLength());
        return { x: start.x, y: start.y, angle: Math.atan2(tip.y, tip.x) };
      });
      expect(shaft.x).toBeCloseTo(end.x, 4);
      expect(shaft.y).toBeCloseTo(end.y, 4);
      expect(shaft.angle).toBeCloseTo(Math.atan2(end.y, end.x), 4);
      rays.push((await ray.getAttribute('d'))!);
    }
    return rays;
  };
  const first = await alignedRays();
  const arrows = page.getByRole('button', { name: 'Field arrows', exact: true });
  const field = page.getByRole('img', { name: /^Solved / });
  await arrows.click();
  await expect(field).toHaveAccessibleName(/stator field arrows in amber and PM field arrows in cyan/);
  expect(await alignedRays()).toEqual(first);
  await arrows.click();
  await expect(field).not.toHaveAccessibleName(/stator field arrows in amber/);
  await page.evaluate(() => (window as any).toothPoleFixture.positionLink.requestAngle(180));
  await expect(page.locator('.viewport-cad-status')).toContainText('180.0° elec');
  const second = await alignedRays();
  expect(second[0]).not.toBe(first[0]);
  expect(second[1]).not.toBe(first[1]);
});

test('field compositions remember their arrow densities after switching and playback', async ({ page }) => {
  await page.route('**/solve/field-frame/tooth-test-*', async route => {
    const frame = await page.evaluate(() => (window as any).toothPoleFixture.frame);
    await route.fulfill({ json: { field_line_frame: frame } });
  });
  await openViewportHarness(page, 'field-axes');
  await page.getByRole('button', { name: 'Field arrows', exact: true }).click();
  const pm = page.getByRole('button', { name: /^PM-only field/ });
  const stator = page.getByRole('button', { name: /^Stator-current-only field/ });
  const resultant = page.getByRole('button', { name: /^Resultant field/ });
  const density = (name: string) => page.getByRole('button', { name: `${name} arrow density`, exact: true });
  const expectDensity = async (name: string) => {
    await expect(density(name)).toBeEnabled();
    await expect(density(name)).toHaveAttribute('aria-pressed', 'true');
  };
  await expectDensity('Medium');
  await density('High').click();
  await pm.click();
  await expectDensity('Medium');
  await density('Low').click();
  await stator.click();
  await expectDensity('Low');
  await density('High').click();
  await pm.click();
  await expectDensity('Medium');
  await pm.click();
  await expectDensity('High');
  await stator.click();
  await expectDensity('Low');
  await page.getByRole('button', { name: 'Play field clockwise' }).click();
  await expect(density('Medium')).toHaveAttribute('aria-pressed', 'true');
  await expect(density('High')).toBeDisabled();
  await page.getByRole('button', { name: 'Pause clockwise field playback' }).click();
  await expectDensity('Low');
  await resultant.click();
  await expectDensity('High');
});

test('zoomed field playback without its elements uses its raster in both the viewport and magnifier, then restores exact detail', async ({ page }) => {
  await page.context().route('**/solve/field-frame/tooth-test-*', async route => {
    const frame = await page.evaluate(() => (window as any).toothPoleFixture.frame);
    await route.fulfill({ json: { field_line_frame: frame } });
  });
  await openViewportHarness(page, 'tooth-poles');
  const canvas = page.getByRole('img', { name: /^Solved / });
  await page.getByRole('button', { name: 'Phases', exact: true }).click();
  const waveform = page.locator('.public-field-drive-panel');
  await expect(waveform).toBeVisible();
  await expect(waveform).toHaveAccessibleName(/Outside solved sweep/);
  await page.getByRole('button', { name: 'Zoom in', exact: true }).click();
  await page.getByRole('button', { name: 'Field arrows', exact: true }).click();
  await expect(canvas).toHaveAttribute('data-render-mode', 'vector-detail');
  await waveform.evaluate((canvas: HTMLCanvasElement) => {
    const context = canvas.getContext('2d')!;
    const clearRect = context.clearRect.bind(context);
    canvas.dataset.paints = '0';
    context.clearRect = (...rect) => {
      canvas.dataset.paints = String(Number(canvas.dataset.paints) + 1);
      clearRect(...rect);
    };
  });
  const high = page.getByRole('button', { name: 'High arrow density' });
  await high.click();
  await expect(high).toHaveAttribute('aria-pressed', 'true');
  // Changing the arrows leaves the phase currents and chart layout unchanged.
  await expect(waveform).toHaveAttribute('data-paints', '0');
  await page.getByRole('button', { name: 'Play field clockwise' }).click();
  await expect(canvas).toHaveAttribute('data-render-mode', 'playback-raster');
  await expect(page.getByRole('button', { name: 'Medium arrow density' })).toHaveAttribute('aria-pressed', 'true');
  await expect(high).toBeDisabled();
  await page.locator('.public-field-result-canvas').hover();
  await expect(page.locator('.public-field-loupe canvas')).toHaveAttribute('data-render-mode', 'playback-raster');
  await expect.poll(() => waveform.getAttribute('data-paints').then(Number)).toBeGreaterThan(0);
  await page.getByRole('button', { name: 'Pause clockwise field playback' }).click();
  await expect(canvas).toHaveAttribute('data-render-mode', 'vector-detail');
  await expect(high).toHaveAttribute('aria-pressed', 'true');
  await expect(page.locator('.public-field-loupe canvas')).toHaveAttribute('data-render-mode', 'exact');
});

async function openImagePlaybackHarness(page: Page, missingImage?: string) {
  const layers = await page.evaluate(() => {
    const canvas = document.createElement('canvas');
    canvas.width = canvas.height = 32;
    const png = () => canvas.toDataURL('image/png').split(',')[1];
    const clear = png();
    const context = canvas.getContext('2d')!;
    context.fillStyle = '#f04080';
    context.fillRect(0, 0, 32, 32);
    const heat = png();
    const arrow = (rotated: boolean) => {
      context.clearRect(0, 0, 32, 32);
      context.save();
      if (rotated) { context.translate(32, 32); context.rotate(Math.PI); }
      context.fillStyle = 'rgba(0,0,0,.5)';
      context.fillRect(4, 8, 24, 12);
      context.fillStyle = 'white';
      context.fillRect(4, 12, 24, 4);
      context.fillRect(20, 8, 4, 12);
      context.fillStyle = 'black';
      context.fillRect(4, 8, 4, 12);
      context.fillRect(24, 8, 4, 12);
      context.restore();
      return png();
    };
    return { clear, heat, forward: arrow(false), reversed: arrow(true) };
  });
  const images: string[] = [];
  const values: number[] = [];
  await page.route('**/solve/playback-frame/image-test-*', async route => {
    const id = route.request().url().split('/').pop()!;
    images.push(id);
    if (id === missingImage) return route.fulfill({ status: 404 });
    const index = Number(id.split('-')[2]);
    const png = id.endsWith('-pm-arrows') ? (index % 2 === 0 ? layers.forward : layers.reversed)
      : id.endsWith('-arrows') ? layers.reversed : id.endsWith('-heat') ? layers.heat : layers.clear;
    await route.fulfill({ contentType: 'image/png', body: Buffer.from(png, 'base64') });
  });
  await page.route('**/solve/field-frame/image-test-*-values', async route => {
    const index = Number(route.request().url().match(/image-test-(\d+)-values/)![1]);
    values.push(index);
    const frame = await page.evaluate(() => (window as any).imagePlaybackFixture.frame);
    await route.fulfill({ json: { field_line_frame: { ...frame, angle_deg: index * 15 } } });
  });
  await openViewportHarness(page, 'image-playback');
  return { images, values };
}

test('enabling field layers at the same position loads and displays the missing images', async ({ page }) => {
  const { images, values } = await openImagePlaybackHarness(page);
  const flux = page.getByRole('button', { name: 'Flux density', exact: true });
  const arrows = page.getByRole('button', { name: 'Field arrows', exact: true });
  await flux.click();
  await expect(arrows).toHaveAttribute('aria-pressed', 'false');
  await page.evaluate(() => (window as any).imagePlaybackFixture.positionLink.requestAngle(150));
  await expect.poll(() => values.includes(10)).toBe(true);
  const layerWasFetched = (layer: string) => images.includes(`image-test-10-${layer}`);
  await expect.poll(() => layerWasFetched('mesh')).toBe(true);
  expect(layerWasFetched('heat')).toBe(false);
  expect(layerWasFetched('arrows')).toBe(false);

  const canvas = page.getByRole('img', { name: /^Solved / });
  const centerColor = () => canvas.evaluate((c: HTMLCanvasElement) =>
    Array.from(c.getContext('2d')!.getImageData(Math.floor(c.width / 2), Math.floor(c.height / 2), 1, 1).data));
  await flux.click();
  await expect.poll(() => layerWasFetched('heat')).toBe(true);
  await expect.poll(centerColor).toEqual([240, 64, 128, 255]);
  expect(layerWasFetched('arrows')).toBe(false);
  await arrows.click();
  await expect.poll(() => layerWasFetched('arrows')).toBe(true);
  await expect(page.locator('.viewport-cad-status')).toHaveText(/^150\.0° elec/);
});

test('the magnifier rests on slot 1 from the playback image when a zoomed view leaves it out', async ({ page }) => {
  await openImagePlaybackHarness(page);
  const canvas = page.getByRole('img', { name: /^Solved / });
  for (let step = 0; step < 8; step += 1) await page.getByRole('button', { name: 'Zoom in', exact: true }).click();
  await page.getByRole('button', { name: 'Play field clockwise' }).click();
  await expect(canvas).toHaveAttribute('data-render-mode', 'playback-raster');
  await page.mouse.move(1500, 900);
  const loupe = page.locator('.public-field-loupe');
  await expect(loupe.locator('small')).toContainText('Slot 1');
  // Slot 1 is past the view's right edge here, so a copy of the view would be empty.
  await expect.poll(() => loupe.locator('canvas').evaluate((c: HTMLCanvasElement) =>
    Array.from(c.getContext('2d')!.getImageData(Math.floor(c.width / 2), Math.floor(c.height / 2), 1, 1).data)))
    .toEqual([240, 64, 128, 255]);
});

test('a zoomed view and the magnifier play the solved elements once the whole loop is loaded', async ({ page }) => {
  const { values } = await openImagePlaybackHarness(page);
  const requested: number[] = [];
  let last: (() => void) | null = null;
  await page.context().route('**/solve/field-frame/image-test-*-values/drawing?*', async route => {
    requested.push(Number(route.request().url().match(/image-test-(\d+)-values/)![1]));
    expect(route.request().url()).toContain('composition=frame');
    // Above 2 T, so its magenta cannot be mistaken for the images' pink.
    const body = Buffer.from(drawingBytes({
      nodes: [[-10, -10], [10, -10], [10, 10], [-10, 10]], triangles: [[0, 1, 2], [0, 2, 3]],
      b: [2.5, 2.5], bx: [2.5, 2.5], by: [0, 0], levels: [[[-10, -6, 10, -6, 2.5]]],
    }));
    if (requested.length === 12) await new Promise<void>(resolve => { last = resolve; });
    await route.fulfill({ contentType: 'application/octet-stream', body });
  });
  const canvas = page.getByRole('img', { name: /^Solved / });
  const loupe = page.locator('.public-field-loupe canvas');
  const center = (target: typeof canvas) => target.evaluate((c: HTMLCanvasElement) =>
    Array.from(c.getContext('2d')!.getImageData(Math.floor(c.width / 2), Math.floor(c.height * 0.42), 1, 1).data));
  const image = [240, 64, 128, 255], element = [244, 60, 245, 255];
  for (let step = 0; step < 3; step += 1) await page.getByRole('button', { name: 'Zoom in', exact: true }).click();
  await expect(canvas).toHaveAttribute('data-render-mode', 'vector-detail');
  expect(requested).toHaveLength(0);
  const exactRequests = values.length;
  await page.getByRole('button', { name: 'Play field clockwise' }).click();
  // One position is still missing: both keep to the images rather than change back and forth.
  await expect.poll(() => last !== null).toBe(true);
  await expect.poll(() => requested.length).toBeGreaterThan(12);
  await expect(canvas).toHaveAttribute('data-render-mode', 'playback-raster');
  await expect(loupe).toHaveAttribute('data-render-mode', 'playback-raster');
  await expect.poll(() => center(canvas)).toEqual(image);
  last!();
  await expect(canvas).toHaveAttribute('data-render-mode', 'playback-elements');
  await expect(loupe).toHaveAttribute('data-render-mode', 'playback-elements');
  await expect.poll(() => center(canvas)).toEqual(element);
  await expect.poll(() => center(loupe)).toEqual(element);
  expect(new Set(requested).size).toBe(requested.length);
  expect(values).toHaveLength(exactRequests);
  // At the full view the image is not enlarged, so it is shown again.
  await page.getByRole('button', { name: /^Fit .* to view$/ }).click();
  await expect(canvas).toHaveAttribute('data-render-mode', 'playback-raster');
  await expect(loupe).toHaveAttribute('data-render-mode', 'playback-elements');
  const loaded = requested.length;
  await page.getByRole('button', { name: 'Zoom in', exact: true }).click();
  await page.getByRole('button', { name: 'Pause clockwise field playback' }).click();
  await expect(canvas).toHaveAttribute('data-render-mode', 'vector-detail');
  await expect(loupe).toHaveAttribute('data-render-mode', 'exact');
  await page.getByRole('button', { name: 'Play field clockwise' }).click();
  await expect(canvas).toHaveAttribute('data-render-mode', 'playback-elements');
  expect(requested).toHaveLength(loaded);
});

async function checkPmArrowPlayback(page: Page) {
  const { images } = await openImagePlaybackHarness(page);
  const speed = page.getByRole('spinbutton', { name: 'Playback speed (RPM)' });
  await speed.fill('0.5');
  await speed.press('Enter');
  await page.getByRole('button', { name: /^PM-only field/ }).click();
  const arrows = page.getByRole('button', { name: 'Field arrows', exact: true });
  await arrows.click();
  const canvas = page.getByRole('img', { name: /^Solved / });
  const colors = () => canvas.evaluate((c: HTMLCanvasElement) => {
    const context = c.getContext('2d')!;
    const pixel = (heightFraction: number, offsetX = 0) => Array.from(context.getImageData(
      Math.floor(c.width / 2 + c.height * offsetX), Math.floor(c.height * heightFraction), 1, 1,
    ).data).slice(0, 3);
    return [pixel(0.45), pixel(0.55), pixel(0.5, -0.28), pixel(0.25)];
  });
  // Reference colours from the original multiply / destination-in tint over this pink
  // heatmap. Both the opaque black outline and its antialiased edge must survive decoding.
  const cyan = [94, 211, 243], edge = [144, 85, 125], black = [0, 0, 0], heat = [240, 64, 128];
  await expect.poll(colors).toEqual([cyan, edge, black, heat]);
  expect(images.filter(id => id === 'image-test-0-pm-arrows')).toHaveLength(1);
  await page.getByRole('button', { name: 'Play field clockwise' }).click();
  await expect.poll(colors).toEqual([cyan, edge, black, heat]);
  await expect(page.locator('.viewport-cad-status')).toHaveText(/^15\.0° elec/);
  await expect.poll(colors).toEqual([edge, cyan, black, heat]);
  await page.getByRole('button', { name: 'Pause clockwise field playback' }).click();
  await arrows.click();
  await expect.poll(colors).toEqual([heat, heat, heat, heat]);
}

test('PM-only playback follows its own arrow images and preserves their outline and transparent background', async ({ page }) => {
  await checkPmArrowPlayback(page);
});

for (const failure of ['construction blocked', 'worker error'] as const) {
  test(`PM-only playback falls back and releases resources with ${failure}`, async ({ page }) => {
    await page.addInitScript(mode => {
      const state = { attempted: 0, started: 0, terminated: 0, bitmaps: [] as ImageBitmap[] };
      Object.assign(window, { fallbackResources: state });
      window.Worker = class extends Worker {
        constructor(url: string | URL, options?: WorkerOptions) {
          state.attempted++;
          if (mode === 'construction blocked') throw new DOMException('Worker blocked', 'SecurityError');
          super(url, options);
          state.started++;
        }
        terminate() { state.terminated++; super.terminate(); }
      };
      window.createImageBitmap = new Proxy(window.createImageBitmap, {
        async apply(original, context, args) {
          const bitmap = await Reflect.apply(original, context, args);
          state.bitmaps.push(bitmap);
          return bitmap;
        },
      });
    }, failure);
    if (failure === 'worker error') {
      await page.route('**/fieldPlaybackWorker.ts?*', route => route.fulfill({
        contentType: 'text/javascript', body: "self.onmessage = () => { throw new Error('Worker failed'); };",
      }));
    }
    await checkPmArrowPlayback(page);
    const resources = () => page.evaluate(() => {
      const { attempted, started, terminated, bitmaps } = (window as any).fallbackResources;
      return { attempted, started, terminated, openBitmaps: bitmaps.filter((bitmap: ImageBitmap) => bitmap.width > 0).length };
    });
    const before = await resources();
    expect(before.attempted).toBeGreaterThan(0);
    if (failure === 'worker error') expect(before.terminated).toBeGreaterThan(0);
    else expect(before.started).toBe(0);
    expect(before.openBitmaps).toBeGreaterThan(0);
    await page.evaluate(() => (window as any).viewportTest.renderMesh(0));
    await expect.poll(resources).toEqual({ ...before, terminated: before.started, openBitmaps: 0 });
  });
}

test('image playback reloads an evicted raster even when its numerical frame was inspected', async ({ page }) => {
  const { images, values } = await openImagePlaybackHarness(page);
  const canvas = page.getByRole('img', { name: /^Solved / });
  const frameZeroLoads = () => images.filter(id => id === 'image-test-0-base').length;
  await page.getByRole('button', { name: 'Zoom in', exact: true }).click();
  await expect(canvas).toHaveAttribute('data-render-mode', 'vector-detail');
  expect(values).toContain(0);
  // Distant positions and their scrub neighbours displace frame zero's image.
  // Only the three inspected numerical frames are cached.
  for (const index of [10, 17]) {
    await page.evaluate(angle => (window as any).imagePlaybackFixture.positionLink.requestAngle(angle), index * 15);
    await expect.poll(() => values.includes(index)).toBe(true);
    await expect.poll(() => images.includes(`image-test-${index + 3}-base`)).toBe(true);
    await expect(canvas).toHaveAttribute('data-render-mode', 'vector-detail');
  }
  expect(frameZeroLoads()).toBe(1);
  // Playback keeps moving, so a poll of the status can miss the moment it reads 0.0° on a
  // slow runner. Record every status the page shows instead.
  await page.evaluate(() => {
    const status = document.querySelector('.viewport-cad-status')!;
    const seen: string[] = [];
    (window as any).statusSeen = seen;
    new MutationObserver(() => seen.push(status.textContent ?? '')).observe(status, { childList: true, characterData: true, subtree: true });
  });
  await page.getByRole('button', { name: 'Play field clockwise' }).click();
  await expect.poll(frameZeroLoads).toBeGreaterThan(1);
  await expect.poll(() => page.evaluate(() => ((window as any).statusSeen as string[]).some(text => /^0\.0° elec/.test(text)))).toBe(true);
  await expect(canvas).toHaveAttribute('data-render-mode', 'playback-raster');
  expect(values.filter(index => index === 0)).toHaveLength(1);
});

test('a missing playback image uses its numerical frame and playback continues', async ({ page }) => {
  const missingImage = 'image-test-0-base';
  const { images, values } = await openImagePlaybackHarness(page, missingImage);
  const canvas = page.getByRole('img', { name: /^Solved / });
  await expect(canvas).toHaveAttribute('data-render-mode', 'prepared-raster');
  expect(values).toContain(0);
  await page.getByRole('button', { name: 'Play field clockwise' }).click();
  await expect(canvas).toHaveAttribute('data-render-mode', 'playback-raster');
  await page.getByRole('button', { name: 'Pause clockwise field playback' }).click();
  await page.evaluate(() => (window as any).imagePlaybackFixture.positionLink.requestAngle(0));
  await expect(canvas).toHaveAttribute('data-render-mode', 'prepared-raster');
  expect(images.filter(id => id === missingImage)).toHaveLength(1);
});

test('a zoomed rotor retains elements that rotate into view and reuses bounded bitmaps', async ({ page }) => {
  test.setTimeout(45_000);
  await page.addInitScript(() => {
    const original = document.createElement.bind(document);
    (window as any).testCanvases = [];
    document.createElement = ((...args: Parameters<typeof document.createElement>) => {
      const element = original(...args);
      if (args[0] === 'canvas') (window as any).testCanvases.push(element);
      return element;
    }) as typeof document.createElement;
  });
  await openViewportHarness(page, 'mesh');
  await page.waitForFunction(() => Boolean((window as any).viewportTest));
  await page.evaluate(() => (window as any).viewportTest.renderMesh(90, 400, 800, true));
  const canvas = page.locator('.motor-canvas');
  await expect(canvas).toHaveJSProperty('height', 800);
  for (let step = 0; step < 4; step += 1) await page.getByRole('button', { name: 'Zoom in', exact: true }).click();
  // At 1.25^4 zoom, this triangle is clipped at 0° but belongs inside the view at 90°.
  await expect.poll(() => canvas.evaluate((surface: HTMLCanvasElement) => {
    const pixel = surface.getContext('2d')!.getImageData(228, 732, 1, 1).data;
    return pixel[0];
  })).toBeGreaterThan(35);
  // At overview zoom the bounded rotor bitmap must be reused across angles.
  const zoomIn = page.getByRole('button', { name: 'Zoom in', exact: true });
  for (let step = 0; step < 5 && await zoomIn.isEnabled(); step += 1) await zoomIn.click();
  const surfacesBefore = await page.evaluate(() => (window as any).testCanvases.length);
  await page.evaluate(async () => {
    for (const angle of [100, 120, 160, 200, 250]) {
      (window as any).viewportTest.renderMesh(angle, 400, 800, true);
      await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
    }
  });
  expect(await page.evaluate(() => (window as any).testCanvases.length)).toBe(surfacesBefore);
  const rotorBitmap = await page.evaluate(() => {
    const surface = (window as any).testCanvases.at(-1) as HTMLCanvasElement;
    return { width: surface.width, height: surface.height };
  });
  expect(rotorBitmap.width).toBe(2048);
  expect(rotorBitmap.height).toBe(2048);
});

for (const view of ['mesh', 'docked-field'] as const) {
  test(`${view} supports deep inspection zoom with anchored element picking and panning`, async ({ page }) => {
    test.setTimeout(45_000);
    await openViewportHarness(page, view);
    const canvas = page.locator(view === 'mesh' ? '.motor-canvas' : '.public-field-result-canvas > canvas');
    await expect(canvas).toBeVisible();
    const box = (await canvas.boundingBox())!;
    const dimensions = await canvas.evaluate((c: HTMLCanvasElement) => [c.width, c.height]);
    const unitScale = Math.min(box.width, box.height) * (0.85 * 1.05) / 21;
    // Rotor centroid: rotated 90 degrees in the mesh fixture, unrotated in the field.
    const anchor = view === 'mesh'
      ? { x: box.x + 317, y: box.y + 504 }
      : { x: box.x + box.width / 2 + 8 * unitScale, y: box.y + box.height / 2 - (2 / 3) * unitScale };
    await page.mouse.move(anchor.x, anchor.y);
    await page.mouse.wheel(0, -Math.log(128) / 0.0012);
    const controls = page.locator('.public-viewport-nav-controls');
    await expect(controls).toContainText('128x');
    const inspectAt = async (x: number, y: number) => {
      if (view === 'mesh') {
        await page.mouse.click(x, y);
        await expect.poll(() => page.evaluate(() => (window as any).viewportTest.state.selection?.index)).toBe(0);
      } else {
        await page.mouse.move(x + 1, y + 1);
        await expect(page.locator('.public-run-field-data-slot .public-field-probe')).toContainText('1.000 T');
      }
    };
    await inspectAt(anchor.x, anchor.y);
    await page.mouse.move(anchor.x, anchor.y);
    await page.mouse.down();
    await page.mouse.move(anchor.x + 60, anchor.y - 30, { steps: 6 });
    await page.mouse.up();
    await inspectAt(anchor.x + 60, anchor.y - 30);
    const zoomIn = controls.getByRole('button', { name: 'Zoom in', exact: true });
    await expect(zoomIn).toBeEnabled();
    for (let step = 0; step < 4; step += 1) await zoomIn.click();
    await expect(controls).toContainText('256x');
    await expect(zoomIn).toBeDisabled();
    expect(await canvas.evaluate((c: HTMLCanvasElement) => [c.width, c.height])).toEqual(dimensions);
    await controls.locator('button.is-fit').click();
    await expect(controls.locator('span[aria-live]')).toHaveText('1x');
    await expect(zoomIn).toBeEnabled();
  });
}

for (const view of ['mesh-menu', 'field'] as const) {
  test(`${view} More menu anchors to its button and dismisses outside`, async ({ page }, info) => {
    test.setTimeout(45_000);
    await openViewportHarness(page, view);
    const menu = page.locator('details.public-field-layer-menu');
    const summary = menu.locator('summary');
    await summary.click();
    const panel = menu.locator('.public-field-layer-controls');
    await expect(panel).toBeVisible();
    await expect.poll(async () => {
      const buttonBox = (await summary.boundingBox())!;
      const panelBox = (await panel.boundingBox())!;
      return Math.abs(panelBox.x - buttonBox.x) + Math.abs(panelBox.y + panelBox.height + 8 - buttonBox.y);
    }).toBeLessThan(3);
    await page.screenshot({ path: info.outputPath(`${view}-menu.png`) });
    if (view === 'field') {
      await expect(menu.getByRole('button', { name: 'Magnifier', exact: true })).toHaveAttribute('aria-pressed', 'true');
      await expect(menu.getByRole('button', { name: 'Mesh', exact: true })).toHaveAttribute('aria-pressed', 'true');
    }
    await menu.getByRole('button', { name: 'Magnifier', exact: true }).click();
    await expect(menu).toHaveAttribute('open', '');
    await page.mouse.click(20, 20);
    await expect(menu).not.toHaveAttribute('open', '');
    await summary.click();
    await page.keyboard.press('Escape');
    await expect(menu).not.toHaveAttribute('open', '');
    if (view === 'field') {
      await expect(page.getByRole('button', { name: 'Flux density', exact: true })).toHaveAttribute('aria-pressed', 'true');
      await expect(page.getByRole('button', { name: 'Field arrows', exact: true })).toHaveAttribute('aria-pressed', 'false');
      await expect(page.locator('.public-field-result-legend')).not.toContainText('solved elements');
      // The scale is a vertical strip at the right edge, beside the plot.
      expect(await page.locator('.public-field-scale > i').evaluate(element => element.getBoundingClientRect().height)).toBeGreaterThan(100);
      await page.getByRole('button', { name: 'Field arrows', exact: true }).click();
      await expect(page.getByRole('button', { name: 'Field arrows', exact: true })).toHaveAttribute('aria-pressed', 'true');
    }
  });
}

for (const source of ['mesh', 'field'] as const) {
  test(`${source} magnifier stays in the analysis rail and follows its width`, async ({ page }, info) => {
    test.setTimeout(45_000);
    await openViewportHarness(page, `docked-${source}`);
    const magnifierToggle = source === 'mesh'
      ? page.getByRole('button', { name: 'Toggle mesh magnifier' })
      : page.getByRole('button', { name: 'Magnifier', exact: true });
    if (source === 'field') await page.locator('.public-field-layer-menu summary').click();
    if (source === 'mesh') await magnifierToggle.click();
    else await expect(magnifierToggle).toHaveAttribute('aria-pressed', 'true');
    if (source === 'field') await page.mouse.click(20, 20);
    const panel = page.locator('.public-run-magnifier-slot .public-field-loupe');
    await expect(panel).toBeVisible();
    const before = (await panel.boundingBox())!;
    expect(before.height).toBe(240);
    expect(before.width).toBeGreaterThan(300);
    // Off the motor, or before the first hover, the panel shows slot 1 and never an empty picture.
    const drawnPixels = () => panel.locator('canvas').evaluate((canvas: HTMLCanvasElement) => {
      const { data } = canvas.getContext('2d')!.getImageData(0, 0, canvas.width, canvas.height);
      let count = 0;
      for (let index = 0; index < data.length; index += 4) if (data[index] + data[index + 1] + data[index + 2] > 90) count += 1;
      return count;
    });
    const caption = panel.locator('small');
    await expect(caption).toContainText('Slot 1');
    await expect(panel.locator('p')).toHaveCount(0);
    await expect.poll(drawnPixels).toBeGreaterThan(200);
    const sourceCanvas = source === 'mesh' ? page.locator('.motor-canvas') : page.locator('.public-field-result-canvas > canvas');
    const view = (await sourceCanvas.boundingBox())!;
    await page.mouse.move(view.x + view.width * 0.75, view.y + view.height / 2);
    await expect(caption).toHaveCount(0);
    await page.mouse.move(view.x + 20, view.y + 20);
    await expect(caption).toContainText('Slot 1');
    await expect.poll(drawnPixels).toBeGreaterThan(200);
    expect(await panel.boundingBox()).toEqual(before);
    // Leaving the source retains the inspected image and its fixed panel.
    await page.mouse.move(1500, 900);
    await expect(panel).toBeVisible();
    expect(await panel.boundingBox()).toEqual(before);
    await page.locator('.public-run-plan').evaluate(element => {
      element.style.width = '440px'; element.style.minWidth = '440px'; element.style.transition = 'none';
    });
    await expect.poll(async () => (await panel.boundingBox())!.width).toBeGreaterThan(before.width + 70);
    await expect.poll(() => panel.locator('canvas').evaluate(canvas => Math.abs(canvas.width / canvas.clientWidth - Math.min(devicePixelRatio, 2)))).toBeLessThan(0.01);
    expect((await panel.boundingBox())!.height).toBe(240);
    await page.screenshot({ path: info.outputPath(`${source}-docked-magnifier.png`) });
    // The magnifier belongs to the rail's normal scroll flow, above Analysis.
    const unscrolled = (await panel.boundingBox())!;
    await page.locator('.public-run-plan-scroll').evaluate(element => { element.scrollTop = 120; });
    await expect.poll(async () => (await panel.boundingBox())!.y).toBeLessThan(unscrolled.y - 100);
    if (source === 'field') await page.locator('.public-field-layer-menu summary').click();
    await magnifierToggle.click();
    await expect(panel).toHaveCount(0);
  });
}

test('selected airgap rings are also drawn in the field magnifier', async ({ page }, info) => {
  test.setTimeout(45_000);
  await openViewportHarness(page, 'docked-field');
  const menu = page.locator('.public-field-layer-menu');
  await menu.locator('summary').click();
  const airgap = menu.getByRole('button', { name: 'Airgap', exact: true });
  await airgap.click();
  const ring = page.locator('.public-field-result-airgap-overlay circle:not(.is-halo)').last();
  const bounds = (await ring.boundingBox())!;
  await page.keyboard.press('Escape');
  await page.mouse.move(bounds.x + bounds.width, bounds.y + bounds.height / 2);
  const magnifier = page.locator('.public-run-magnifier-slot canvas');
  const cyanPixels = () => magnifier.evaluate((canvas: HTMLCanvasElement) => {
    const pixels = canvas.getContext('2d')!.getImageData(0, 0, canvas.width, canvas.height).data;
    let count = 0;
    for (let index = 0; index < pixels.length; index += 4) {
      if (pixels[index] < 180 && pixels[index + 1] > 190 && pixels[index + 2] > 210) count += 1;
    }
    return count;
  });
  await expect.poll(cyanPixels).toBeGreaterThan(10);
  await page.screenshot({ path: info.outputPath('magnified-airgap.png') });
  await menu.locator('summary').click();
  await airgap.click();
  await expect.poll(cyanPixels).toBe(0);
});

test('heavy steel saturation uses red readout text and border while the knee remains yellow', async ({ page }, info) => {
  await openViewportHarness(page, 'saturated-field');
  const readout = page.locator('.public-run-field-data-slot .public-field-probe');
  const box = (await page.locator('.public-field-result-canvas > canvas').boundingBox())!;
  const scale = Math.min(box.width, box.height) * (0.85 * 1.05) / 21;
  const hover = async (xMm: number) => page.mouse.move(box.x + box.width / 2 + xMm * scale, box.y + box.height / 2 - (2 / 3) * scale);
  await hover(8);
  await expect(readout).toHaveClass(/is-danger/);
  await expect(readout.locator('strong')).toContainText('2.133 T');
  await expect(readout.locator('p')).toContainText('1.78 T heavy-saturation');
  await expect(readout).toHaveCSS('border-left-color', 'rgb(239, 68, 68)');
  await expect(readout.locator('strong')).toHaveCSS('color', 'rgb(239, 68, 68)');
  await expect(readout.locator('p')).toHaveCSS('color', 'rgb(239, 68, 68)');
  await readout.screenshot({ path: info.outputPath('heavy-saturation-readout.png') });
  await hover(-7);
  await expect(readout).toHaveClass(/is-warning/);
  await expect(readout.locator('strong')).toContainText('1.650 T');
  await expect(readout.locator('p')).toContainText('1.47 T reference knee');
  await expect(readout).toHaveCSS('border-left-color', 'rgb(250, 204, 21)');
  await expect(readout.locator('p')).toHaveCSS('color', 'rgb(250, 204, 21)');
  await expect(readout.locator('strong')).not.toHaveCSS('color', 'rgb(239, 68, 68)');
});

test('field element data sits below the magnifier and remains readable outside the drawing', async ({ page }, info) => {
  test.setTimeout(45_000);
  await openViewportHarness(page, 'docked-field');
  const readout = page.locator('.public-run-field-data-slot .public-field-probe');
  await expect(readout).toContainText('Hover over an element');
  const canvas = page.locator('.public-field-result-canvas > canvas');
  const box = (await canvas.boundingBox())!;
  // The fixture has a 21mm square viewBox, including its margin.
  const scale = Math.min(box.width, box.height) * (0.85 * 1.05) / 21;
  const hover = async (xMm: number) => page.mouse.move(box.x + box.width / 2 + xMm * scale, box.y + box.height / 2 - (2 / 3) * scale);
  await hover(8);
  await expect(readout.locator('header')).toContainText('Rotor steel');
  await expect(readout.locator('header')).toContainText('Element 1');
  await expect(readout.locator('strong')).toContainText('1.000 T');
  await expect(readout.locator('dt').filter({ hasText: /^Bx$/ }).locator('+ dd')).toHaveText('0.600 T');
  await expect(readout.locator('dt').filter({ hasText: /^By$/ }).locator('+ dd')).toHaveText('0.800 T');
  await expect(readout.locator('dt').filter({ hasText: /^Material$/ }).locator('+ dd')).not.toBeEmpty();
  await expect(page.locator('.public-field-result-canvas .public-field-probe')).toHaveCount(0);
  const magnifier = (await page.locator('.public-run-magnifier-slot .public-field-loupe').boundingBox())!;
  const bounds = (await readout.boundingBox())!;
  expect(bounds.y).toBeGreaterThanOrEqual(magnifier.y + magnifier.height);
  expect(bounds.y - magnifier.y - magnifier.height).toBeLessThanOrEqual(14);
  // The docked card must not send pointer events back into the drawing through its portal.
  await page.mouse.move(bounds.x + 40, bounds.y + 30);
  await expect(readout.locator('strong')).toContainText('1.000 T');
  await hover(-7);
  await expect(readout.locator('header')).toContainText('Stator tooth');
  await expect(readout.locator('header')).toContainText('Element 2');
  await expect(readout.locator('strong')).toContainText('1.500 T');
  await page.mouse.move(1500, 900);
  await expect(readout.locator('strong')).toContainText('1.500 T');
  await page.screenshot({ path: info.outputPath('docked-field-data.png') });
});

for (const combined of [false, true]) {
  test(`partial ${combined ? 'combined' : 'map-only'} analysis retains outputs and shows point errors`, async ({ page }, info) => {
    const fixture = JSON.parse(execFileSync(process.env.COILEM_TEST_PYTHON || 'python', ['-c', `
import json, os, tempfile
from tests.test_torque_speed_analysis import map_config, SelectedSolver
from backend.selected_analyses import solve_selected_analyses
with tempfile.TemporaryDirectory() as root:
    os.environ['COILEM_USER_DATA_ROOT'] = root
    cfg = map_config()
    cfg.solve_options.torque_sweep = ${combined ? 'True' : 'False'}
    cfg.solve_options.back_emf = ${combined ? 'True' : 'False'}
    result = solve_selected_analyses(SelectedSolver(fail_at=(10, 45)), cfg)
    print(result.model_dump_json())
`], { cwd: fileURLToPath(new URL('../..', import.meta.url)), encoding: 'utf8' }));
    const errors: string[] = [];
    page.on('pageerror', error => errors.push(error.message));
    await page.route('**/solve/stream', route => route.fulfill({
      contentType: 'text/event-stream', body: `event: complete\ndata: ${JSON.stringify(fixture)}\n\n`,
    }));
    await page.goto('/');
    await openSpmExample(page);
    await page.getByRole('button', { name: 'Continue to Solve', exact: true }).click();
    await openSetupSection(page, 'analysis');
    await page.getByRole('checkbox', { name: 'Torque', exact: true }).setChecked(combined);
    await page.getByRole('checkbox', { name: 'Back EMF', exact: true }).setChecked(combined);
    await page.getByRole('checkbox', { name: 'Torque–speed map', exact: true }).check();
    const run = page.getByRole('button', { name: '▶ Run analysis', exact: true });
    await expect(run).toBeEnabled({ timeout: 120_000 });
    await run.click();
    await expect(page.getByRole('status').filter({ hasText: /^Torque–speed map incomplete:/ })).toBeVisible();
    const plots = page.getByRole('tablist', { name: 'Completed result plots' });
    await expect(plots.getByRole('tab', { name: 'Back EMF', exact: true })).toHaveCount(combined ? 1 : 0);
    await plots.getByRole('tab', { name: 'Torque–speed', exact: true }).click();
    const notice = page.getByRole('region', { name: 'Incomplete torque–speed map' });
    await expect(notice).toContainText('10 A peak, 45°: mesh failed');
    await expect(notice).toContainText('Completed analyses and map points are saved');
    const download = page.waitForEvent('download');
    await notice.getByRole('button', { name: 'Export partial map CSV' }).click();
    const csv = await download;
    const path = await csv.path();
    expect(await readFile(path!, 'utf8')).toContain('mesh failed');
    await page.getByRole('button', { name: 'Full results →', exact: true }).click();
    await expect(page.getByRole('status').filter({ hasText: /^Torque–speed map incomplete:/ })).toBeVisible();
    await page.getByRole('tab', { name: 'Torque–speed', exact: true }).click();
    await expect(notice).toContainText('10 A peak, 45°: mesh failed');
    const capture = info.outputPath('partial-map.png');
    await notice.screenshot({ path: capture });
    await info.attach('partial-map', { path: capture, contentType: 'image/png' });
    expect(errors).toEqual([]);
  });
}

test('a solved point outside the torque–speed map says which limit to raise (#274)', async ({ page }, info) => {
  const fixture = JSON.parse(execFileSync(process.env.COILEM_TEST_PYTHON || 'python', ['-c', `
import json, os, tempfile
from tests.test_torque_speed_analysis import map_config, SelectedSolver
from backend.selected_analyses import solve_selected_analyses
with tempfile.TemporaryDirectory() as root:
    os.environ['COILEM_USER_DATA_ROOT'] = root
    cfg = map_config()
    cfg.solve_options.torque_sweep = True
    print(solve_selected_analyses(SelectedSolver(), cfg).model_dump_json())
`], { cwd: fileURLToPath(new URL('../..', import.meta.url)), encoding: 'utf8' }));
  const errors: string[] = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.route('**/solve/stream', route => route.fulfill({
    contentType: 'text/event-stream',
    body: `event: complete\ndata: ${JSON.stringify({ ...fixture, summary: { ...fixture.summary, avg_torque_Nm: 5 } })}\n\n`,
  }));
  await page.goto('/');
  await openSpmExample(page);
  await page.getByRole('button', { name: 'Continue to Solve', exact: true }).click();
  await openSetupSection(page, 'analysis');
  await page.getByRole('checkbox', { name: 'Torque–speed map', exact: true }).check();
  const run = page.getByRole('button', { name: '▶ Run analysis', exact: true });
  const outsideNote = page.getByRole('note').filter({ hasText: 'is outside this map' });
  // The note sits with the full Results map, where the solved point is drawn.
  const openResultsMap = async () => {
    await page.getByRole('button', { name: 'Full results →', exact: true }).click();
    await page.getByRole('tab', { name: 'Torque–speed', exact: true }).click();
    await expect(page.getByText('Torque–speed and efficiency', { exact: true })).toBeVisible();
  };
  // Far above the fixture's peak curve (0.678 N·m), with no d/q record to say which limit binds.
  // (Points inside the map, which get no note, are covered by test-performance-view.mjs.)
  await expect(run).toBeEnabled({ timeout: 120_000 });
  await run.click();
  await openResultsMap();
  await expect(outsideNote).toContainText(/^The solved point \(2,400 rpm, 5(\.0+)? N·m\) is outside this map at the 48 V DC bus/);
  await expect(outsideNote).toContainText('Raise DC bus or Peak current in Solve → Analysis → Torque–speed map to include it.');
  const capture = info.outputPath('solved-point-outside-map.png');
  await outsideNote.screenshot({ path: capture });
  await info.attach('solved-point-outside-map', { path: capture, contentType: 'image/png' });
  expect(errors).toEqual([]);
});

test('no-current Results settings report actual field current and retain winding resistance', async ({ page }) => {
  const fixture = JSON.parse(execFileSync(process.env.COILEM_TEST_PYTHON || 'python', ['-c', `
from tests.test_analysis_options import config, result_for
print(result_for(config(back_emf=True)).model_dump_json())
`], { cwd: fileURLToPath(new URL('../..', import.meta.url)), encoding: 'utf8' }));
  await page.route('**/solve/stream', route => route.fulfill({
    contentType: 'text/event-stream', body: `event: complete\ndata: ${JSON.stringify(fixture)}\n\n`,
  }));
  await page.goto('/');
  await openSpmExample(page);
  await page.getByRole('button', { name: 'Continue to Solve', exact: true }).click();
  await openSetupSection(page, 'analysis');
  await page.getByRole('checkbox', { name: 'Torque', exact: true }).uncheck();
  const run = page.getByRole('button', { name: '▶ Run analysis', exact: true });
  await expect(run).toBeEnabled({ timeout: 120_000 });
  await run.click();
  await page.getByRole('button', { name: 'Full results →', exact: true }).click();
  await page.getByText('Run settings', { exact: true }).click();
  const settings = page.locator('.public-report-provenance');
  await expect(settings.locator('dt').filter({ hasText: /^Phase current$/ }).locator('+ dd')).toHaveText('0.00 A rms');
  await expect(page.getByRole('tab', { name: 'Torque–speed', exact: true })).toHaveCount(0);
  await expect(page.getByText('Phase resistance', { exact: true }).first()).toBeVisible();
});

for (const scenario of [{ layout: 'Inrunner', topology: 'SPM' }, { layout: 'Inrunner', topology: 'IPM' }, { layout: 'Outrunner', topology: 'SPM' }]) {
  test(`guided progressive ${scenario.layout} ${scenario.topology} setup reviews every design section and Operating point first`, async ({ page }, info) => {
    const errors: string[] = [];
    let meshes = 0, solves = 0;
    page.on('pageerror', error => errors.push(error.message));
    page.on('request', request => { if (['/solve', '/solve/stream'].includes(new URL(request.url()).pathname)) solves++; });
    await page.route('**/solver/mesh-preview', route => {
      meshes++;
      return route.fulfill({ json: { nodes_mm: [[-10,-10],[10,-10],[10,10],[-10,10],[7,0],[9,0],[8,2],[-8,0],[-6,0],[-7,2]],
        triangles: [[4,5,6],[7,8,9]], regions: ['rotor_core','stator_tooth'], mesh_info: {}, mesh_qa: {}, generation_time_ms: 0 } });
    });
    await page.goto('/');
    await page.getByRole('button', { name: 'Start a design', exact: true }).click();
    const coach = page.getByRole('region', { name: 'Guided motor setup', exact: true });
    const title = coach.locator('h3');
    const next = coach.getByRole('button', { name: 'Next', exact: true });
    await expect(title).toHaveText('Choose the rotor arrangement');
    await expect(next).toBeDisabled();
    const arrangement = page.getByRole('group', { name: 'Rotor arrangement', exact: true });
    await expect(arrangement.locator('[aria-pressed="true"]')).toHaveCount(0);
    await expect(page.locator('[data-guide="topology-selector"] [aria-pressed="true"]')).toHaveCount(0);
    await expect(page.getByRole('img', { name: /^View scale:/ })).toHaveCount(0);
    await expect(coach.locator('xpath=ancestor::div[contains(@class,"design-workspace-health-scroll")]')).toHaveCount(1);
    const guideBox = await coach.boundingBox(), canvasBox = await page.locator('canvas.motor-canvas').boundingBox();
    expect(guideBox && canvasBox && guideBox.x >= canvasBox.x + canvasBox.width).toBe(true);
    await expect(page.locator('.public-guided-highlight, .public-guided-scrim')).toHaveCount(0);
    await page.screenshot({ path: info.outputPath('guided-arrangement.png') });
    await arrangement.getByRole('button', { name: new RegExp(scenario.layout) }).click();
    await expect(title).toHaveText('Choose the motor topology');
    await expect(next).toBeDisabled();
    await page.locator('[data-guide="topology-selector"]').getByRole('button', { name: new RegExp(`^${scenario.topology}`) }).click();
    if (scenario.topology === 'IPM') {
      await expect(title).toHaveText('Choose the IPM rotor layout');
      await expect(next).toBeDisabled();
      await page.getByRole('group', { name: 'IPM rotor layout', exact: true }).getByRole('button', { name: /^V-shape/ }).click();
    }
    // Each motor is built from the outside inward: an inrunner from its stator, an outrunner from its rotor.
    const outer = scenario.layout === 'Outrunner';
    const stops = outer ? ['rotor', 'stator', 'advanced'] as const : ['stator', 'advanced', 'rotor'] as const;
    const titles = { stator: outer ? 'Fit the stator inside the rotor' : 'Build the stator from outside inward',
      advanced: 'Shape the teeth and slots', rotor: outer ? 'Start with the rotor and magnets' : 'Shape the rotor and magnets' };
    const sectionOf = (stop: typeof stops[number]) => page.locator(`[data-guide="section-${stop}"]`);
    const firstControl = (stop: typeof stops[number]) => stop === 'advanced'
      ? sectionOf(stop).getByRole('group', { name: 'Tooth Profile', exact: true }).getByRole('button', { name: 'Plain', exact: true })
      : sectionOf(stop).getByRole('spinbutton', { name: stop === 'stator' ? 'Outer Diameter' : outer ? 'Rotor OD' : 'Pole Count', exact: true });
    await expect(title).toHaveText(titles[stops[0]]);
    await expect(firstControl(stops[0])).toBeFocused();
    for (const input of await sectionOf(stops[0]).getByRole('spinbutton').all()) await expect(input).toHaveValue('');
    await expect(next).toBeDisabled();
    await page.getByRole('button', { name: 'Expand motor view', exact: true }).click();
    await expect(page.locator('.public-parameter-panel')).not.toBeVisible();
    await expect(coach).toBeVisible();
    expect((await coach.boundingBox())!.width).toBeGreaterThan(250);
    await page.getByRole('button', { name: 'Restore side panels', exact: true }).click();
    await expect(page.locator('.public-parameter-panel')).toBeVisible();
    await configureSection(page, stops[0]);
    await expect(next).toBeEnabled();
    await next.click();
    await expect(title).toHaveText(titles[stops[1]]);
    await expect(firstControl(stops[1])).toBeFocused();
    await expect(next).toBeDisabled();
    await coach.getByRole('button', { name: 'Back', exact: true }).click();
    await expect(title).toHaveText(titles[stops[0]]);
    await expect(firstControl(stops[0])).not.toHaveValue('');
    await next.click();
    await configureSection(page, stops[1]);
    await next.click();
    await expect(title).toHaveText(titles[stops[2]]);
    await expect(firstControl(stops[2])).toBeFocused();
    if (scenario.topology === 'IPM') {
      for (const [name,value] of [['Pole Count','8'],['Rotor OD','58'],['Magnet Thick.','2'],['Magnet Width','5'],['V Angle','40'],['V Depth','12']]) {
        await page.locator('[data-guide="section-rotor"]').getByRole('spinbutton', { name, exact: true }).fill(value);
      }
    }
    await configureSection(page, stops[2]);
    await next.click();
    await expect(title).toHaveText('Define the winding');
    let drawingArrives = () => {};
    if (outer) {
      const drawing = new Promise<void>(resolve => { drawingArrives = resolve; });
      await page.route(/\/preview(\?|$)/, async route => { await drawing; await route.fallback(); });
    }
    await configureSection(page, 'winding');
    // The existing sidebar Continue button advances the same guide.
    await page.getByRole('button', { name: /^Continue Setup: Materials/ }).click();
    await expect(title).toHaveText('Assign materials');
    if (outer) {
      // The winding redrew the motor. Until that drawing is there, neither button leads to Solve.
      await configureSection(page, 'materials');
      await expect(next).toBeDisabled();
      await expect(page.getByRole('button', { name: 'Continue to Solve', exact: true })).toBeDisabled();
      drawingArrives();
      await expect(next).toBeEnabled();
    } else await configureSection(page, 'materials');
    await page.screenshot({ path: info.outputPath('guided-complete-design.png') });
    if (scenario.layout === 'Inrunner' && scenario.topology === 'SPM') {
      await page.getByRole('button', { name: 'Continue to Solve', exact: true }).click();
    } else await next.click();
    await expect(title).toHaveText('Review the operating point');
    await expect(page.locator('[data-guide="solve-operating"]')).toHaveAttribute('data-guide-active', 'true');
    await expect(page.locator('[data-guide="solve-analysis"]')).toHaveAttribute('data-guide-active', 'false');
    await expect(coach.locator('xpath=ancestor::aside[contains(@class,"public-run-plan")]')).toHaveCount(1);
    await page.getByRole('button', { name: 'Expand motor view', exact: true }).click();
    await expect(page.locator('.public-solve-setup')).not.toBeVisible();
    await expect(coach).toBeVisible();
    expect((await coach.boundingBox())!.width).toBeGreaterThan(250);
    await page.getByRole('button', { name: 'Restore side panels', exact: true }).click();
    await expect(page.locator('.public-solve-setup')).toBeVisible();
    expect(meshes).toBe(0);
    const operating = page.locator('[data-guide="solve-operating"]');
    await expect(operating.getByRole('spinbutton', { name: /^(Phase Current|Conducting phase current)$/ })).not.toHaveValue('');
    await expect(operating.getByRole('spinbutton', { name: 'Rated Speed', exact: true })).toHaveValue(scenario.layout === 'Outrunner' ? '8000' : '7000');
    const guidedNav = coach.getByRole('navigation', { name: 'Guided setup steps' });
    await expect(guidedNav.getByRole('button', { name: /Analysis/ })).toBeDisabled();
    await expect(guidedNav.locator('.is-complete')).toHaveCount(scenario.topology === 'IPM' ? 8 : 7);
    await operating.getByRole('spinbutton', { name: 'Rated Speed', exact: true }).fill('6500');
    await guidedNav.getByRole('button', { name: /Stator/ }).click();
    await expect(title).toHaveText(titles.stator);
    await expect(page.locator('[data-guide="section-stator"]').getByRole('spinbutton', { name: 'Outer Diameter', exact: true })).not.toHaveValue('');
    await guidedNav.getByRole('button', { name: /Operating point/ }).click();
    await expect(title).toHaveText('Review the operating point');
    await expect(operating.getByRole('spinbutton', { name: 'Rated Speed', exact: true })).toHaveValue('6500');
    expect(meshes).toBe(0);
    await page.screenshot({ path: info.outputPath('guided-operating-point.png') });
    await next.click();
    await expect(title).toHaveText('Choose your analyses');
    const analysis = page.locator('[data-guide="solve-analysis"]');
    await expect(analysis).toHaveAttribute('data-guide-active', 'true');
    await analysis.getByRole('checkbox', { name: 'Cogging torque', exact: true }).check();
    await next.click();
    await expect(title).toHaveText('Pick a solve plan');
    await coach.getByRole('button', { name: 'Back', exact: true }).click();
    await expect(title).toHaveText('Choose your analyses');
    await expect(analysis.getByRole('checkbox', { name: 'Cogging torque', exact: true })).toBeChecked();
    await coach.getByRole('button', { name: 'Back', exact: true }).click();
    await expect(title).toHaveText('Review the operating point');
    await expect(operating.getByRole('spinbutton', { name: 'Rated Speed', exact: true })).toHaveValue('6500');
    await next.click(); await next.click(); await next.click();
    await expect(title).toHaveText('Run the analysis');
    await expect.poll(() => meshes).toBeGreaterThan(0);
    expect(solves).toBe(0);
    await coach.getByRole('button', { name: 'Exit guided setup', exact: true }).click();
    await expect(coach).toHaveCount(0);
    expect(errors).toEqual([]);
  });
}

test('guided progressive reset restarts blank entry and Exit preserves the unfinished New Design', async ({ page }) => {
  await page.goto('/');
  await page.getByRole('button', { name: 'Start a design', exact: true }).click();
  const coach = page.getByRole('region', { name: 'Guided motor setup', exact: true });
  await page.getByRole('group', { name: 'Rotor arrangement', exact: true }).getByRole('button', { name: /Inrunner/ }).click();
  await page.locator('[data-guide="topology-selector"]').getByRole('button', { name: /^SPM/ }).click();
  await page.locator('[data-guide="section-stator"]').getByRole('spinbutton', { name: 'Outer Diameter', exact: true }).fill('120');
  await page.getByRole('button', { name: 'Collapse design health', exact: true }).click();
  await expect(coach).toBeVisible();
  expect((await coach.boundingBox())!.width).toBeGreaterThan(250);
  await page.getByRole('button', { name: 'Reset', exact: true }).click();
  await expect(coach.locator('h3')).toHaveText('Choose the rotor arrangement');
  await expect(page.getByRole('group', { name: 'Rotor arrangement', exact: true }).locator('[aria-pressed="true"]')).toHaveCount(0);
  await expect(page.locator('.public-parameter-panel')).toHaveCount(1);
  await expect(page.locator('[data-guide="section-stator"]')).toHaveCount(0);
  await coach.getByRole('button', { name: 'Exit guided setup', exact: true }).click();
  await expect(coach).toHaveCount(0);
  await page.getByRole('group', { name: 'Rotor arrangement', exact: true }).getByRole('button', { name: /Inrunner/ }).click();
  await page.locator('[data-guide="topology-selector"]').getByRole('button', { name: /^SPM/ }).click();
  await expect(page.locator('[data-guide="section-stator"]').getByRole('spinbutton', { name: 'Outer Diameter', exact: true })).toHaveValue('');
});

test('ordinary example setup still opens the accuracy plan without a guide', async ({ page }) => {
  await page.route('**/solver/mesh-preview', route => route.fulfill({ status: 400, json: { detail: 'No native meshing in this navigation check.' } }));
  await page.goto('/');
  await openSpmExample(page);
  await page.getByRole('button', { name: 'Continue to Solve', exact: true }).click();
  await expect(page.getByRole('region', { name: 'Guided motor setup' })).toHaveCount(0);
  await expect(page.locator('[data-guide="solve-plan"]')).toHaveAttribute('data-guide-active', 'true');
});

test('says in one sentence why a design file does not open', async ({ page }) => {
  await page.goto('/');
  await openSpmExample(page);
  const example = JSON.parse(await readFile(new URL('../../references/benchmark_configs/validation_spm_24p_small.openem', import.meta.url), 'utf8'));
  // One reason is a whole sentence with its own period, the other is a few words without one.
  for (const [contents, reason] of [
    [JSON.stringify({ ...example, geometry_reference: 'lrk_12s14p' }), 'because its source names no license for the data.'],
    ['not a design', 'the file is not readable JSON.'],
  ]) {
    await page.locator('input[type="file"][accept*=".coilem"]').setInputFiles({
      name: 'old.coilem', mimeType: 'application/json', buffer: Buffer.from(contents),
    });
    const notice = page.getByRole('status').filter({ hasText: 'Could not open design file' });
    await expect(notice).toContainText(reason);
    await expect(notice).not.toContainText('..');
  }
});

test('a mesh that arrives after another design is loaded is not shown under the new name', async ({ page }) => {
  const asked: number[] = [];
  let finishFirst: () => void = () => {};
  const firstMayFinish = new Promise<void>((resolve) => { finishFirst = resolve; });
  await page.route('**/solver/mesh-preview', async (route) => {
    const config = route.request().postDataJSON();
    asked.push(config.rotor.pole_count);
    const answer = await route.fetch({ postData: { ...config, solve_params: { ...config.solve_params, mesh_density: 'coarse' } } });
    if (asked.length === 1) await firstMayFinish;
    await route.fulfill({ response: answer });
  });
  await page.goto('/');
  await openSpmExample(page);
  await page.getByRole('button', { name: 'Continue to Solve', exact: true }).click();
  await expect.poll(() => asked.length).toBe(1);

  const other = await readFile(new URL('../../references/benchmark_configs/validation_spm_24p_small.openem', import.meta.url));
  await page.locator('input[type="file"][accept*=".coilem"]').setInputFiles({ name: 'other.coilem', mimeType: 'application/json', buffer: other });
  await expect(page.getByText('Loaded design file other.coilem.')).toBeVisible();
  const late = page.waitForResponse((response) => new URL(response.url()).pathname === '/solver/mesh-preview');
  finishFirst();
  await (await late).finished();

  // The new design gets a mesh of its own.
  await page.getByRole('button', { name: 'Continue to Solve', exact: true }).click();
  await expect.poll(() => asked).toEqual([asked[0], 24]);
  expect(asked[0]).not.toBe(24);
  await expect(page.getByText(/^[\d,]+ elements$/)).toBeVisible({ timeout: 180_000 });
});

test('the workflow steps sit over the centre of the motor panel in Design and Solve', async ({ page }) => {
  await page.route('**/solver/mesh-preview', route => route.fulfill({ status: 400, json: { detail: 'No native meshing in this layout check.' } }));
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto('/');
  await openSpmExample(page);
  const offCentre = () => page.evaluate(() => {
    const steps = [...document.querySelectorAll('.workflow-stepper-inline .stepper-step')].map(step => step.getBoundingClientRect());
    const panel = document.querySelector('.design-workspace-main .public-motor-viewport, .public-solve-workspace > .public-live-stage')!.getBoundingClientRect();
    return Math.abs((steps[0].left + steps[steps.length - 1].right) / 2 - (panel.left + panel.width / 2));
  });
  await expect(page.locator('.design-workspace-main .public-motor-viewport')).toBeVisible();
  await expect.poll(offCentre).toBeLessThan(0.5);
  await page.getByRole('button', { name: 'Continue to Solve', exact: true }).click();
  await expect(page.locator('.public-solve-workspace > .public-live-stage')).toBeVisible();
  await expect.poll(offCentre).toBeLessThan(0.5);
  // The steps follow the panel when the window changes size.
  await page.setViewportSize({ width: 1700, height: 900 });
  await expect.poll(offCentre).toBeLessThan(0.5);
  // Too narrow to centre them: they stop beside the design menu instead of covering it.
  await page.setViewportSize({ width: 960, height: 900 });
  await expect.poll(() => page.evaluate(() => document.querySelector('.workflow-stepper-inline')!.getBoundingClientRect().left
    - document.querySelector('.topbar-left')!.getBoundingClientRect().right)).toBeGreaterThan(15);
  await page.getByRole('button', { name: 'Design file menu' }).click();
  await expect(page.getByRole('menu', { name: 'Design file actions' })).toBeVisible();
});

test('Results reports recorded convergence, warnings and missing historical evidence', async ({ page }, info) => {
  // Use the canonical Python report consumed by PDF/CSV, with no native solve.
  const fixture = JSON.parse(execFileSync(process.env.COILEM_TEST_PYTHON || 'python', ['-c', `
import json
from backend.convergence_reporting import convergence_report
from tests.test_convergence_reporting import mixed_result
r = mixed_result()
r['solver_convergence'] = convergence_report(r)
print(json.dumps(r))
`], { cwd: fileURLToPath(new URL('../..', import.meta.url)), encoding: 'utf8' }));
  let result = fixture;
  const errors: string[] = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.route('**/solve/stream', route => route.fulfill({
    contentType: 'text/event-stream', body: `event: complete\ndata: ${JSON.stringify(result)}\n\n`,
  }));
  await page.goto('/');
  await openSpmExample(page);
  await page.getByRole('button', { name: 'Continue to Solve', exact: true }).click();
  const run = page.getByRole('button', { name: '▶ Run analysis', exact: true });
  await expect(run).toBeEnabled({ timeout: 120_000 });
  await run.click();
  await page.getByRole('button', { name: 'Full results →', exact: true }).click();
  // Diagnostics close the Results page, after the plots.
  const diagnostics = page.getByRole('region', { name: 'Diagnostics', exact: true });
  const card = diagnostics.getByRole('region', { name: 'Solver convergence', exact: true });
  expect(await page.locator('.public-report-plot-tabs').evaluate((tabs) => {
    const section = document.querySelector('.public-diagnostics');
    return Boolean(section && tabs.compareDocumentPosition(section) & Node.DOCUMENT_POSITION_FOLLOWING);
  })).toBe(true);
  // A plain verdict and facts, the loop, a chart, the positions to check, then technical details.
  await expect(card.getByText('Needs review', { exact: true })).toBeVisible();
  await expect(card.getByText(/^1 of 8 rotor positions need a look: 1 used 80% or more of the iteration limit\. Check the waveforms at those angles\.$/)).toBeVisible();
  await expect(card.locator('.public-convergence-facts dd').filter({ hasText: /^8 of 8$/ })).toHaveCount(2);
  await expect(card.locator('.public-convergence-facts dd').filter({ hasText: /^24 of 100$/ })).toBeVisible();
  // The info button beside the title sketches how the solver converges, on hover or focus.
  const help = card.getByRole('button', { name: 'How the solver converges', exact: true });
  await help.hover();
  const helpPanel = page.getByRole('tooltip').filter({ hasText: 'Why it repeats.' });
  await expect(helpPanel).toBeVisible();
  await expect(helpPanel.getByRole('img', { name: /^Loop: solve the field, read B in the steel, update the steel, repeat; stop once the change is under the allowed error\.$/ })).toBeVisible();
  await expect(helpPanel).toContainText('This run: up to 100 iterations per position.');
  await page.mouse.move(0, 0);
  await expect(helpPanel).toBeHidden();
  await expect(card.getByRole('img', { name: /^Share of the iteration limit used at each rotor position, at most 99%\./ })).toBeVisible();
  await expect(card.getByRole('list', { name: 'Position status' })).toContainText('Not checked here: mesh accuracy');
  // Only the flagged angle is listed until the user asks for every angle.
  await expect(card.getByText('1 angle needs a look', { exact: true })).toBeVisible();
  const positions = card.getByRole('table', { name: 'Iterations at each rotor position' });
  await expect(positions.locator('tbody tr')).toHaveCount(1);
  await expect(positions.locator('tbody tr').first()).toContainText('60°');
  await expect(positions.getByRole('cell', { name: '99 · reused · Slow' })).toBeVisible();
  await card.getByRole('button', { name: 'Show all 4 angles', exact: true }).click();
  await expect(positions.locator('tbody tr')).toHaveCount(4);
  await card.getByText('Technical details: solver settings and limits', { exact: true }).click();
  await expect(card.getByText('24 / 8', { exact: true })).toBeVisible();
  await expect(card.locator('dd').filter({ hasText: /^0\.02$/ })).toBeVisible();
  await expect(card.locator('dd').filter({ hasText: /^0\.003$/ })).toBeVisible();
  await expect(card.getByText("Every position's full record is in the CSV export.", { exact: true })).toBeVisible();
  const screenshot = info.outputPath('solver-convergence.png');
  await card.screenshot({ path: screenshot });
  await info.attach('solver-convergence', { path: screenshot, contentType: 'image/png' });
  await page.setViewportSize({ width: 820, height: 1050 });
  expect(await card.evaluate(element => element.scrollWidth <= element.clientWidth)).toBe(true);

  // An old result with counts but no residual records must not acquire a green
  // badge or recover evidence from today's configured tolerance.
  result = { ...fixture, solver_convergence: undefined, loaded_nonlinear_convergence: undefined,
    no_load_nonlinear_convergence: undefined };
  await page.setViewportSize({ width: 1753, height: 980 });
  await page.reload();
  await openSpmExample(page);
  await page.getByRole('button', { name: 'Continue to Solve', exact: true }).click();
  await run.click();
  await page.getByRole('button', { name: 'Full results →', exact: true }).click();
  await expect(card.getByText('Not recorded', { exact: true })).toBeVisible();
  await expect(card.getByText(/cannot be recovered from iteration counts/)).toBeVisible();
  expect(errors).toEqual([]);
});

async function runList(page: Page): Promise<RunRecord[]> {
  // Long solves can leave an idle keep-alive socket closed by the server.
  // Retry only ECONNRESET on read-only requests; HTTP errors still fail below.
  const response = await page.request.get(`${apiUrl}/runs`, { maxRetries: 2 });
  expect(response.ok()).toBe(true);
  return (await response.json()).runs as RunRecord[];
}

async function openMoreRunActions(page: Page): Promise<void> {
  const more = page.getByRole('button', { name: 'More ▾', exact: true });
  if ((await more.getAttribute('aria-expanded')) !== 'true') await more.click();
  await expect(page.getByRole('group', { name: 'More run actions' })).toBeVisible();
}

// The Solve setup shows one section at a time; open the one whose controls come next.
async function openSetupSection(page: Page, section: 'operating' | 'analysis' | 'plan' | 'advanced'): Promise<void> {
  const header = page.locator(`button[aria-controls="param-group-content-${section}"]`);
  if ((await header.getAttribute('aria-expanded')) !== 'true') await header.click();
  await expect(header).toHaveAttribute('aria-expanded', 'true');
}

async function downloadReports(page: Page, info: TestInfo, mode: Excitation): Promise<void> {
  for (const [label, extension, signature] of [
    ['Download PDF', 'pdf', '%PDF-'],
    ['Download CSV', 'csv', 'report_schema,'],
    ['Save replayable run package', 'zip', 'PK'],
  ]) {
    // Download PDF sits in the saved bar; the other exports are under More (#99).
    if (label !== 'Download PDF') await openMoreRunActions(page);
    const pendingDownload = page.waitForEvent('download');
    await page.getByRole('button', { name: label, exact: true }).click();
    const download = await pendingDownload;
    expect(download.suggestedFilename()).toMatch(new RegExp(`\\.${extension}$`));
    const output = info.outputPath(`${mode}.${extension}`);
    await download.saveAs(output);
    expect((await stat(output)).size).toBeGreaterThan(0);
    const file = await open(output, 'r');
    try {
      const { buffer, bytesRead } = await file.read(Buffer.alloc(signature.length), 0, signature.length, 0);
      expect(bytesRead).toBe(signature.length);
      expect(buffer.toString()).toBe(signature);
    } finally {
      await file.close();
    }
  }
}

/**
 * The accuracy of the release rehearsal. The quick CI lane solves on Preview, which takes a minute instead of ten and
 * walks through the same screens and files. The full lane, local runs and release pull requests solve on Standard.
 */
const REHEARSAL_PLAN = process.env.COILEM_TEST_REHEARSAL_PLAN === 'preview'
  ? { button: /Preview.*Coarse mesh/, quality: 'quick' } as const
  : { button: /Standard.*Medium mesh/, quality: 'standard' } as const;

async function solveRehearsal(page: Page, mode: Excitation): Promise<void> {
  await openSetupSection(page, 'plan');
  const plan = page.getByRole('button', { name: REHEARSAL_PLAN.button });
  await plan.click();
  await expect(plan).toHaveAttribute('aria-pressed', 'true');
  const runButton = page.getByRole('button', { name: '▶ Run analysis', exact: true });
  await expect(runButton).toBeEnabled({ timeout: 120_000 });
  const submitted = page.waitForRequest((request) => (
    request.method() === 'POST' && new URL(request.url()).pathname === '/solve/stream'
  ));
  await runButton.click();
  const body = (await submitted).postDataJSON();
  expect(body.config.solve_params.solve_quality).toBe(REHEARSAL_PLAN.quality);
  expect(body.config.solve_params.excitation_mode).toBe(mode);
  expect(body.config.solve_params.current_amplitude_convention).toBe(mode === 'sinusoidal' ? 'rms' : 'plateau');
  await expect(page.getByRole('region', { name: 'Completed solver results' })).toBeVisible({ timeout: 600_000 });
  await expect(page.getByRole('button', { name: 'Full results →', exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Full results →', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Electromagnetic performance', exact: true })).toBeVisible();
  await expect(page.getByRole('region', { name: 'Saved solve run' })).toBeVisible();
  // Nothing about the example is experimental on a sine drive, so Results shows no label. The benchmarks
  // never measured an outer rotor on six-step, and Results says so. Both link to the benchmarks.
  const qualification = page.locator('.public-report-stage').getByRole('note', { name: 'Benchmark qualification' });
  if (mode === 'sinusoidal') await expect(qualification).toHaveCount(0);
  else await expect(qualification).toContainText('Outer-rotor SPM under ideal six-step excitation was not measured by the benchmark.');
  await expect(page.getByRole('link', { name: 'Benchmarks and published measurements', exact: true })).toBeVisible();
  // Preview solves six-step at a few positions of the cycle, and Results says so beside the value.
  const partial = REHEARSAL_PLAN.quality === 'quick' && mode !== 'sinusoidal' ? ' · preview only' : '';
  await expect(page.getByText(`Air-gap shear stress${partial}`, { exact: true })).toBeVisible();
  await expect(page.getByText('Active mass', { exact: true })).toBeVisible();
  for (const tabName of ['Back EMF', 'Torque']) {
    const tab = page.getByRole('tab', { name: tabName, exact: true });
    await tab.click();
    await expect(tab).toHaveAttribute('aria-selected', 'true');
  }
}

test.describe('public developer preview release rehearsal', () => {
  test.describe.configure({ mode: 'serial' });

  test('rejects an untrusted-origin simple cancel POST before a solve exists', async ({ request }) => {
    const before = await request.get(`${apiUrl}/runs`);
    expect(before.ok()).toBe(true);
    expect((await before.json()).runs).toEqual([]);
    const response = await request.post(`${apiUrl}/solve/cancel`, {
      headers: { Origin: 'http://localhost:54174', 'Content-Type': 'text/plain' },
      data: '',
    });
    expect(response.status()).toBe(403);
    expect((await response.json()).detail.error_code).toBe('UNTRUSTED_ORIGIN');
    expect(response.headers()['access-control-allow-origin']).toBeUndefined();
    const after = await request.get(`${apiUrl}/runs`);
    expect((await after.json()).runs).toEqual([]);
  });

  test('loads every bundled example as the geometry its file describes', async ({ page }) => {
    await page.goto('/');
    await expect(page.getByRole('status', { name: 'Local backend: ready', exact: true })).toBeVisible();
    await openSpmExample(page);
    // The files define no tooth shoes, so none may be inherited from the default design.
    // Both counts identify the motor: the SPM example's own preview, which also has 12 slots, can still arrive here.
    for (const [label, poles, slots] of [['IPM 10p V-shape', 10, 12], ['IPM 14p flat buried', 14, 18], ['SPM 24p', 24, 27], ['SPM 6p/36s', 6, 36]] as const) {
      await page.getByRole('button', { name: 'Design file menu', exact: true }).click();
      await page.getByRole('menuitem', { name: 'Examples', exact: true }).hover();
      const previewed = page.waitForResponse((response) => (
        response.request().method() === 'POST'
        && new URL(response.url()).pathname === '/preview'
        && response.request().postDataJSON()?.stator?.slot_count === slots
        && response.request().postDataJSON()?.rotor?.pole_count === poles
      ));
      await page.getByRole('menuitem', { name: new RegExp(`^${label}`) }).click();
      const response = await previewed;
      expect(response.status(), `${label}: ${await response.text()}`).toBe(200);
      const requestConfig = response.request().postDataJSON();
      expect(requestConfig.stator.tooth_shoe_enabled, label).toBe(false);
      await expect(page.getByRole('button', { name: 'Continue to Solve', exact: true })).toBeEnabled();
      if (label === 'IPM 10p V-shape') {
        expect(requestConfig.solve_params).toMatchObject({ solve_quality: 'fine', mesh_density: 'fine', nonlinear_solver: 'newton' });
        const qualification = page.locator('.design-health-issue').filter({ hasText: 'Experimental motor combination' });
        await expect(qualification.locator('.design-health-issue-copy')).toHaveText('Qualification Pending');
      }
      // The older validation files were saved on Preview with Picard; they open on the app's defaults.
      if (label === 'IPM 14p flat buried' || label === 'SPM 24p') {
        expect(requestConfig.solve_params).toMatchObject({ solve_quality: 'standard', mesh_density: 'normal', nonlinear_solver: 'newton' });
      }
    }
  });

  // The titles stand here in full, because tools/ci_plan.py names the first one.
  for (const [title, mesher, named] of [
    ['meshes a design made for Gmsh with MagnetoMesh and says so', 'gmsh', 'Gmsh'],
    ['meshes a design made for Triangle with MagnetoMesh and says so', 'triangle', 'experimental Triangle'],
  ] as const) test(title, async ({ page }) => {
    await page.goto('/');
    await expect(page.getByRole('status', { name: 'Local backend: ready', exact: true })).toBeVisible();
    await page.getByRole('button', { name: 'Use Example Motor', exact: true }).click();
    await page.getByRole('button', { name: 'Continue to Solve', exact: true }).click();
    await openSetupSection(page, 'advanced');

    const choices = page.getByRole('group', { name: 'Mesher', exact: true }).getByRole('button');
    const note = page.getByRole('note').filter({ hasText: `This design was made for the ${named} mesher.` });
    await expect(choices.first()).toHaveText('MagnetoMesh');
    await expect(choices.first()).toHaveAttribute('aria-pressed', 'true');
    await expect(choices).toHaveCount(1);
    await expect(note).toHaveCount(0);

    // The same motor from a file that names the earlier mesher.
    const example = JSON.parse(await readFile(new URL('../../references/benchmark_configs/validation_spm_24p_small.openem', import.meta.url), 'utf8'));
    example.solve_params.mesher = mesher;
    await page.locator('input[type="file"][accept*=".coilem"]').setInputFiles({
      name: `made-for-${mesher}.coilem`, mimeType: 'application/json', buffer: Buffer.from(JSON.stringify(example)),
    });
    await page.getByRole('button', { name: 'Continue to Solve', exact: true }).click();
    await openSetupSection(page, 'advanced');
    await expect(choices.first()).toHaveText('MagnetoMesh');
    await expect(choices.first()).toHaveAttribute('aria-pressed', 'true');
    await expect(note).toBeVisible();
    // Choosing MagnetoMesh makes it the design's own mesher. The first preview can build the solver on a clean checkout.
    await expect(choices.first()).toBeEnabled({ timeout: 180_000 });
    await choices.first().click();
    await expect(note).toHaveCount(0);
  });

  test.describe('with the 3D motor', () => {
    test.use({ motor3D: 'drawn' });

    test('opens the robot-joint motor in 3D on its open face, with its cover and housing to add', async ({ page }) => {
      const pageErrors: string[] = [];
      page.on('pageerror', (error) => pageErrors.push(error.message));
      await page.goto('/');
      await expect(page.getByRole('status', { name: 'Local backend: ready', exact: true })).toBeVisible();
      await page.getByRole('button', { name: 'Use Example Motor', exact: true }).click();
      await page.getByText('3D', { exact: true }).first().click();
      const parts = page.locator('.public-dock-parts');
      const slider = page.getByLabel('Parts shown, from the stator outwards');
      const part = (label: string) => parts.getByRole('button', { name: label, exact: true });
      await expect(parts.locator('summary')).toContainText('4 of 9');
      await expect(slider).toHaveValue('5');
      await parts.locator('summary').click();
      for (const label of ['Stator', 'Windings', 'Magnets', 'Rotor']) {
        await expect(part(label), label).toHaveAttribute('aria-pressed', 'true');
      }
      for (const label of ['Rotor cover', 'Rear housing', 'Hollow shaft', 'Bearings', 'Air gap']) {
        await expect(part(label), label).toHaveAttribute('aria-pressed', 'false');
      }
      await part('Rotor cover').click();
      await expect(part('Rotor cover')).toHaveAttribute('aria-pressed', 'true');
      await parts.locator('summary').click();
      await slider.fill('9');
      await expect(parts.locator('summary')).toContainText('9 of 9');

      // On a laptop the right-hand column ended past the edge, and with it the name of the outermost part.
      const controls = page.locator('.viewport-controls-cad.is-3d');
      const outermost = page.locator('.public-dock-peel output');
      for (const width of [1280, 1440, 1512, 1600]) {
        await page.setViewportSize({ width, height: 900 });
        await expect(outermost).toHaveText('Rear housing');
        for (const control of [outermost, page.locator('.public-explode-controls output'), parts.locator('summary')]) {
          await expect.poll(async () => {
            const [inside, outside] = [await control.boundingBox(), await controls.boundingBox()];
            return inside!.x + inside!.width - outside!.x - outside!.width;
          }, { message: `${width} px wide` }).toBeLessThan(0);
        }
      }

      // Another kind of motor starts from its own view: a drone motor keeps its spoked bell and shaft.
      await page.getByRole('button', { name: 'Design file menu', exact: true }).click();
      await page.getByRole('menuitem', { name: 'Examples', exact: true }).hover();
      await page.getByRole('menuitem', { name: /^Drone outrunner 40p/ }).click();
      await expect(parts.locator('summary')).toContainText('8 of 9');
      await expect(page.getByLabel('Parts shown, from the shaft outwards')).toHaveValue('8');
      expect(pageErrors).toEqual([]);
    });
  });

  test.describe('with the landing scene', () => {
    test.use({ motor3D: 'drawn' });

    test('reopens a design, completes Standard sine and six-step runs, exports and compares them, then cancels safely', async ({ page }, info) => {
      // Both real Standard solves and their exports share this scenario's budget.
      // Allow their combined duration on the two-core CI runner.
      test.setTimeout(30 * 60_000);
      const pageErrors: string[] = [];
      const duplicateKeyWarnings: string[] = [];
      const nonLocalRequests: string[] = [];
      page.on('pageerror', (error) => pageErrors.push(error.message));
      page.on('console', (message) => {
        if (/same key|unique ["']key["']/i.test(message.text())) duplicateKeyWarnings.push(message.text());
      });
      page.on('request', (request) => {
        const url = new URL(request.url());
        if (!['blob:', 'data:'].includes(url.protocol) && !['127.0.0.1', 'localhost', '[::1]'].includes(url.hostname)) {
          nonLocalRequests.push(request.url());
        }
      });
      // Exercise the supported download fallback instead of an operating-system picker.
      await page.addInitScript(() => {
        Object.defineProperty(window, 'showSaveFilePicker', { configurable: true, value: undefined });
      });
      await test.step('capture the public landing page and reopen a saved example', async () => {
        await page.goto('/');
        await expect(page.getByRole('status', { name: 'Local backend: ready', exact: true })).toBeVisible();
        await expect(page.getByRole('button', { name: 'Use Example Motor', exact: true })).toBeVisible();
        await expect(page.locator('.selector-action-row').getByRole('button').first()).toHaveText('Use Example Motor');
        await page.evaluate(() => document.fonts.ready);
        await mkdir(dirname(landingScreenshot), { recursive: true });
        await page.screenshot({ path: landingScreenshot, animations: 'disabled' });
        await info.attach('public-landing-page', { path: landingScreenshot, contentType: 'image/png' });
        await page.getByRole('button', { name: 'Use Example Motor', exact: true }).click();
        await expect(page.getByRole('navigation', { name: 'Motor workflow' })).toBeVisible();
        // The example is the robot-joint motor the landing page draws, ready to solve and with no label.
        await expect(page.getByText(/Robot-joint outrunner 40p\/36s/).first()).toBeVisible();
        await expect(page.locator('.design-health-panel .design-health-score-label')).toHaveText('Ready to solve');
        await expect(page.getByText(/Experimental motor combination|Not publicly qualified/)).toHaveCount(0);
        await page.getByRole('button', { name: 'Design file menu', exact: true }).click();
        // A mouse click on Examples hovers it first; the submenu must stay open.
        await page.getByRole('menuitem', { name: 'Examples', exact: true }).click();
        await expect(page.getByRole('menu', { name: 'Example designs', exact: true })).toBeVisible();
        const pendingDownload = page.waitForEvent('download');
        await page.getByRole('menuitem', { name: 'Save design file (.coilem)', exact: true }).click();
        const download = await pendingDownload;
        expect(download.suggestedFilename()).toMatch(/\.coilem$/);
        const savedDesign = info.outputPath('example.coilem');
        await download.saveAs(savedDesign);
        const saved = JSON.parse(await readFile(savedDesign, 'utf-8'));
        expect(saved.topology).toBe('SPM');
        const designInput = page.locator('input[type="file"][accept*=".coilem"]');
        await designInput.setInputFiles(savedDesign);
        await expect(page.locator('.project-name')).toHaveText(saved.name);
        await designInput.setInputFiles({ name: 'example.openem', mimeType: 'application/json', buffer: await readFile(savedDesign) });
        await expect(page.locator('.project-name')).toHaveText(saved.name);
        await page.getByRole('button', { name: 'Continue to Solve', exact: true }).click();
      });

      // The thermal setup, estimate, validation and reports are covered in thermal.spec.ts, where the
      // electromagnetic solve is a fixture. This rehearsal checks the two states a real run reaches.
      await test.step('thermal has its own setup and waits for a solved run', async () => {
        const modes = page.getByRole('tablist', { name: 'Setup shown', exact: true });
        await modes.getByRole('tab', { name: 'Thermal', exact: true }).click();
        await expect(page.locator('.thermal-run-controls [role=status]')).toHaveText('Thermal uses the losses of a solved run. Run the electromagnetic analysis first.');
        await page.locator('.public-solve-setup').screenshot({path: info.outputPath('thermal-setup.png'), animations:'disabled'});
        await page.getByRole('button', { name: 'Go to Electromagnetic setup', exact: true }).click();
        await expect(modes.getByRole('tab', { name: 'Electromagnetic', exact: true })).toHaveAttribute('aria-selected', 'true');
      });

      await test.step('solve the sinusoidal example and download its reports', async () => {
        await openSetupSection(page, 'operating');
        await expect(page.getByRole('radio', { name: /Sinusoidal/ })).toHaveAttribute('aria-checked', 'true');
        await solveRehearsal(page, 'sinusoidal');
        await expect(page.locator('.public-report-provenance')).toContainText('Sinusoidal');
        await downloadReports(page, info, 'sinusoidal');
        await checkPerformanceRegressions(page);
      });

      await test.step('a run solved without losses is told how to get a thermal estimate', async () => {
        await page.getByRole('tab', { name: 'Thermal', exact: true }).click();
        const notice = page.getByRole('region', { name: 'Thermal setup', exact: true });
        await expect(notice).toContainText("Thermal estimates use this run's losses");
        await expect(notice).toContainText('Losses & efficiency');
        await page.getByRole('tab', { name: 'Torque', exact: true }).click();
      });

      await test.step('replay inputs and solve ideal six-step', async () => {
        // Keep the debounced preview in flight while checking that replay controls
        // remain usable. A background preview must not claim the operation lock.
        let releasePreview!: () => void;
        let previewStarted!: () => void;
        const previewReleased = new Promise<void>((resolve) => { releasePreview = resolve; });
        const pendingPreview = new Promise<void>((resolve) => { previewStarted = resolve; });
        await page.route('**/preview', async (route) => {
          previewStarted();
          await previewReleased;
          await route.continue();
        }, { times: 1 });
        try {
          await openMoreRunActions(page);
          // Distinguish a slow mesh response from a control that stays disabled after meshing.
          const [meshResponse] = await Promise.all([
            page.waitForResponse(
              response => response.request().method() === 'POST' && new URL(response.url()).pathname === '/solver/mesh-preview',
              { timeout: 180_000 },
            ),
            test.step('restore the saved settings', async () => {
              await page.getByRole('button', { name: 'Rerun settings', exact: true }).click();
              // The restore message is a short toast: read it before waiting on the mesh.
              await expect(page.getByRole('status').filter({ hasText: /settings restored/ })).toBeVisible();
            }),
          ]);
          expect(meshResponse.ok(), `Mesh preview returned HTTP ${meshResponse.status()}`).toBe(true);
          await pendingPreview;
          await openSetupSection(page, 'plan');
          // The plan must be usable while the background geometry preview is still held.
          await expect(page.getByRole('button', { name: REHEARSAL_PLAN.button })).toBeEnabled({ timeout: 60_000 });
        } finally {
          releasePreview();
        }
        await expect(page.getByRole('button', { name: /Run analysis/ })).toBeVisible({ timeout: 60_000 });
        await expect(page.getByRole('navigation', { name: 'Motor workflow' }).getByRole('button', { name: /Results$/ })).toBeDisabled();
        await openSetupSection(page, 'operating');
        await page.getByRole('radio', { name: /Ideal six-step/ }).click();
        await expect(page.getByLabel(/Conducting phase current/)).toBeVisible();
        await solveRehearsal(page, 'ideal_six_step_120');
        const command = page.getByRole('region', { name: 'Ideal six-step command states' });
        await expect(command).toBeVisible();
        await expect(command.locator('li > strong')).toHaveText(['S1', 'S2', 'S3', 'S4', 'S5', 'S6']);
        await expect(page.locator('.public-report-provenance')).toContainText('Ideal six-step (120°)');
        await downloadReports(page, info, 'ideal_six_step_120');
      });

      const completed = (await runList(page)).filter((run) => run.status === 'complete');
      expect(completed).toHaveLength(2);
      const savedModes: string[] = [];
      for (const run of completed) {
        const response = await page.request.get(`${apiUrl}/runs/${run.project_slug}/${run.run_id}`, { maxRetries: 2 });
        expect(response.ok()).toBe(true);
        const stored = await response.json();
        expect(stored.integrity.valid).toBe(true);
        expect(stored.request.resolved_config.solve_params.solve_quality).toBe(REHEARSAL_PLAN.quality);
        savedModes.push(stored.request.resolved_config.solve_params.excitation_mode);
        expect(Number.isFinite(stored.result.summary.avg_torque_Nm)).toBe(true);
        expect(stored.result.torque_waveform.electrical_angle_deg.length).toBeGreaterThan(2);
        await info.attach(`summary-${stored.request.resolved_config.solve_params.excitation_mode}`, {
          body: JSON.stringify({ summary: stored.result.summary, solve_metadata: stored.result.solve_metadata }, null, 2),
          contentType: 'application/json',
        });
      }
      expect(savedModes.sort()).toEqual(['ideal_six_step_120', 'sinusoidal']);

      await test.step('navigate saved-run comparison and history', async () => {
        await page.getByRole('button', { name: 'Compare runs', exact: true }).click();
        await expect(page.getByText('Descriptive run comparison', { exact: true })).toBeVisible();
        await expect(page.locator('[aria-label="Run comparison metric differences"]')).toBeVisible();
        await page.getByRole('tab', { name: 'Back EMF overlay', exact: true }).click();
        await page.getByRole('button', { name: 'Previous runs', exact: true }).click();
        const history = page.getByRole('dialog', { name: 'Previous runs' });
        await expect(history.getByRole('region', { name: 'Saved runs' })).toContainText('used');
        await expect(history.locator('.run-history-row').first()).toBeVisible();
        await expect(history.getByLabel('Run A · baseline')).toHaveCount(0);
        await page.getByRole('button', { name: 'Close previous runs', exact: true }).click();
        // Returning to Solve schedules a validation that briefly disables Run again.
        // Wait for that refresh before checking the button and starting the cancellation test.
        const refreshed = page.waitForResponse((response) => (
          response.request().method() === 'POST' && new URL(response.url()).pathname === '/solve/validate'
      ), { timeout: 180_000 });
        await page.getByRole('button', { name: '← Back to Solve', exact: true }).click();
        expect((await refreshed).ok()).toBe(true);
      });

      await test.step('cancel a later run while preserving both completed records', async () => {
        const runButton = page.getByRole('button', { name: 'Run again', exact: true });
        await expect(runButton).toBeEnabled();
        const started = page.waitForResponse((response) => response.request().method() === 'POST' && new URL(response.url()).pathname === '/solve/stream');
        await runButton.click();
        expect((await started).ok()).toBe(true);
        await page.getByRole('button', { name: '■ Cancel solve', exact: true }).click();
        await expect(page.getByText('Analysis canceled. The previous completed result is still available.', { exact: true })).toBeVisible({ timeout: 60_000 });
        await expect(page.getByRole('region', { name: 'Completed solver results' })).toBeVisible();
        await expect(page.getByRole('button', { name: 'Full results →', exact: true })).toBeVisible();
        const retained = (await runList(page)).filter((run) => run.status === 'complete');
        expect(retained.map((run) => run.run_id).sort()).toEqual(completed.map((run) => run.run_id).sort());
        for (const run of retained) {
          const response = await page.request.get(`${apiUrl}/runs/${run.project_slug}/${run.run_id}`, { maxRetries: 2 });
          expect((await response.json()).integrity.valid).toBe(true);
        }
      });
      expect(nonLocalRequests).toEqual([]);
      expect(pageErrors).toEqual([]);
      expect(duplicateKeyWarnings).toEqual([]);
    });
  });
});


test.describe('with the 3D motor', () => {
  test.use({ motor3D: 'drawn' });

  test('loads both exact Pyleecan Prius cases through the public Design and Solve routes', async ({ page }) => {
    // Observe the rendered motor origin so the real wheel handler and drawing
    // transform must agree, including the shifted frame beside the phase scope.
    await page.addInitScript(() => {
      const original = CanvasRenderingContext2D.prototype.createRadialGradient;
      CanvasRenderingContext2D.prototype.createRadialGradient = function (...args) {
        const [x, y, inner, , , outer] = args;
        if (this.canvas.matches('.motor-canvas') && Math.abs(inner / outer - 0.82 / 1.2) < 1e-9) {
          this.canvas.dataset.motorOrigin = JSON.stringify([x - outer * 0.04 / 1.2, y - outer * 0.09 / 1.2]);
          this.canvas.dataset.motorRadius = String(outer / 1.2);
        }
        return original.apply(this, args);
      };
    });
    await page.goto('/');
    await expect(page.getByRole('status', { name: 'Local backend: ready', exact: true })).toBeVisible();
    await openSpmExample(page);
    for (const [label, caseId, temperature] of [
      ['Pyleecan Prius 8p48s · BEMF', 'prius-2004-tutorial-bemf-v1', 20],
      ['Pyleecan Prius 8p48s · Loaded torque', 'prius-2004-loaded-torque-v1', 60],
    ] as const) {
      await page.getByRole('button', { name: 'Design file menu', exact: true }).click();
      await page.getByRole('menuitem', { name: 'Examples', exact: true }).hover();
      const previewed = page.waitForResponse(r => r.request().method() === 'POST' && new URL(r.url()).pathname === '/preview' && r.request().postDataJSON()?.reference_case === caseId);
      await page.getByRole('menuitem', { name: new RegExp(`^${label}`) }).click();
      const response = await previewed;
      expect(response.status(), await response.text()).toBe(200);
      const request = response.request().postDataJSON();
      expect(request.solve_params.magnet_temperature_C).toBe(temperature);
      expect(request.winding.coil_span).toBe(6);
      expect(request.solve_params.max_nonlinear_iterations).toBe(200);
      const data = await response.json();
      expect(data.regions.filter((r: {loops?: unknown[]}) => r.loops?.length)).toHaveLength(91);
      expect(data.regions.find((r: {region_type: string}) => r.region_type === 'rotor_core').loops).toHaveLength(10);
      expect(data.metadata.phase_current_convention).toBe('pyleecan_d_axis');
      await page.getByRole('button', { name: 'Show 2D motor view', exact: true }).click();
      await page.getByRole('button', { name: 'Stop and reset preview', exact: true }).click();
      await page.getByRole('button', { name: 'Phases', exact: true }).click();
      const phaseCanvas = page.getByLabel('geometry motor view, phases layer', { exact: true });
      await expect(phaseCanvas).toHaveAttribute('data-motor-origin', /\[/);
      const before = JSON.parse((await phaseCanvas.getAttribute('data-motor-origin'))!) as number[];
      const radius = Number(await phaseCanvas.getAttribute('data-motor-radius'));
      const bounds = (await phaseCanvas.boundingBox())!;
      // The scope must be visible: at this width the motor is right of centre.
      expect(before[0]).toBeGreaterThan(bounds.width / 2 + 50);
      await page.mouse.move(bounds.x + before[0], bounds.y + before[1]);
      await page.mouse.wheel(0, -Math.log(2) / 0.0012);
      await expect(page.getByRole('button', { name: 'Fit motor to view', exact: true })).toBeEnabled();
      await expect.poll(async () => Number(await phaseCanvas.getAttribute('data-motor-radius')) / radius).toBeCloseTo(2, 3);
      // Chromium rounds wheel pointer coordinates to CSS pixels.
      await expect.poll(async () => {
        const after = JSON.parse((await phaseCanvas.getAttribute('data-motor-origin'))!) as number[];
        return Math.hypot(after[0] - before[0], after[1] - before[1]);
      }).toBeLessThan(1.5);
      await page.getByRole('button', { name: 'Fit motor to view', exact: true }).click();
      await page.getByRole('button', { name: 'Phases', exact: true }).click();
      await expect(page.getByText('Published Pyleecan geometry, winding and materials are fixed.', { exact: false })).toBeVisible();
      await expect(page.getByText('No affiliation with or endorsement by EOMYS, the Pyleecan project, or Toyota.', { exact: false })).toBeVisible();
      await page.getByRole('button', { name: 'Show layout view', exact: true }).click();
      await expect(page.locator('.wl-ring-slot')).toHaveCount(48);
      await expect(page.locator('.wl-ring-end-turn')).toHaveCount(24);
      const slot13 = page.locator('.wl-ring-number').filter({ hasText: /^13$/ });
      expect(Number(await slot13.getAttribute('y'))).toBeGreaterThan(250);
      await page.getByRole('button', { name: 'Show 2D motor view', exact: true }).click();
      await expect(page.getByRole('button', { name: 'Continue to Solve', exact: true })).toBeEnabled();
      const checked = await page.request.post(`${apiUrl}/solve/validate`, { data: request });
      expect(checked.status()).toBe(200);
      expect((await checked.json()).valid).toBe(true);
      const validated = page.waitForResponse(r => r.request().method() === 'POST' && new URL(r.url()).pathname === '/solve/validate');
      await page.getByRole('button', { name: 'Continue to Solve', exact: true }).click();
      const validation = await validated;
      expect(validation.status()).toBe(200);
      expect((await validation.json()).valid).toBe(true);
      expect(validation.request().postDataJSON().solver).toBe('magneto2d');
      await openSetupSection(page, 'operating');
      await expect(page.getByText(`Pyleecan software reference · ${temperature}°C magnets`, { exact: false })).toBeVisible();
      await expect(page.getByText('No affiliation with or endorsement by EOMYS, the Pyleecan project, or Toyota.', { exact: false })).toBeVisible();
      await page.getByRole('button', { name: '← Back to Design', exact: true }).click();
    }
    await page.getByRole('button', { name: 'Show 2D motor view', exact: true }).click();
    await page.screenshot({ path: fileURLToPath(new URL('../test-results/prius-reference.png', import.meta.url)), fullPage: true });
    await page.getByRole('button', { name: 'Show 3D motor view', exact: true }).click();
    await expect(page.getByRole('button', { name: 'Show 2D motor view', exact: true })).toBeVisible();
    await expect(page.getByText('Loading reference geometry…', { exact: true })).toBeHidden();
    await expect(page.locator('.public-viewport-message')).toHaveCount(0);
    await page.screenshot({ path: fileURLToPath(new URL('../test-results/prius-reference-3d.png', import.meta.url)), fullPage: true });
  });
});

// Zero current is a distinct presentation path: mean cogging torque is close
// to zero, so its percentage ripple must not be presented as a useful metric.
test('shows the cogging swing and exports a report for a real zero-current solve', async ({ page }, info) => {
  await page.goto('/');
  await openSpmExample(page);
  await page.getByRole('button', { name: 'Continue to Solve', exact: true }).click();
  await openSetupSection(page, 'operating');
  const current = page.getByLabel(/^Phase Current/);
  await current.fill('0');
  await current.blur();
  await openSetupSection(page, 'plan');
  await page.getByRole('button', { name: /Preview.*Coarse mesh/ }).click();
  const submitted = page.waitForRequest((request) => request.method() === 'POST' && new URL(request.url()).pathname === '/solve/stream');
  await page.getByRole('button', { name: '▶ Run analysis', exact: true }).click();
  expect((await submitted).postDataJSON().config.solve_params.current_amplitude_A).toBe(0);
  const completed = page.getByRole('region', { name: 'Completed solver results' });
  await expect(completed).toBeVisible({ timeout: 600_000 });
  await expect(completed).toContainText('Cogging torque p-p');
  await expect(completed.locator('tr').filter({ hasText: 'Torque ripple' }).first()).not.toContainText('%');
  await page.getByRole('button', { name: 'Full results →', exact: true }).click();
  await expect(page.getByText(/^Cogging torque p-p/).first()).toBeVisible();
  const downloaded = page.waitForEvent('download');
  await page.getByRole('button', { name: 'Download PDF', exact: true }).click();
  const report = await downloaded;
  expect(await report.failure()).toBeNull();
  await report.saveAs(info.outputPath('zero-current.pdf'));
});

test('cut magnets reach the solve request and survive a saved design', async ({ page }, info) => {
  await page.addInitScript(() => { Object.defineProperty(window, 'showSaveFilePicker', { configurable: true, value: undefined }); });
  await page.goto('/');
  await openSpmExample(page);
  const openRotor = async () => {
    const header = page.locator('button[aria-controls="param-group-content-rotor"]');
    if ((await header.getAttribute('aria-expanded')) !== 'true') await header.click();
  };
  const field = (name: string) => page.getByRole('spinbutton', { name, exact: true });
  const source = page.getByRole('combobox', { name: 'Magnet Resistivity', exact: true });
  const enter = async (name: string, value: string) => { await field(name).fill(value); await field(name).blur(); };
  const saved = async (name: string) => {
    await page.getByRole('button', { name: 'Design file menu', exact: true }).click();
    const pending = page.waitForEvent('download');
    await page.getByRole('menuitem', { name: 'Save design file (.coilem)', exact: true }).click();
    const path = info.outputPath(name);
    await (await pending).saveAs(path);
    return { path, design: JSON.parse(await readFile(path, 'utf8')) };
  };
  await openRotor();
  await expect(field('Pieces Across Width')).toHaveValue('1');
  await expect(source).toHaveValue('grade');
  await expect(field('Entered Resistivity')).toHaveCount(0);
  const plain = await saved('whole-magnets.coilem');
  expect(JSON.stringify(plain.design)).not.toMatch(/magnet_segments|magnet_resistivity/);

  // An entry outside the limits comes back inside them, and an empty one keeps the value.
  for (const [typed, kept] of [['101', '100'], ['250', '100'], ['2.6', '3'], ['0', '1'], ['', '1']]) {
    await enter('Pieces Across Width', typed);
    await expect(field('Pieces Across Width')).toHaveValue(kept);
  }
  await enter('Pieces Across Width', '4');
  await enter('Pieces Along Stack', '10');
  await source.selectOption('entered');
  for (const [typed, kept] of [['0', '1.3'], ['', '1.3'], ['-2', '1.3'], ['2e12', '1.3'], ['1.5', '1.5']]) {
    await enter('Entered Resistivity', typed);
    await expect(field('Entered Resistivity')).toHaveValue(kept);
  }
  await expect(page.locator('.design-health-panel .design-health-score-label')).toHaveText('Ready to solve');
  await source.scrollIntoViewIfNeeded();
  await page.locator('.public-parameter-panel').screenshot({ path: info.outputPath('magnet-loss-inputs.png') });
  const cut = await saved('cut-magnets.coilem');
  expect(cut.design.rotor).toMatchObject({ magnet_segments_across_width: 4, magnet_segments_along_stack: 10 });
  expect(cut.design.materials.magnet_resistivity_uohm_m).toBe(1.5);

  // Another design in between, so that the values can only come from the file.
  const designInput = page.locator('input[type="file"][accept*=".coilem"]');
  await designInput.setInputFiles(plain.path);
  await openRotor();
  await expect(field('Pieces Across Width')).toHaveValue('1');
  await designInput.setInputFiles(cut.path);
  await openRotor();
  await expect(field('Pieces Across Width')).toHaveValue('4');
  await expect(field('Pieces Along Stack')).toHaveValue('10');
  await expect(field('Entered Resistivity')).toHaveValue('1.5');

  await source.selectOption('grade');
  await enter('Pieces Along Stack', '1');
  await expect(field('Entered Resistivity')).toHaveCount(0);
  await page.route('**/solve/stream', route => route.abort());
  await page.getByRole('button', { name: 'Continue to Solve', exact: true }).click();
  const submitted = page.waitForRequest(request => request.method() === 'POST' && new URL(request.url()).pathname === '/solve/stream');
  await page.getByRole('button', { name: '▶ Run analysis', exact: true }).click();
  const { config } = (await submitted).postDataJSON();
  expect(config.rotor.magnet_segments_across_width).toBe(4);
  expect(config.rotor).not.toHaveProperty('magnet_segments_along_stack');
  expect(config.materials).not.toHaveProperty('magnet_resistivity_uohm_m');
});

test('a very small magnet resistivity stays as the design file has it', async ({ page }, info) => {
  await page.addInitScript(() => { Object.defineProperty(window, 'showSaveFilePicker', { configurable: true, value: undefined }); });
  await page.goto('/');
  await openSpmExample(page);
  const save = async (name: string) => {
    await page.getByRole('button', { name: 'Design file menu', exact: true }).click();
    const pending = page.waitForEvent('download');
    await page.getByRole('menuitem', { name: 'Save design file (.coilem)', exact: true }).click();
    const path = info.outputPath(name);
    await (await pending).saveAs(path);
    return { path, design: JSON.parse(await readFile(path, 'utf8')) };
  };
  const open = async (path: string) => {
    await page.locator('input[type="file"][accept*=".coilem"]').setInputFiles(path);
    const header = page.locator('button[aria-controls="param-group-content-rotor"]');
    if ((await header.getAttribute('aria-expanded')) !== 'true') await header.click();
  };
  const field = page.getByRole('spinbutton', { name: 'Entered Resistivity', exact: true });

  const { design } = await save('from-the-grade.coilem');
  design.materials.magnet_resistivity_uohm_m = 0.005;
  const small = info.outputPath('small.coilem');
  await writeFile(small, JSON.stringify(design));
  await open(small);
  await expect(field).toHaveValue('0.005');
  await field.focus();
  await page.keyboard.press('Tab');
  await expect(field).not.toBeFocused();
  await expect(field).toHaveValue('0.005');
  for (const refused of ['0', '-1', '']) {
    await field.fill(refused);
    await field.blur();
    await expect(field).toHaveValue('0.005');
  }
  const again = await save('small-again.coilem');
  expect(again.design.materials.magnet_resistivity_uohm_m).toBe(0.005);
  await open(again.path);
  await expect(field).toHaveValue('0.005');

  await page.route('**/solve/stream', route => route.abort());
  await page.getByRole('button', { name: 'Continue to Solve', exact: true }).click();
  const submitted = page.waitForRequest(request => request.method() === 'POST' && new URL(request.url()).pathname === '/solve/stream');
  await page.getByRole('button', { name: '▶ Run analysis', exact: true }).click();
  expect((await submitted).postDataJSON().config.materials.magnet_resistivity_uohm_m).toBe(0.005);
});

for (const analysis of ['Back EMF', 'Cogging torque'] as const) {
  test(`runs standalone ${analysis} from the Analysis section`, async ({ page }, info) => {
    test.setTimeout(180_000);
    await page.goto('/');
    await expect(page.getByRole('status', { name: 'Local backend: ready', exact: true })).toBeVisible();
    await openSpmExample(page);
    await page.getByRole('button', { name: 'Continue to Solve', exact: true }).click();
    await openSetupSection(page, 'analysis');
    const torque = page.getByRole('checkbox', { name: 'Torque', exact: true });
    const backEmf = page.getByRole('checkbox', { name: 'Back EMF', exact: true });
    const cogging = page.getByRole('checkbox', { name: 'Cogging torque', exact: true });
    const losses = page.getByRole('checkbox', { name: 'Losses & efficiency', exact: true });
    await expect(torque).toBeChecked();
    await expect(backEmf).toBeChecked();
    await expect(cogging).not.toBeChecked();
    await expect(losses).not.toBeChecked();
    if (analysis === 'Cogging torque') await cogging.check();
    await torque.uncheck();
    if (analysis === 'Cogging torque') await backEmf.uncheck();
    await openSetupSection(page, 'plan');
    await page.getByRole('button', { name: /Preview.*Coarse mesh/ }).click();
    const run = page.getByRole('button', { name: '▶ Run analysis', exact: true });
    await expect(run).toBeEnabled({ timeout: 120_000 });
    if (analysis === 'Back EMF') {
      await page.getByRole('button', { name: /Custom.*Choose the electrical-angle step/ }).click();
      const step = page.getByLabel('Step Size (° elec)', { exact: true });
      await step.fill('30');
      await step.blur();
    }
    await expect(run).toBeEnabled();
    await expect(page.getByRole('region', { name: 'Excitation: no current', exact: true })).toContainText('0 A');
    await expect(page.locator('.public-quality-list').getByText(analysis === 'Back EMF' ? 'Back EMF 12' : 'Cogging 13', { exact: true })).toBeVisible();
    // Switching presets keeps the selected work. The collapsed section lists it.
    await expect(page.locator('button[aria-controls="param-group-content-analysis"]')).toContainText(analysis === 'Back EMF' ? 'Back EMF' : 'Cogging');
    await openSetupSection(page, 'analysis');
    await page.screenshot({ path: info.outputPath('analysis-options.png'), animations: 'disabled' });
    const submitted = page.waitForRequest((request) => request.url().endsWith('/solve/stream'));
    const finished = page.waitForResponse((response) => response.url().endsWith('/solve/stream'));
    await run.click();
    const request = (await submitted).postDataJSON();
    expect(request.config.solve_options.torque_sweep).toBe(false);
    expect(request.config.solve_options.losses_efficiency).toBe(false);
    expect(request.config.solve_options.back_emf).toBe(analysis === 'Back EMF');
    expect(request.config.solve_options.thd_analysis).toBe(false);
    expect((await finished).ok()).toBe(true);
    await expect(page.getByRole('region', { name: 'Completed solver results' })).toBeVisible({ timeout: 120_000 });
    const stream = await (await finished).text();
    const complete = stream.split('\n\n').find((event) => event.startsWith('event: complete'));
    expect(complete).toBeTruthy();
    const payload = JSON.parse(complete!.split('\n').find((line) => line.startsWith('data: '))!.slice(6));
    expect(payload.summary.avg_torque_Nm).toBeNull();
    expect(payload.torque_waveform.torque_Nm).toEqual([]);
    expect(payload.solve_metadata.rotor_positions).toBe(1);
    expect(payload.solve_metadata.current_amplitude_A).toBe(0);
    expect(payload.summary.loss_breakdown).toBeNull();
    if (analysis === 'Cogging torque') {
      await page.getByRole('button', { name: 'Field solution', exact: true }).click();
      await expect(page.getByRole('button', { name: 'Play field clockwise', exact: true })).toBeEnabled({ timeout: 120_000 });
      await expect(page.getByRole('button', { name: 'Stator-current-only field, permanent-magnet remanence disabled', exact: true })).toBeDisabled();
      await page.getByRole('button', { name: 'Play field clockwise', exact: true }).click();
      await expect(page.getByRole('button', { name: 'Pause clockwise field playback', exact: true })).toBeVisible();
    }
    await page.getByRole('button', { name: 'Full results →', exact: true }).click();
    const report = page.locator('.public-report-stage');
    await expect(report.getByRole('tab', { name: 'Torque', exact: true })).toHaveCount(0);
    await expect(report.getByRole('tab', { name: 'Torque–speed', exact: true })).toHaveCount(0);
    await expect(report.locator('.public-result-hero')).toHaveCount(0);
    await expect(report.getByRole('heading', { name: 'Losses & efficiency', exact: true })).toHaveCount(0);
    if (analysis === 'Back EMF') {
      await expect(report.getByRole('tab', { name: 'Back EMF', exact: true })).toHaveAttribute('aria-selected', 'true');
      await expect(report.locator('.public-result-emf')).toBeVisible();
    } else {
      await expect(report.getByRole('tab', { name: 'Cogging', exact: true })).toHaveAttribute('aria-selected', 'true');
      await expect(report.getByRole('tab', { name: 'Back EMF', exact: true })).toHaveCount(0);
      await expect(report.locator('.cogging-card')).toBeVisible();
    }
    await page.screenshot({ path: info.outputPath('standalone-results.png'), animations: 'disabled' });
  });
}

test('runs a standalone torque–speed map from Analysis and reopens its saved settings', async ({ page }, info) => {
  test.setTimeout(900_000);
  await page.goto('/');
  await openSpmExample(page);
  await page.getByRole('button', { name: 'Continue to Solve', exact: true }).click();
  await openSetupSection(page, 'analysis');
  const selectedMap = page.getByRole('checkbox', { name: 'Torque–speed map', exact: true });
  await expect(selectedMap).not.toBeChecked();
  await selectedMap.check();
  await page.getByRole('checkbox', { name: 'Torque', exact: true }).uncheck();
  await page.getByRole('checkbox', { name: 'Back EMF', exact: true }).uncheck();
  const settings = page.getByRole('region', { name: 'Torque–speed map settings', exact: true });
  await expect(settings.getByLabel('Peak current', { exact: true })).toHaveValue('60');
  // The example motor carries its own supply (EXAMPLE_DC_BUS_V, #274), not the 48 V app default.
  await expect(settings.getByLabel('DC bus', { exact: true })).toHaveValue('96');
  await settings.getByLabel('Drive control', { exact: true }).selectOption('least_loss');
  await openSetupSection(page, 'plan');
  await page.getByRole('button', { name: /Preview.*Coarse mesh/ }).click();
  const run = page.getByRole('button', { name: '▶ Run analysis', exact: true });
  await expect(run).toBeEnabled({ timeout: 120_000 });
  await openSetupSection(page, 'analysis');
  await expect(selectedMap).toBeChecked();
  await expect(settings.getByLabel('Drive control', { exact: true })).toHaveValue('least_loss');
  await page.screenshot({ path: info.outputPath('torque-speed-setup.png'), animations: 'disabled' });
  const submitted = page.waitForRequest((request) => request.url().endsWith('/solve/stream'));
  const finished = page.waitForResponse((response) => response.url().endsWith('/solve/stream'));
  await run.click();
  const request = (await submitted).postDataJSON().config;
  expect(request.solve_options.torque_speed_envelope).toBe(true);
  expect(request.solve_options.torque_sweep).toBe(false);
  expect(request.solve_options.back_emf).toBe(false);
  expect(request.solve_options.losses_efficiency).toBe(false);
  expect(request.torque_speed_analysis.control).toBe('least_loss');
  await expect(page.getByRole('region', { name: 'Completed solver results', exact: true })).toBeVisible({ timeout: 780_000 });
  const stream = await (await finished).text();
  expect(stream).toContain('torque_speed_map');
  const complete = stream.split('\n\n').find((event) => event.startsWith('event: complete'));
  expect(complete).toBeTruthy();
  const payload = JSON.parse(complete!.split('\n').find((line) => line.startsWith('data: '))!.slice(6));
  expect(payload.torque_waveform.torque_Nm).toEqual([]);
  expect(payload.solve_metadata.rotor_positions).toBe(1);
  expect(payload.torque_speed_analysis.map.points).toHaveLength(35);
  expect(payload.torque_speed_analysis.map.points.every((point) => point.status === 'ok')).toBe(true);
  await page.getByRole('button', { name: 'Full results →', exact: true }).click();
  await expect(page.getByRole('tab', { name: 'Torque–speed', exact: true })).toHaveAttribute('aria-selected', 'true');
  await expect(page.getByRole('tab', { name: 'Torque', exact: true })).toHaveCount(0);
  await expect(page.getByRole('tab', { name: 'Back EMF', exact: true })).toHaveCount(0);
  await expect(page.getByRole('heading', { name: 'Torque–speed and efficiency', exact: true })).toBeVisible();
  await expect(page.getByRole('group', { name: 'Envelope quantity', exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: /^Solve map/ })).toHaveCount(0);
  await expect(page.getByRole('spinbutton')).toHaveCount(0);
  await page.screenshot({ path: info.outputPath('torque-speed-results.png'), animations: 'disabled' });
  await openMoreRunActions(page);
  await page.getByRole('button', { name: 'Rerun settings', exact: true }).click();
  await openSetupSection(page, 'analysis');
  await expect(selectedMap).toBeChecked();
  await expect(settings.getByLabel('Drive control', { exact: true })).toHaveValue('least_loss');
  await expect(settings.getByLabel('DC bus', { exact: true })).toHaveValue('96');
});

test('Compare handles standalone analyses and missing legacy waveform arrays', async ({ page }) => {
  const errors: string[] = [];
  const solveRequests: string[] = [];
  page.on('pageerror', (error) => errors.push(error.message));
  page.on('request', (request) => {
    const path = new URL(request.url()).pathname;
    if (['/solve', '/solve/stream', '/performance/map/stream'].includes(path)) solveRequests.push(path);
  });
  const summary = { avg_torque_Nm: null, torque_ripple_pct: null, back_emf_fundamental_V: null,
    peak_flux_density_teeth_T: 1.2, peak_flux_density_yoke_T: 1, solve_time_s: 2 };
  const metadata = { solver_name: 'magneto2d-test', current_amplitude_A: 0, rotor_positions: 1 };
  const emptyTorque = { electrical_angle_deg: [], torque_Nm: [] };
  const emptyEmf = { electrical_angle_deg: [], phase_a_V: [], phase_b_V: [], phase_c_V: [] };
  const results = {
    map: { summary, solve_metadata: metadata, torque_waveform: {}, back_emf_waveform: {} },
    cogging: { summary: { ...summary, cogging: { peak_to_peak_Nm: 0.2, first_harmonic_Nm: 0.1 } },
      solve_metadata: metadata, torque_waveform: emptyTorque, back_emf_waveform: emptyEmf },
    cogging2: { summary: { ...summary, cogging: { peak_to_peak_Nm: 0.3, first_harmonic_Nm: 0.25 } },
      solve_metadata: metadata, torque_waveform: emptyTorque, back_emf_waveform: emptyEmf },
    zero: { summary: { ...summary, cogging: { peak_to_peak_Nm: 0, first_harmonic_Nm: 0 } },
      solve_metadata: metadata, torque_waveform: emptyTorque, back_emf_waveform: emptyEmf },
    emf: { summary: { ...summary, back_emf_fundamental_V: 2 }, solve_metadata: metadata, torque_waveform: {},
      back_emf_waveform: { electrical_angle_deg: [0, 90, 180, 270], phase_a_V: [0, 2, 0, -2], phase_b_V: [-1, 1, 1, -1], phase_c_V: [1, -1, -1, 1] } },
    torque: { summary: { ...summary, avg_torque_Nm: 4, torque_ripple_pct: 2 }, solve_metadata: { ...metadata, current_amplitude_A: 10 },
      torque_waveform: { electrical_angle_deg: [0, 30], torque_Nm: [3.9, 4.1] }, back_emf_waveform: {} },
    cogging_samples: { summary: { ...summary, cogging: { peak_to_peak_Nm: 0.004, first_harmonic_Nm: 0.002 } },
      solve_metadata: metadata, torque_waveform: {}, back_emf_waveform: {},
      cogging_torque_waveform: { electrical_angle_deg: [0, 15, 30], torque_Nm: [0, 0.002, -0.002] } },
  };
  await page.route('**/runs', (route) => route.fulfill({ json: {
    storage: { used_bytes: 1000, max_bytes: 10000, available_bytes: 9000, accepting_new_runs: true },
    runs: Object.keys(results).map((key) => ({ project_slug: 'regression', run_id: key, project_name: key,
      status: 'complete', solver_name: 'magneto2d-test', completed_at: '2026-11-04T02:00:00Z' })),
  } }));
  await page.route('**/runs/regression/*/comparison', (route) => {
    const key = new URL(route.request().url()).pathname.split('/').at(-2) as keyof typeof results;
    return route.fulfill({ json: { result: results[key] } });
  });
  await openViewportHarness(page, 'run-comparison');
  const dialog = page.getByRole('region', { name: 'Compare saved runs', exact: true });
  await expect(dialog.getByRole('tab', { name: 'Torque–speed', exact: true })).toHaveAttribute('aria-selected', 'true');
  await expect(dialog.getByRole('tablist', { name: 'Comparison plots', exact: true }).getByRole('tab')).toHaveText(['Torque–speed', 'Fields']);
  await expect(dialog.getByRole('region', { name: 'Torque–speed comparison', exact: true })).toContainText('A torque–speed map was not recorded for this run.');
  await expect(dialog.getByText('Peak tooth B', { exact: true })).toBeVisible();
  await expect(dialog.getByRole('region', { name: 'Losses and efficiency comparison', exact: true })).toContainText('Losses & efficiency were not recorded for either run.');
  const coggingRow = (label: string) => dialog.locator('.public-run-compare-metrics tbody tr').filter({
    has: page.getByText(label, { exact: true }),
  });
  await expect(coggingRow('Cogging torque p-p').locator('td')).toHaveText(['— N·m', '0.200 N·m', '— N·m', '—']);
  await expect(coggingRow('Cogging fundamental').locator('td')).toHaveText(['— N·m', '0.100 N·m', '— N·m', '—']);
  await dialog.getByLabel('Run B · candidate').selectOption('regression/emf');
  await expect(coggingRow('Cogging torque p-p')).toHaveCount(0);
  await expect(coggingRow('Cogging fundamental')).toHaveCount(0);
  await expect(dialog.getByRole('tab', { name: 'Back EMF overlay', exact: true })).toHaveAttribute('aria-selected', 'true');
  await expect(dialog.getByRole('tab', { name: 'Torque overlay', exact: true })).toHaveCount(0);
  await expect(dialog.getByText('Run A not computed · Run B 4 positions', { exact: true })).toBeVisible();
  await dialog.getByLabel('Run A · baseline').selectOption('regression/torque');
  await dialog.getByRole('tab', { name: 'Torque overlay', exact: true }).click();
  await expect(dialog.getByText('Torque comparison', { exact: true })).toBeVisible();
  await expect(dialog.getByText('Run A 2 positions · Run B not computed', { exact: true })).toBeVisible();
  await dialog.getByLabel('Run A · baseline').selectOption('regression/cogging');
  await dialog.getByLabel('Run B · candidate').selectOption('regression/cogging2');
  await expect(coggingRow('Cogging torque p-p').locator('td')).toHaveText(['0.200 N·m', '0.300 N·m', '+0.100 N·m', '+50.0%']);
  await expect(coggingRow('Cogging fundamental').locator('td')).toHaveText(['0.100 N·m', '0.250 N·m', '+0.150 N·m', '+150.0%']);
  await dialog.getByLabel('Run A · baseline').selectOption('regression/zero');
  await expect(coggingRow('Cogging torque p-p').locator('td')).toHaveText(['0.00 N·m', '0.300 N·m', '+0.30 N·m', '—']);
  await dialog.getByLabel('Run A · baseline').selectOption('regression/cogging_samples');
  await expect(dialog.getByRole('tab', { name: 'Cogging overlay', exact: true })).toHaveAttribute('aria-selected', 'true');
  await expect(dialog.getByRole('tab', { name: 'Torque overlay', exact: true })).toHaveCount(0);
  await expect(dialog.getByRole('tab', { name: 'Back EMF overlay', exact: true })).toHaveCount(0);
  await expect(dialog.getByRole('img', { name: 'Cogging torque comparison waveform', exact: true }).locator('path[stroke]')).toHaveCount(1);
  await expect(dialog.getByText('Run A 0–30° electrical · Run B not recorded', { exact: true })).toBeVisible();
  const singleCoggingLegend = dialog.locator('.public-waveform-legend[aria-label="Cogging torque comparison series"]').getByRole('button');
  await singleCoggingLegend.click();
  await expect(dialog.getByRole('status').filter({ hasText: 'All curves are hidden.' })).toBeVisible();
  await singleCoggingLegend.click();
  await expect(dialog.getByRole('img', { name: 'Cogging torque comparison waveform', exact: true })).toBeVisible();
  await page.route('**/runs', route => route.fulfill({ json: {
    storage: { used_bytes: 0, max_bytes: 10000, available_bytes: 10000, accepting_new_runs: true }, runs: [],
  } }));
  await page.reload();
  await expect(dialog.getByText('Complete one more Magneto2D analysis to compare two runs.', { exact: true })).toBeVisible();
  await expect(dialog.getByRole('status').filter({ hasText: /Loading saved runs|Preparing comparison/ })).toHaveCount(0);
  expect(errors).toEqual([]);
  expect(solveRequests).toEqual([]);
});


test('Previous runs lists every saved run with its numbers, opens one with a click and confirms a delete', async ({ page }) => {
  // Times are built and read in this machine's own time zone, with the browser's clock held at 16:59.
  const at = (day: number, hour: number, minute: number) => new Date(2026, 10, day, hour, minute, 3).toISOString();
  await page.clock.setFixedTime(new Date(2026, 10, 14, 16, 59));
  let storage = { used_bytes: 1_500_000_000, max_bytes: 10_000_000_000, available_bytes: 8_500_000_000, accepting_new_runs: true,
    field_playback_keep_latest_per_project: 5 };
  const runs = [
    { project_slug: 'alpha', run_id: 'a2', project_name: 'Alpha motor', status: 'complete', solver_name: 'magneto2d-test', path: '/runs/a2',
      started_at: at(14, 12, 9), completed_at: at(14, 12, 10), size_bytes: 55_200_000,
      run_setup: { id: 'rated', name: 'Rated point', version: 1, kind: 'user', includes_numerics: true },
      operating_point: { current_A: 30, current_convention: 'rms', speed_rpm: 2400, current_angle_deg: 0, excitation_mode: 'sinusoidal' },
      headline: { mean_torque_Nm: 11.164, efficiency_pct: 95.24, back_emf_fundamental_V: 31.19, solve_time_s: 9.61 } },
    { project_slug: 'alpha', run_id: 'a1', project_name: 'Alpha motor', status: 'cancelled', path: '/runs/a1', started_at: at(14, 12, 5), size_bytes: 11_100 },
    { project_slug: 'beta', run_id: 'b1', project_name: 'Beta outrunner', status: 'complete', solver_name: 'magneto2d-test', path: '/runs/b1',
      started_at: at(13, 1, 46), completed_at: at(13, 1, 47), size_bytes: 236_000_000, field_playback_removed_at: at(14, 9, 0),
      operating_point: { current_A: 10, current_convention: 'plateau', speed_rpm: 8000, excitation_mode: 'ideal_six_step_120' },
      headline: { mean_torque_Nm: 0.064, back_emf_fundamental_V: 2.29, cogging_peak_to_peak_Nm: 0.004 } },
  ];
  const opened: string[] = [];
  await page.route('**/runs', route => route.fulfill({ json: { storage, runs } }));
  await page.route('**/runs/beta/b1', route => {
    if (route.request().method() !== 'DELETE') return route.fallback();
    runs.splice(runs.findIndex(run => run.run_id === 'b1'), 1);
    storage = { ...storage, used_bytes: 1_264_000_000, available_bytes: 8_736_000_000 };
    return route.fulfill({ json: { status: 'deleted', run_id: 'b1', storage } });
  });
  await page.route('**/runs/alpha/a2', route => { opened.push('a2'); return route.fulfill({ status: 404, json: { detail: 'Not needed here.' } }); });
  await page.goto('/');
  await openSpmExample(page);
  await page.getByRole('button', { name: 'Previous runs', exact: true }).click();
  const dialog = page.getByRole('dialog', { name: 'Previous runs', exact: true });
  const list = dialog.getByRole('region', { name: 'Saved runs', exact: true });

  // The runs are there at once: no section to open first, and no comparison in the way.
  const rows = list.locator('.run-history-row');
  await expect(rows).toHaveCount(3);
  await expect(list.locator('.run-history-day')).toHaveText(['Today', 'Yesterday']);
  await expect(dialog.getByText('Manage stored runs', { exact: false })).toHaveCount(0);
  for (const gone of ['Run A · baseline', 'Export CSV', 'What changed?']) await expect(dialog.getByText(gone, { exact: false })).toHaveCount(0);
  await expect(list.getByRole('columnheader')).toHaveText(['Time', 'Run', 'Torque', 'Efficiency', 'Back EMF', 'Size', 'Actions']);

  // A row says when, what, how it was driven and what it gave.
  const rated = list.locator('[data-run-id="a2"]');
  await expect(rated.locator('td')).toContainText(['12:10', 'Alpha motor', '11.16 N·m', '95.2%', '31.2 V', '52.6 MB']);
  await expect(rated).toContainText('Rated point');
  await expect(rated).toContainText('30.0 A rms · 2,400 rpm');
  await expect(rated).toContainText('9.61 s');
  const outrunner = list.locator('[data-run-id="b1"]');
  await expect(outrunner).toContainText('10.0 A plateau · 8,000 rpm · six-step · cogging 0.00400 N·m p-p');
  await expect(outrunner).toContainText('playback removed');
  await expect(outrunner.locator('td').nth(3)).toHaveText('—');
  const cancelled = list.locator('[data-run-id="a1"]');
  await expect(cancelled).toContainText('Cancelled');
  await expect(cancelled).toContainText('No result was saved.');
  await expect(cancelled.getByRole('button', { name: 'Open results', exact: true })).toHaveCount(0);

  // Storage is one line, with the policy behind its help button.
  await expect(list).toContainText('1.40 GB of 9.31 GB used');
  await list.getByRole('button', { name: 'About saved-run storage', exact: true }).click();
  await expect(page.getByText('never removed automatically', { exact: false })).toBeVisible();
  await page.keyboard.press('Escape');

  // The filter shows one design's runs.
  const filter = list.getByRole('group', { name: 'Show runs of', exact: true });
  await expect(filter.getByRole('button')).toHaveText(['All 3', 'Alpha motor 2', 'Beta outrunner 1']);
  await filter.getByRole('button', { name: /^Beta outrunner/ }).click();
  await expect(rows).toHaveCount(1);

  // Deleting asks first, and Cancel puts the row back as it was.
  await outrunner.getByRole('button', { name: 'Delete run', exact: true }).click();
  await expect(outrunner.getByRole('button', { name: 'Open results', exact: true })).toHaveCount(0);
  await outrunner.getByRole('button', { name: 'Cancel', exact: true }).click();
  await expect(outrunner.getByRole('button', { name: 'Open results', exact: true })).toBeVisible();
  await outrunner.getByRole('button', { name: 'Delete run', exact: true }).click();
  await outrunner.getByRole('button', { name: 'Delete permanently', exact: true }).click();
  await expect(list.getByRole('status')).toContainText('Deleted the Beta outrunner run');
  // Its design is gone with it, so the list returns to every run.
  await expect(rows).toHaveCount(2);
  await expect(filter.getByRole('button')).toHaveCount(0);
  await expect(list).toContainText('1.18 GB of 9.31 GB used');

  // One click anywhere on a finished run opens it; a click on a cancelled run does nothing.
  await cancelled.locator('td').nth(1).click();
  expect(opened).toEqual([]);
  await rated.locator('td').nth(2).click();
  await expect.poll(() => opened).toEqual(['a2']);
  // A run that cannot be read says why, and the list stays open and usable.
  await expect(list.getByRole('alert')).toBeVisible();
  await expect(list.getByRole('status')).toHaveCount(0);
  await expect(rated.getByRole('button', { name: 'Open results', exact: true })).toBeEnabled();
});

test('Compare waits for the run list and for each run before it offers a choice', async ({ page }) => {
  let releaseRuns: () => void = () => {};
  let releaseComparisons: () => void = () => {};
  const runsHeld = new Promise<void>(resolve => { releaseRuns = resolve; });
  const comparisonsHeld = new Promise<void>(resolve => { releaseComparisons = resolve; });
  const records = [0, 1].map(index => ({ project_slug: 'multi', run_id: `r${index}`, project_name: 'Comparison motor',
    status: 'complete', solver_name: 'magneto2d-test', completed_at: `2026-11-14T12:0${index}:00Z` }));
  await page.route('**/runs', async route => {
    await runsHeld;
    await route.fulfill({ json: { runs: records, storage: { used_bytes: 1000, max_bytes: 10000, available_bytes: 9000, accepting_new_runs: true } } });
  });
  await page.route('**/runs/*/*/comparison', async route => {
    await comparisonsHeld;
    await route.fulfill({ json: multiRunFixture(Number(new URL(route.request().url()).pathname.split('/').at(-2)!.slice(1))) });
  });
  await openViewportHarness(page, 'run-comparison');
  const compare = page.getByRole('region', { name: 'Compare saved runs', exact: true });
  try {
    await expect(compare.getByRole('status').filter({ hasText: 'Loading saved runs…' })).toBeVisible();
    await expect(compare.getByLabel('Run A · baseline')).toBeDisabled();
    await expect(compare.getByLabel('Run B · candidate')).toBeDisabled();
    await expect(compare.getByText('Complete one more Magneto2D analysis to compare two runs.', { exact: true })).toHaveCount(0);
    releaseRuns();
    await expect(compare.getByRole('status').filter({ hasText: 'Preparing comparison…' })).toBeVisible();
    await expect(compare.getByLabel('Run A · baseline')).toBeEnabled();
    await expect(compare.getByText('Complete one more Magneto2D analysis to compare two runs.', { exact: true })).toHaveCount(0);
  } finally {
    releaseRuns();
    releaseComparisons();
  }
  await expect(compare.getByRole('region', { name: 'Run comparison metric differences', exact: true })).toBeVisible();
  await expect(compare.getByRole('status').filter({ hasText: /Loading saved runs|Preparing comparison/ })).toHaveCount(0);
});

test('Open results shows the stored report and Rerun settings opens Solve', async ({ page }) => {
  const errors: string[] = [];
  page.on('pageerror', error => errors.push(error.message));
  const fixture = JSON.parse(execFileSync(process.env.COILEM_TEST_PYTHON || 'python', ['-c', `
from tests.test_analysis_options import config, result_for
print(result_for(config(torque_sweep=True, back_emf=True)).model_dump_json())
`], { cwd: fileURLToPath(new URL('../..', import.meta.url)), encoding: 'utf8' }));
  const design = JSON.parse(await readFile(new URL('../../benchmarks/abcd-v1.5/fixtures/spm_8p12s_example_shoed.json', import.meta.url), 'utf8'));
  const run = { project_slug: 'reopened-motor', run_id: 'stored', project_name: 'Reopened motor', status: 'complete',
    solver_name: fixture.solve_metadata.solver_name, completed_at: '2026-11-14T12:00:00Z', path: '' };
  await page.route('**/runs', route => route.fulfill({ json: {
    storage: { used_bytes: 1000, max_bytes: 10000, available_bytes: 9000, accepting_new_runs: true }, runs: [run],
  } }));
  let releaseStored: () => void = () => {};
  const storedHeld = new Promise<void>(resolve => { releaseStored = resolve; });
  await page.route('**/runs/reopened-motor/stored', async route => {
    await storedHeld;
    await route.fulfill({ json: {
      integrity: { valid: true }, project: { openem_schema_version: 4, name: 'Reopened motor', ...design },
      request: { submitted: { solver: 'magneto2d' }, resolved_config: design }, result: fixture,
      saved_run: { ...run, schema_version: 'coilem.solve_run.v2' },
    } });
  });
  await page.goto('/');
  await openSpmExample(page);
  await page.getByRole('button', { name: 'Previous runs', exact: true }).click();
  const dialog = page.getByRole('dialog', { name: 'Previous runs', exact: true });
  const storedRow = dialog.locator('[data-run-id="stored"]');
  await storedRow.getByRole('button', { name: 'Open results', exact: true }).click();
  // A stored result takes time to read. The dialog stays and says so, rather than showing the page behind it.
  try {
    await expect(dialog.getByRole('status')).toContainText('Loading the Reopened motor run');
    await expect(storedRow.getByRole('button', { name: 'Loading…', exact: true })).toBeDisabled();
    await expect(storedRow.getByRole('button', { name: 'Delete run', exact: true })).toBeDisabled();
    await expect(page.getByRole('heading', { name: 'Electromagnetic performance', exact: true })).toHaveCount(0);
  } finally {
    releaseStored();
  }
  await expect(page.getByRole('heading', { name: 'Electromagnetic performance', exact: true })).toBeVisible();
  await expect(dialog).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Download PDF', exact: true })).toBeVisible();
  await page.getByRole('button', { name: '← Back to Solve', exact: true }).click();
  await expect(page.getByRole('button', { name: 'Run again', exact: true })).toBeEnabled({ timeout: 120_000 });
  await page.getByRole('button', { name: 'View Results →', exact: true }).click();
  await openMoreRunActions(page);
  await page.getByRole('button', { name: 'Rerun settings', exact: true }).click();
  await expect(page.getByText(/^Saved settings restored/)).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Electromagnetic performance', exact: true })).toHaveCount(0);
  expect(errors).toEqual([]);
});

test('a download message stays with its run when another saved run is opened', async ({ page }) => {
  const fixture = JSON.parse(execFileSync(process.env.COILEM_TEST_PYTHON || 'python', ['-c', `
from tests.test_analysis_options import config, result_for
print(result_for(config(torque_sweep=True, back_emf=True)).model_dump_json())
`], { cwd: fileURLToPath(new URL('../..', import.meta.url)), encoding: 'utf8' }));
  const design = JSON.parse(await readFile(new URL('../../benchmarks/abcd-v1.5/fixtures/spm_8p12s_example_shoed.json', import.meta.url), 'utf8'));
  const runs = ['first', 'second'].map(run_id => ({ project_slug: 'two-runs', run_id, project_name: 'Two runs', status: 'complete',
    solver_name: fixture.solve_metadata.solver_name, completed_at: '2026-11-14T12:00:00Z', path: '' }));
  await page.route('**/runs', route => route.fulfill({ json: {
    storage: { used_bytes: 1000, max_bytes: 10000, available_bytes: 9000, accepting_new_runs: true }, runs,
  } }));
  for (const run of runs) {
    await page.route(`**/runs/two-runs/${run.run_id}`, route => route.fulfill({ json: {
      integrity: { valid: true }, project: { openem_schema_version: 4, name: 'Two runs', ...design },
      request: { submitted: { solver: 'magneto2d' }, resolved_config: design }, result: fixture,
      saved_run: { ...run, schema_version: 'coilem.solve_run.v2' },
    } }));
  }
  // The first CSV arrives at once. The next one waits until the other run is on screen.
  let held: Promise<void> | null = null;
  await page.route('**/runs/two-runs/*/report.csv*', async route => {
    await held;
    await route.fulfill({ contentType: 'text/csv', body: 'report_schema,1\n' });
  });
  const saved = page.getByRole('region', { name: 'Saved solve run', exact: true });
  const message = saved.locator('.public-export-status');
  const openRun = async (id: string) => {
    await page.getByRole('button', { name: 'Previous runs', exact: true }).click();
    const dialog = page.getByRole('dialog', { name: 'Previous runs', exact: true });
    await dialog.locator(`[data-run-id="${id}"]`).getByRole('button', { name: 'Open results', exact: true }).click();
    await expect(dialog).toHaveCount(0);
    await expect(saved.locator('.public-saved-run-summary')).toHaveAttribute('title', new RegExp(`Run ${id}\\.`));
  };
  const downloadCsv = async () => {
    await openMoreRunActions(page);
    await page.getByRole('button', { name: 'Download CSV', exact: true }).click();
  };

  await page.goto('/');
  await openSpmExample(page);
  await openRun('first');
  await downloadCsv();
  await expect(message).toHaveText('Downloaded the immutable CSV data.');
  await openRun('second');
  await expect(message).toHaveCount(0);

  let release: () => void = () => {};
  held = new Promise<void>(resolve => { release = resolve; });
  await downloadCsv();
  await expect(message).toHaveText('Preparing stored CSV…');
  await openRun('first');
  await expect(message).toHaveCount(0);
  await expect(saved.getByRole('button', { name: 'Download PDF', exact: true })).toBeEnabled();
  const late = page.waitForEvent('download');
  release();
  await late;
  await expect(message).toHaveCount(0);
});


for (const hasPrevious of [true, false]) {
test(`Compare 2.0: Results ${hasPrevious ? 'selects the previous completed project run and shows input differences' : 'explains when no previous project run exists'}`, async ({ page }, info) => {
  const errors: string[] = [], solves: string[] = [];
  page.on('pageerror', error => errors.push(error.message));
  page.on('request', request => {
    if (['/solve', '/solve/stream', '/performance/map/stream'].includes(new URL(request.url()).pathname)) solves.push(request.url());
  });
  const fixture = JSON.parse(execFileSync(process.env.COILEM_TEST_PYTHON || 'python', ['-c', `
from tests.test_analysis_options import config, result_for
print(result_for(config(torque_sweep=True, back_emf=True)).model_dump_json())
`], { cwd: fileURLToPath(new URL('../..', import.meta.url)), encoding: 'utf8' }));
  const baseline = JSON.parse(await readFile(new URL('../../tests/fixtures/spm_4p12s_simple.json', import.meta.url), 'utf8'));
  baseline.rotor.magnet_thickness_mm = 4;
  baseline.solve_params.current_amplitude_A = 20;
  baseline.solve_params.current_amplitude_convention = 'rms';
  delete baseline.solve_params.max_nonlinear_iterations;
  const candidate = structuredClone(baseline);
  candidate.rotor.magnet_thickness_mm = 4.5;
  candidate.solve_params.current_amplitude_A = 30;
  candidate.solve_params.max_nonlinear_iterations = 120;
  const current = { project_slug: 'comparison-motor', run_id: 'current', project_name: 'Compare motor',
    status: 'complete', solver_name: fixture.solve_metadata.solver_name, completed_at: '2026-11-14T12:00:00Z', path: '',
    run_setup: { id: 'profile-1', name: 'Report', version: 2, kind: 'user', includes_numerics: true } };
  const records = [
    { ...current, project_slug: 'another-motor', run_id: 'unrelated', completed_at: '2026-11-14T11:59:00Z' },
    { ...current, run_id: 'newer', completed_at: '2026-11-14T13:00:00Z' },
    { ...current, run_id: 'failed', status: 'failed', completed_at: '2026-11-14T11:58:00Z' },
    ...(hasPrevious ? [
      { ...current, run_id: 'older', completed_at: '2026-11-14T10:00:00Z' },
      { ...current, run_id: 'legacy', completed_at: '2026-11-14T09:00:00Z', run_setup: undefined },
      { ...current, run_id: 'partial', completed_at: '2026-11-14T10:30:00Z' },
      { ...current, run_id: 'previous', completed_at: '2026-11-14T11:00:00Z', run_setup: { ...current.run_setup, version: 1 } },
    ] : []), current,
  ];
  let releaseRuns: () => void = () => {};
  let releaseComparisons: () => void = () => {};
  const runsGate = new Promise<void>(resolve => { releaseRuns = resolve; });
  const comparisonsGate = new Promise<void>(resolve => { releaseComparisons = resolve; });
  await page.route('**/runs', async route => {
    await runsGate;
    return route.fulfill({ json: {
      storage: { used_bytes: 1000, max_bytes: 10000, available_bytes: 9000, accepting_new_runs: true }, runs: records,
    } });
  });
  await page.route('**/runs/*/*/comparison', async route => {
    await comparisonsGate;
    const id = new URL(route.request().url()).pathname.split('/').at(-2);
    const setup = { id: 'profile-1', name: 'Report', version: id === 'current' ? 2 : 1, kind: 'user', includes_numerics: true };
    const counts = { meshes_built: id === 'current' ? 48 : 42, meshes_rotated: id === 'current' ? 8 : 0, solves: id === 'current' ? 192 : 144, field_frames: id === 'current' ? 96 : 72 };
    const time = id === 'current' ? [90, 45, 30, 15] : [60, 30, 20, 10];
    const result = { ...fixture, solve_metadata: { ...fixture.solve_metadata,
      time_breakdown: id === 'legacy' ? null : { schema_version: 'coilem.solve_time_breakdown.v1', elapsed_s: time[0],
        elapsed_steps: ['meshing', 'field_solve', 'packaging'].map((key, index) => ({ key, seconds: time[index + 1] })),
        steps: [{ key: 'meshing', work_s: 99999, parts: [] }], counts } },
      cogging_torque_waveform: id === 'legacy' ? {} : id === 'current'
        ? { electrical_angle_deg: [0, 10, 20, 30], torque_Nm: [0.001, 0.003, -0.003, 0.001] }
        : { electrical_angle_deg: [0, 15, 30, 45, 60], torque_Nm: [0, 0.002, 0, -0.002, 0] },
    };
    const loss = { speed_rpm: 3000, phase_current_rms_A: 20, electromagnetic_torque_Nm: 3.02,
      shaft_torque_Nm: id === 'current' ? 2.93 : 2.86, electromagnetic_power_W: id === 'current' ? 960 : 950,
      phase_resistance_ohm: 0.05, winding_temperature_C: 80,
      input_power_W: 1000, shaft_power_W: id === 'current' ? 920 : 900,
      efficiency_pct: id === 'current' ? 92 : 90, efficiency_status: 'experimental', efficiency_status_reason: 'Recorded efficiency scope.',
      copper_loss_W: id === 'current' ? 40 : 50, copper_active_loss_W: id === 'current' ? 25 : 30, copper_end_winding_loss_W: id === 'current' ? 15 : 20,
      iron_loss_W: id === 'current' ? 30 : 40, iron_hysteresis_loss_W: id === 'current' ? 20 : 40, iron_eddy_loss_W: id === 'current' ? 10 : 0,
      iron_loss_status: 'experimental', iron_loss_status_reason: 'Recorded iron-loss scope.', mechanical_loss_W: 10, total_loss_W: id === 'current' ? 80 : 100 };
    result.summary = { ...result.summary, loss_breakdown: id === 'legacy' ? null : id === 'partial'
      ? { ...loss, efficiency_pct: null, efficiency_status: 'unavailable', efficiency_status_reason: 'Efficiency needs the iron loss.',
        iron_loss_W: null, iron_hysteresis_loss_W: null, iron_eddy_loss_W: null, iron_loss_status: 'unavailable',
        iron_loss_status_reason: 'Needs one full electrical cycle.', total_loss_W: 60, shaft_power_W: 940 }
      : loss,
      winding_resistance: { status: 'qualified', status_reason: 'Recorded resistance scope.' } };
    return route.fulfill({ json: { result, ...(id !== 'legacy' ? { inputs: {
      config: id === 'current' ? candidate : baseline, solver: 'magneto2d', solver_name: fixture.solve_metadata.solver_name, run_setup: setup,
    } } : {}) } });
  });
  await page.route('**/runs/comparison-motor/current', route => route.fulfill({ json: {
    integrity: { valid: true }, project: { openem_schema_version: 4, name: 'Compare motor', ...candidate },
    request: { submitted: { solver: 'magneto2d' }, resolved_config: candidate }, result: fixture,
    saved_run: { ...current, schema_version: 'coilem.solve_run.v2' },
  } }));
  await page.goto('/');
  await openSpmExample(page);
  await page.getByRole('button', { name: 'Previous runs', exact: true }).click();
  const dialog = page.getByRole('dialog', { name: 'Previous runs', exact: true });
  try {
    await expect(dialog.getByRole('status').filter({ hasText: 'Loading saved runs…' })).toBeVisible();
    releaseRuns();
    await expect(dialog.locator('[data-run-id="current"]')).toBeVisible();
    await expect(dialog.getByRole('status').filter({ hasText: 'Loading saved runs…' })).toHaveCount(0);
  } finally {
    releaseRuns();
    releaseComparisons();
  }
  // The dialog lists runs and nothing else: comparing is done in Results.
  await expect(dialog.getByRole('region', { name: 'What changed between runs', exact: true })).toHaveCount(0);
  await expect(dialog.getByText('To compare runs, open one and choose Compare runs in Results.', { exact: true })).toBeVisible();
  await dialog.locator('[data-run-id="current"]').getByRole('button', { name: 'Open results', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Electromagnetic performance', exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Compare with previous run', exact: true }).click();
  const left = page.getByRole('combobox', { name: 'Run A · baseline', exact: true });
  const right = page.getByRole('combobox', { name: 'Run B · candidate', exact: true });
  await expect(right).toHaveValue('comparison-motor/current');
  await expect(right.locator('option[value="comparison-motor/current"]')).toHaveText(/^Compare motor · Report · 11\/14\/26 (?:[01]\d|2[0-3]):[0-5]\d:[0-5]\d$/);
  await expect(right).not.toContainText('Magneto2D');
  if (hasPrevious) {
    await expect(left).toHaveValue('comparison-motor/previous');
    await expect(left.locator('option[value="comparison-motor/legacy"]')).toContainText('Setup not recorded');
    const changes = page.getByRole('region', { name: 'What changed between runs', exact: true });
    await expect(changes).toBeVisible();
    await expect(changes.locator('[data-input-path="config.rotor.magnet_thickness_mm"] td')).toHaveText(['4 mm', '4.5 mm']);
    await expect(changes.locator('[data-input-path="config.solve_params.current_amplitude_A"] td')).toHaveText(['20 A rms', '30 A rms']);
    await expect(changes.locator('[data-input-path="config.solve_params.max_nonlinear_iterations"] td')).toHaveText(['Not recorded', '120']);
    await expect(changes.locator('[data-input-path="run_setup.version"] td')).toHaveText(['1', '2']);
    const details = changes.getByRole('rowgroup', { name: 'Recorded run details', exact: true });
    await expect(details.getByRole('row', { name: /^Saved setup/ })).toHaveCount(0); // The Saved setup rows carry it.
    await expect(details.getByRole('row', { name: /^Actual mesh/ }).locator('td')).toHaveText(Array(2).fill('native · magnetomesh · Medium · geometry_ir_magnetomesh'));
    await expect(details.getByRole('rowheader', { name: 'Torque extraction', exact: true })).toBeVisible();
    await expect(details.getByRole('rowheader', { name: 'Excitation identity', exact: true })).toBeVisible();
    await expect(details.getByRole('rowheader', { name: 'Completed', exact: true })).toBeVisible();
    await expect(page.locator('.public-run-compare-identities')).toHaveCount(0);
    const timing = page.getByRole('region', { name: 'Solve time breakdown comparison', exact: true });
    await expect(timing.getByRole('row', { name: /^Meshing/ }).locator('td')).toHaveText(['30.0 s', '45.0 s', '+15.0 s', '+50.0%']);
    await expect(timing.getByRole('row', { name: /^Solver time/ }).locator('td')).toHaveText(['60.0 s', '90.0 s', '+30.0 s', '+50.0%']);
    await expect(timing.getByRole('row', { name: /^Meshes rotated/ }).locator('td')).toHaveText(['0', '8', '+8', '—']);
    await expect(timing.getByRole('row', { name: /^Field solves/ }).locator('td')).toHaveText(['144', '192', '+48', '+33.3%']);
    const losses = page.getByRole('region', { name: 'Losses and efficiency comparison', exact: true });
    const lossRow = (label: string) => losses.getByRole('rowheader', { name: label, exact: true }).locator('..');
    await expect(lossRow('Efficiency').locator('.public-run-compare-loss-value')).toHaveText(['90.0 %', '92.0 %']);
    await expect(lossRow('Efficiency').locator('td').nth(2)).toHaveText('+2.0 pp');
    await expect(lossRow('Copper loss').locator('.public-run-compare-loss-value')).toHaveText(['50.0 W', '40.0 W']);
    await expect(lossRow('Copper loss').locator('td').nth(2)).toHaveText('−10.0 W');
    await expect(lossRow('Total loss').locator('.public-run-compare-loss-value')).toHaveText(['100 W', '80.0 W']);
    await expect(lossRow('Stator iron, lamination eddy').locator('td').nth(3)).toHaveText('—');
    await expect(losses.getByRole('button', { name: 'Run A Efficiency: Experimental', exact: true })).toBeVisible();
    await losses.screenshot({ path: info.outputPath('compare-losses-efficiency.png') });
    await timing.screenshot({ path: info.outputPath('compare-time-breakdown.png') });
    await expect(page.getByRole('tab', { name: 'Torque overlay', exact: true })).toBeVisible();
    const metrics = page.getByRole('table', { name: 'Results comparison', exact: true });
    await expect(metrics.getByRole('columnheader')).toHaveText(['Metric', 'Run A · baseline', 'Run B · candidate', 'Δ (B − A)', 'Δ vs A (%)']);
    await expect(metrics.getByRole('rowheader', { name: 'Average torque', exact: true })).toBeVisible();
    await metrics.screenshot({ path: info.outputPath('compare-metrics-table.png') });
    const torquePlot = page.getByRole('img', { name: 'Torque comparison waveform', exact: true });
    const baselineTrace = torquePlot.locator('path[stroke="#f59e0b"]');
    const candidateTrace = torquePlot.locator('path[stroke="#22d3ee"]');
    await expect(candidateTrace).toHaveAttribute('stroke-dasharray', '7 5');
    await expect(baselineTrace).not.toHaveAttribute('stroke-dasharray');
    expect(await candidateTrace.getAttribute('d')).toBe(await baselineTrace.getAttribute('d')); // Coincident curves remain distinguishable.
    const torqueLegend = page.locator('.public-waveform-legend[aria-label="Torque comparison series"]');
    await expect(torqueLegend.getByRole('button', { name: /^Run B ·/ }).locator('i')).toHaveCSS('background-image', /repeating-linear-gradient/);
    await torquePlot.locator('../..').screenshot({ path: info.outputPath('compare-overlap-dashed.png') });
    const toggleA = torqueLegend.getByRole('button', { name: /^Run A ·/ });
    const toggleB = torqueLegend.getByRole('button', { name: /^Run B ·/ });
    await toggleA.click();
    await expect(baselineTrace).toHaveCount(0);
    await expect(toggleB).toBeEnabled();
    await toggleB.click();
    await expect(torquePlot).toHaveCount(0);
    await expect(page.getByRole('status').filter({ hasText: 'All curves are hidden.' })).toBeVisible();
    await expect(toggleA).toHaveAttribute('aria-pressed', 'false');
    await expect(toggleB).toHaveAttribute('aria-pressed', 'false');
    await toggleB.click();
    await expect(candidateTrace).toHaveAttribute('stroke-dasharray', '7 5');
    await expect(baselineTrace).toHaveCount(0);
    await toggleA.click();
    await expect(baselineTrace).toHaveCount(1);
    // Both traces can also be restored when A is the last one switched off.
    await toggleB.click();
    await toggleA.click();
    await expect(torquePlot).toHaveCount(0);
    await toggleA.click();
    await expect(baselineTrace).toHaveCount(1);
    await expect(candidateTrace).toHaveCount(0);
    await toggleB.click();
    await expect(candidateTrace).toHaveCount(1);
    await page.getByRole('tab', { name: 'Back EMF overlay', exact: true }).click();
    const emfPlot = page.getByRole('img', { name: 'Three-phase back EMF comparison waveform', exact: true });
    await expect(emfPlot.locator('path[stroke-dasharray="7 5"]')).toHaveCount(3);
    await expect(emfPlot.locator('path[stroke]:not([stroke-dasharray])')).toHaveCount(3);
    const emfToggles = page.locator('.public-waveform-legend[aria-label="Three-phase back EMF comparison series"]').getByRole('button');
    for (let index = 0; index < 6; index++) await emfToggles.nth(index).click();
    await expect(emfPlot).toHaveCount(0);
    await expect(page.getByRole('status').filter({ hasText: 'All curves are hidden.' })).toBeVisible();
    for (let index = 0; index < 6; index++) await emfToggles.nth(index).click();
    await expect(emfPlot.locator('path[stroke]')).toHaveCount(6);
    await page.getByRole('tab', { name: 'Cogging overlay', exact: true }).click();
    const coggingPlot = page.getByRole('img', { name: 'Cogging torque comparison waveform', exact: true });
    await expect(coggingPlot.locator('path[stroke]')).toHaveCount(2);
    await expect(coggingPlot.locator('path[stroke="#22d3ee"]')).toHaveAttribute('stroke-dasharray', '7 5');
    await expect(page.getByText('Run A 0–60° electrical · Run B 0–30° electrical', { exact: true })).toBeVisible();
    const coggingLegend = page.locator('.public-waveform-legend[aria-label="Cogging torque comparison series"]');
    const coggingA = coggingLegend.getByRole('button', { name: /^Run A ·/ });
    const coggingB = coggingLegend.getByRole('button', { name: /^Run B ·/ });
    await coggingA.click();
    await expect(coggingPlot.locator('path[stroke="#f59e0b"]')).toHaveCount(0);
    await coggingB.click();
    await expect(coggingPlot).toHaveCount(0);
    await expect(page.getByRole('status').filter({ hasText: 'All curves are hidden.' })).toBeVisible();
    await coggingA.click();
    await coggingB.click();
    await expect(coggingPlot.locator('path[stroke]')).toHaveCount(2);
    const coggingPlotGroup = page.getByRole('group', { name: 'Cogging torque comparison plot', exact: true });
    const coggingReadout = coggingPlot.locator('../..').getByRole('status');
    await coggingPlotGroup.press('Home');
    await expect(coggingReadout.locator('.public-waveform-readout-difference')).toContainText('+1.00 mN·m');
    await coggingPlotGroup.press('ArrowRight');
    await expect(coggingReadout).toContainText('10° electrical');
    await expect(coggingReadout).toContainText('not solved at this angle');
    await expect(coggingReadout.locator('.public-waveform-readout-difference')).toHaveCount(0);
    await coggingPlotGroup.press('Home');
    await expect(timing.locator('caption')).toContainText('Solve time breakdown');
    expect(await coggingPlot.evaluate((plot, table) => Boolean(plot.compareDocumentPosition(table as Node) & Node.DOCUMENT_POSITION_FOLLOWING), await timing.elementHandle())).toBe(true);
    await coggingPlot.locator('../..').screenshot({ path: info.outputPath('compare-cogging-overlay.png') });
    await page.screenshot({ path: info.outputPath('compare-what-changed.png'), fullPage: true });
    await left.selectOption('comparison-motor/legacy');
    await expect(lossRow('Efficiency').locator('.public-run-compare-loss-value')).toHaveText(['Not recorded', '92.0 %']);
    await expect(lossRow('Efficiency').locator('td').nth(2)).toHaveText('—');
    await expect(timing.getByRole('row', { name: /^Meshing/ }).locator('td')).toHaveText(['Not recorded', '45.0 s', '—', '—']);
    await expect(timing).toContainText('Run A: stage timings were not recorded.');
    await expect(coggingPlot.locator('path[stroke]')).toHaveCount(1);
    await expect(page.getByText('Run A not recorded · Run B 0–30° electrical', { exact: true })).toBeVisible();
    await expect(changes).toContainText('Input snapshots were not recorded for one or both runs');
    await expect(changes.locator('[data-input-path^="config."]')).toHaveCount(0); // The notice reports it once, not per field.
    await expect(page.getByText('No differences in the recorded inputs.', { exact: true })).toHaveCount(0);
    await left.selectOption('comparison-motor/partial');
    await expect(lossRow('Efficiency').locator('.public-run-compare-loss-value')).toHaveText(['Unavailable', '92.0 %']);
    await expect(lossRow('Total loss').locator('.public-run-compare-loss-value')).toHaveText(['Unavailable', '80.0 W']);
    await expect(lossRow('Known loss subtotal').locator('.public-run-compare-loss-value')).toHaveText(['60.0 W', 'Not applicable']);
    await expect(lossRow('Shaft power').locator('td').nth(2)).toHaveText('—');
    await expect(lossRow('Shaft power').locator('.public-run-compare-loss-partial')).toContainText('Partial');
    await losses.getByRole('button', { name: 'Run A Stator iron loss: Unavailable', exact: true }).click();
    await expect(page.getByRole('tooltip').filter({ hasText: 'Needs one full electrical cycle.' })).toBeVisible();
    await left.selectOption('comparison-motor/older');
    await right.selectOption('comparison-motor/previous');
    await expect(changes).toContainText('No differences in the recorded inputs.');
    await expect(changes.locator('table')).toHaveCount(1);
    await expect(details.getByRole('rowheader', { name: 'Actual mesh', exact: true })).toBeVisible();
  } else {
    await expect(left).toHaveValue('');
    await expect(page.getByRole('status').filter({ hasText: 'No earlier completed Magneto2D run' })).toBeVisible();
    await expect(page.getByRole('region', { name: 'What changed between runs', exact: true })).toHaveCount(0);
    // Manual comparison remains available; there is no automatic unrelated baseline.
    await left.selectOption('another-motor/unrelated');
    await expect(page.getByRole('region', { name: 'What changed between runs', exact: true })).toBeVisible();
  }
  expect(errors).toEqual([]);
  expect(solves).toEqual([]);
});
}

test('priority fixes: pruned playback stays static and never requests removed frames', async ({ page }, info) => {
  const requests: string[] = [];
  const errors: string[] = [];
  page.on('request', request => { if (/\/solve\/(?:field|playback)/.test(request.url())) requests.push(request.url()); });
  page.on('pageerror', error => errors.push(error.message));
  await openViewportHarness(page, 'pruned-field');
  const play = page.getByRole('button', { name: 'Play field clockwise', exact: true });
  await expect(play).toBeDisabled();
  await expect(play).toHaveAttribute('title', /removed to save disk space/);
  await expect(page.getByRole('status').filter({ hasText: 'Field playback was removed' })).toBeVisible();
  await expect(page.locator('canvas').first()).toBeVisible();
  await page.screenshot({ path: info.outputPath('pruned-playback.png') });
  expect(requests).toEqual([]);
  expect(errors).toEqual([]);
});

test('priority fixes: unavailable losses have visible reasons and a subtotal', async ({ page }, info) => {
  await openViewportHarness(page, 'losses-unavailable');
  await expect(page.getByRole('status').filter({ hasText: 'Efficiency needs the iron loss' })).toBeVisible();
  await expect(page.getByRole('status').filter({ hasText: 'full or half electrical cycle' })).toBeVisible();
  await expect(page.getByRole('row', { name: /Known loss subtotal/ })).toBeVisible();
  await expect(page.getByRole('row', { name: /^Total loss/ })).toHaveCount(0);
  await page.screenshot({ path: info.outputPath('partial-losses.png') });
});

test('the Losses card keeps its numbers and the loss map is a panel of its own', async ({ page }, info) => {
  await openViewportHarness(page, 'losses-split');
  const card = page.locator('.losses-card');
  await expect(card.getByRole('row', { name: /^Total loss/ })).toBeVisible();
  await expect(card.getByRole('row', { name: /^Efficiency/ })).toBeVisible();
  // Copper and iron loss open on their totals; their parts show when a row is opened.
  const copper = card.getByRole('button', { name: 'Copper loss', exact: true });
  await expect(copper).toHaveAttribute('aria-expanded', 'false');
  await expect(card.getByRole('button', { name: 'Stator iron loss', exact: true })).toHaveAttribute('aria-expanded', 'false');
  const endTurns = card.locator('tr').filter({ hasText: 'End turns' });
  await expect(card.getByRole('row', { name: /^Copper loss/ })).toBeVisible();
  await expect(endTurns).toHaveCount(0);
  await copper.click();
  await expect(endTurns).toBeVisible();
  // The card no longer carries the map; it says where the map is.
  await expect(card.locator('.losses-map')).toHaveCount(0);
  await expect(card).not.toHaveClass(/has-map/);
  await expect(card).toContainText('Where the loss is in the motor: the Losses tab below.');
  // The map, with its loss choices and zoom, is the panel the Losses plot tab shows.
  const panel = page.getByRole('region', { name: 'Loss map', exact: true });
  await expect(panel.getByRole('heading', { name: 'Where the loss is', exact: true })).toBeVisible();
  await expect(panel.getByRole('group', { name: 'Map zoom', exact: true })).toBeVisible();
  await expect(panel.locator('canvas')).toBeVisible();
  // Magnets are drawn as their own part and named as having no calculated loss.
  await expect(panel.locator('.losses-map-parts')).toContainText('Magnets, not on this map');
  await expect(panel.locator('.losses-map-parts')).toContainText('Rotor core, not on this map');
  // The panel has the field map's frame: 1080 px at most, with the map drawn up to 620 px.
  expect((await panel.boundingBox())!.width).toBeLessThanOrEqual(1080);
  expect((await panel.locator('canvas').boundingBox())!.width).toBeGreaterThan(400);
  await page.screenshot({ path: info.outputPath('losses-split.png') });
});

for (const width of [900, 375]) {
  test(`priority fixes: Design Health remains reachable at ${width}px`, async ({ page }, info) => {
    await page.setViewportSize({ width, height: 850 });
    await page.goto('/');
    await openSpmExample(page);
    const health = page.locator('.design-health-panel');
    await health.scrollIntoViewIfNeeded();
    await expect(health).toBeVisible();
    const box = (await health.boundingBox())!;
    expect(box.x).toBeGreaterThanOrEqual(0);
    expect(box.x + box.width).toBeLessThanOrEqual(width + 1);
    expect(box.width).toBeGreaterThan(250);
    await page.screenshot({ path: info.outputPath(`health-${width}.png`) });
  });
}

test('priority fixes: Halbach health fits split-screen and invalid diameters survive reload', async ({ page }, info) => {
  // Real app workflow: CI runners draw the UI in software, many times slower than a desktop.
  test.setTimeout(180_000);
  const errors: string[] = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.setViewportSize({ width: 900, height: 850 });
  await page.goto('/');
  await page.getByRole('button', { name: 'Halbach arrays', exact: true }).click();
  await page.getByRole('button', { name: 'Design a Halbach array', exact: true }).click();
  const health = page.getByRole('complementary', { name: 'Design health and solve controls' });
  await health.scrollIntoViewIfNeeded();
  await expect(health).toBeVisible();
  const box = (await health.boundingBox())!;
  expect(box.x + box.width).toBeLessThanOrEqual(901);
  const bore = page.getByRole('spinbutton', { name: 'Bore diameter mm', exact: true });
  await bore.fill('-5');
  await bore.blur();
  await expect(page.getByText('Bore diameter must be greater than zero.', { exact: true })).toBeVisible();
  await page.reload();
  await page.getByRole('button', { name: 'Halbach arrays', exact: true }).click();
  await page.getByRole('button', { name: 'Design a Halbach array', exact: true }).click();
  await expect(page.locator('.halbach-workspace')).toBeVisible();
  await page.screenshot({ path: info.outputPath('halbach-recovered.png') });
  expect(errors).toEqual([]);
});

test('priority fixes: a partial loaded sweep keeps its averaging warning in Results', async ({ page }) => {
  test.setTimeout(180_000);
  await page.goto('/');
  await openSpmExample(page);
  await page.getByRole('button', { name: 'Continue to Solve', exact: true }).click();
  await openSetupSection(page, 'analysis');
  await page.getByRole('checkbox', { name: 'Back EMF', exact: true }).uncheck();
  await openSetupSection(page, 'plan');
  await page.getByRole('button', { name: /Preview.*Coarse mesh/ }).click();
  await page.getByRole('button', { name: '▶ Run analysis', exact: true }).click();
  const completed = page.getByRole('region', { name: 'Completed solver results' });
  await expect(completed).toBeVisible({ timeout: 120_000 });
  await expect(completed.getByRole('status').filter({ hasText: 'Partial electrical sweep:' })).toBeVisible();
  await page.getByRole('button', { name: 'Full results →', exact: true }).click();
  await expect(page.locator('.public-report-stage').getByRole('status').filter({ hasText: 'Partial electrical sweep:' })).toBeVisible();
});

for (const width of [1500, 900, 375, 320]) {
  test(`small release fixes: horizontal field labels do not overlap at ${width}px`, async ({ page }, info) => {
    await page.setViewportSize({ width, height: 850 });
    await openViewportHarness(page, 'horizontal-legend');
    const knee = page.locator('.public-field-legend-tick.is-knee em');
    const saturation = page.locator('.public-field-legend-tick.is-saturation em');
    await expect(knee).toContainText('1.47 knee');
    await expect(saturation).toContainText('1.78 sat.');
    const a = (await knee.boundingBox())!;
    const b = (await saturation.boundingBox())!;
    expect(a.x + a.width + 2).toBeLessThanOrEqual(b.x);
    const legend = page.locator('.public-field-result-legend');
    const bounds = (await legend.boundingBox())!;
    for (const label of [knee, saturation, legend.locator('strong'), legend.locator('.is-over'), legend.locator('small')]) {
      const box = (await label.boundingBox())!;
      expect(box.x).toBeGreaterThanOrEqual(bounds.x - 1);
      expect(box.x + box.width).toBeLessThanOrEqual(bounds.x + bounds.width + 1);
    }
    const ramp = (await legend.locator('i').boundingBox())!;
    const midpoint = (await legend.locator('.is-mid').boundingBox())!;
    expect(Math.abs(midpoint.x + midpoint.width / 2 - ramp.x - ramp.width / 2)).toBeLessThan(1);
    expect((await legend.locator('.is-min').boundingBox())!.x).toBeCloseTo(ramp.x, 0);
    const max = (await legend.locator('.is-max').boundingBox())!;
    expect(max.x + max.width).toBeCloseTo(ramp.x + ramp.width, 0);
    await page.screenshot({ path: info.outputPath(`horizontal-legend-${width}.png`) });
  });
}

test('small release fixes: tutorial scale follows actual SVG fit, zoom and resize', async ({ page }) => {
  await openViewportHarness(page, 'tutorial-scale');
  const svg = page.locator('.mesh-viewer-svg');
  const bar = page.locator('.mesh-viewer-scale-bar');
  const checkScale = async () => {
    await expect(bar).toBeVisible();
    await expect.poll(async () => {
      const mm = Number.parseFloat((await bar.locator('span').textContent())!);
      const scale = await svg.locator(':scope > g[transform]').first().evaluate((g: SVGGraphicsElement) => {
        const m = g.getScreenCTM()!;
        return Math.hypot(m.a, m.b);
      });
      return Math.abs((await bar.locator('.mesh-viewer-scale-bar-line').boundingBox())!.width - mm * scale);
    }).toBeLessThan(1);
    const width = (await bar.locator('.mesh-viewer-scale-bar-line').boundingBox())!.width;
    expect(width).toBeGreaterThan(30);
    expect(width).toBeLessThanOrEqual(97);
  };
  for (const width of [1200, 900, 375]) {
    await page.setViewportSize({ width, height: 850 });
    await checkScale();
    for (let i = 0; i < 3; i++) await page.getByTitle('Zoom in', { exact: true }).click();
    await checkScale();
    await page.getByTitle('Fit to view', { exact: true }).click();
    await checkScale();
  }
});

test('a lesson in progress survives a reload and a trip to the catalog (#259)', async ({ page }) => {
  // Real Lesson 2 solves (well under a second each locally); CI draws the UI in software.
  test.setTimeout(180_000);
  await page.goto('/tutorials/lesson-2');
  await page.getByRole('radio', { name: /The two airgaps/ }).click();
  // The lab solves the wide gap as it opens.
  await page.getByRole('button', { name: 'Next: Airgap Lab →', exact: true }).click();
  const plot = page.getByRole('region', { name: 'Flux vs Airgap FEA plot', exact: true });
  await expect(plot).toContainText('1 solved');
  const expectResumed = async () => {
    // Back in the lab at the same step, with the prediction kept and the solved gap solved again.
    await expect(page.getByRole('button', { name: 'Step 2: Airgap Lab (current)', exact: true })).toBeVisible();
    await expect(plot).toContainText('1 solved');
    await expect(page.getByRole('button', { name: 'Try 3.0 mm Half →', exact: true })).toBeVisible();
  };
  await page.reload();
  await expectResumed();
  // The header's "Tutorials" crumb opens the catalog.
  await page.getByRole('button', { name: /^Tutorials Lesson 2 of \d+/ }).click();
  await expect(page).toHaveURL(/\/tutorials\/?$/);
  await page.goBack();
  await expect(page).toHaveURL(/\/tutorials\/lesson-2$/);
  await expectResumed();
  // The prediction step stays done and still holds the student's answer.
  await page.getByRole('button', { name: 'Step 1: Predict (completed)', exact: true }).click();
  await expect(page.getByRole('button', { name: 'Predict: reluctance bottleneck — Right', exact: true })).toContainText('Two airgaps');
});

function comparisonMapFixture(index: number) {
  if (index === 5) return null;
  const curve = (limit: 'peak' | 'continuous') => {
    const speeds = index === 1 ? [0, 500, 2000] : [0, 1000, 3000 + index * 500];
    const torques = [10 + index, 10 + index, 5 + index].map(value => value * (limit === 'continuous' ? 0.6 : 1));
    const power = torques.map((torque, i) => torque * speeds[i] * 2 * Math.PI / 60);
    return { limit, speed_rpm: speeds, torque_Nm: torques, power_W: power, i_d_A: [0, 0, -10], i_q_A: [20, 20, 10], phase_voltage_peak_V: [5, 10, 20],
      region: ['mtpa', 'mtpa', 'field_weakening'], base_speed_rpm: 1000 + index * 100, max_speed_rpm: speeds.at(-1), peak_power_W: Math.max(...power) };
  };
  const limits = { dc_bus_V: 48 + index * 12, modulation_index_max: 1, peak_current_A: 30 + index, continuous_current_A: index === 1 ? null : 20, max_speed_rpm: 5000 };
  return { status: index === 3 ? 'partial' : 'complete', status_reason: index === 3 ? 'Two recorded map points failed.' : null,
    settings: { preset: 'preview', control: 'mtpa', limits },
    envelope: index === 3 ? null : { kind: 'torque_speed_envelope', schema_version: 1, map_scope_key: `map-${index}`, limits,
      phase_resistance_ohm: 0.05, winding_temperature_C: 80, curves: index === 1 ? [curve('peak')] : [curve('peak'), curve('continuous')],
      status: index === 4 ? 'unavailable' : 'experimental', status_reason: index === 4 ? 'Recorded envelope unavailable.' : 'Recorded envelope coverage.' } };
}

function comparisonFieldFixture(index: number, angle = 0) {
  const plot = { angle_deg: angle, nodes_mm: [[-1, -1], [1, -1], [1, 1], [-1, 1]], triangles: [[0, 1, 2], [0, 2, 3]], regions: ['stator_iron', 'rotor_iron'],
    element_b_mag_t: [0.4 + index * 0.2, 1.2], contour_levels: [], az_min: -0.1, az_max: 0.1, n_pole_pitches: 1, total_span_deg: 360 };
  return { field_line_frame: { ...plot, noload_plot: { ...plot, element_b_mag_t: [0.2, 0.8] } } };
}

function multiRunFixture(index: number) {
  const partial = index === 3;
  const loss = index === 4 ? null : { input_power_W: 1000, shaft_power_W: 900 + index * 10, shaft_torque_Nm: 9 + index,
    efficiency_pct: partial ? null : 90 + index, efficiency_status: partial ? 'unavailable' : 'experimental', efficiency_status_reason: 'Recorded estimate.',
    copper_loss_W: 50, copper_active_loss_W: 30, copper_end_winding_loss_W: 20, iron_loss_W: partial ? null : 40,
    iron_loss_status: partial ? 'unavailable' : 'experimental', iron_loss_status_reason: 'Recorded iron loss.', mechanical_loss_W: 10, total_loss_W: partial ? 60 : 100 };
  return { fields: { snapshot_available: index !== 5, snapshot_angle_deg: index === 5 ? null : index === 1 ? 15 : 0, playback_removed: index === 3,
    frames: index === 3 || index === 5 ? [] : (index === 1 ? [0, 15] : [0, 30]).map(angle => ({ angle_deg: angle, artifact_id: `comparison-r${index}-a${angle}` })) }, result: {
    torque_speed_analysis: comparisonMapFixture(index),
    summary: { avg_torque_Nm: 10 + index, torque_ripple_pct: 5, back_emf_fundamental_V: 20 + index,
      peak_flux_density_teeth_T: 1.2, peak_flux_density_yoke_T: 1, cogging: { peak_to_peak_Nm: 0.004 }, loss_breakdown: loss,
      Ke_Vs_per_rad_mech: index === 5 ? null : 0.1 + index * 0.02,
      dq_flux_linkage: index === 5 ? null : {
        transform: 'amplitude_invariant_park', current_angle_convention: 'q_axis_gamma_flux_weakening_positive',
        d_axis_source: index === 3 ? 'applied_current_angle' : 'no_load_flux_linkage',
        i_d_A: -10 - index * 5, i_q_A: 20 + index, current_angle_deg: 26.565 + index,
        lambda_d_Wb: 0.01 + index * 0.001, lambda_q_Wb: 0.004 + index * 0.0002,
        lambda_pm_Wb: index === 3 ? null : 0.011, apparent_L_d_H: index === 3 ? null : 0.0001 + index * 0.00005,
        apparent_L_q_H: 0.0002 + index * 0.00001, torque_dq_Nm: 1.44 + index * 0.1,
        status: index === 4 ? 'unavailable' : 'qualified', status_reason: index === 4 ? 'Recorded d/q unavailable.' : 'Recorded flux qualification.',
        inductance_status: index === 4 ? 'unavailable' : 'experimental', inductance_status_reason: 'Recorded apparent inductance uncertainty.',
      } },
    solve_metadata: { solver_name: 'magneto2d-test', mesh_source: 'native', mesher: 'gmsh', mesh_density: 'normal',
      time_breakdown: index === 5 ? null : { schema_version: 'coilem.solve_time_breakdown.v1', elapsed_s: 10 + index * 5,
        elapsed_steps: ['meshing', 'field_solve', 'packaging'].map(key => ({ key, seconds: 1 + index })), steps: [],
        counts: { meshes_built: 4 + index, meshes_rotated: index, solves: 12 + index, field_frames: 0 } } },
    torque_waveform: { electrical_angle_deg: [0, 90, 180, 270], torque_Nm: [10 + index, 12 + index, 10 + index, 8 + index] },
    back_emf_waveform: { electrical_angle_deg: [0, 90, 180, 270], phase_a_V: [0, 20, 0, -20], phase_b_V: [10, 0, -10, 0], phase_c_V: [-10, -20, 10, 20] },
    cogging_torque_waveform: { electrical_angle_deg: [0, 15, 30, 45], torque_Nm: [0, 0.002, 0, -0.002] },
  }, ...(index === 5 ? {} : { inputs: { config: { rotor: { magnet_thickness_mm: 4 + index / 10 },
    solve_params: { current_amplitude_A: 20 + index, current_amplitude_convention: 'rms' } },
    run_setup: { id: `setup-${index}`, name: `Setup ${index}`, version: 1 } } }) };
}
async function multiRunPage(page: Page, view: 'run-comparison' | 'run-comparison-with-history' = 'run-comparison') {
  const records = Array.from({ length: 8 }, (_, index) => ({ project_slug: 'multi', run_id: `r${index}`, project_name: 'Comparison motor',
    status: 'complete', solver_name: 'magneto2d-test', completed_at: `2026-11-14T12:0${index}:00Z`, run_setup: { name: `Setup ${index}`, id: `setup-${index}`, version: 1 } }));
  const storage = { used_bytes: 1000, max_bytes: 10000, available_bytes: 9000, accepting_new_runs: true };
  await page.route('**/runs', route => route.fulfill({ json: { runs: records, storage } }));
  await page.route('**/runs/*/*/comparison', route => route.fulfill({ json: multiRunFixture(Number(new URL(route.request().url()).pathname.split('/').at(-2)!.slice(1))) }));
  await openViewportHarness(page, view);
  // Compare is a part of Results; 'dialog' is its region, kept as the name these tests were written with.
  return { dialog: page.getByRole('region', { name: 'Compare saved runs', exact: true }), records, storage };
}

test('Compare CSV: downloads two to six selected runs, follows the pinned baseline and blocks stale exports', async ({ page }, info) => {
  const errors: string[] = [], forbidden: string[] = [], reads: string[] = [];
  page.on('pageerror', error => errors.push(error.message));
  page.on('request', request => {
    const path = new URL(request.url()).pathname;
    if (/\/(solve|solve\/stream|performance\/(?!thermal\/latest\/).*)$/.test(path) || path.includes('/solve/field-frame/') || path.endsWith('/comparison/field')) forbidden.push(path);
    if (path.endsWith('/comparison')) reads.push(path);
  });
  const { dialog } = await multiRunPage(page);
  const button = dialog.getByRole('button', { name: 'Export CSV', exact: true });
  await expect(button).toBeVisible();
  await expect(button).toBeEnabled();
  const download = async (name: string) => {
    const before = reads.length;
    const pending = page.waitForEvent('download');
    await button.click();
    const file = await pending;
    expect(file.suggestedFilename()).toMatch(/^coilem-comparison-r\d+\.csv$/);
    const path = info.outputPath(name);
    await file.saveAs(path);
    const content = await readFile(path, 'utf8');
    expect(content.charCodeAt(0)).toBe(0xfeff);
    expect(reads.length).toBe(before);
    const rows = parseCsv(content);
    expect(rows.every((row: string[]) => row.length === rows[0].length)).toBe(true);
    return rows as string[][];
  };
  const pair = await download('comparison-two.csv');
  expect(pair[0].slice(9, 11)).toEqual(['Run A', 'Run B']);
  expect(pair.find(row => row[0] === 'Results comparison' && row[2] === 'Average torque' && row[3] === 'value')!.slice(9, 13)).toEqual(['10', '11', '1', '10']);
  for (let i = 0; i < 4; i++) {
    await dialog.getByRole('button', { name: '+ Add run', exact: true }).click();
    await expect(dialog.getByRole('combobox')).toHaveCount(3 + i);
    await expect(button).toBeEnabled();
  }
  await dialog.getByRole('button', { name: 'Pin Run C as baseline', exact: true }).click();
  const six = await download('comparison-six.csv');
  expect(six[0].slice(9, 15)).toEqual(['Run C', 'Run A', 'Run B', 'Run D', 'Run E', 'Run F']);
  expect(six.find(row => row[0] === 'Run details' && row[2] === 'Run ID')!.slice(9, 15)).toEqual(['r2', 'r0', 'r1', 'r3', 'r4', 'r5']);
  const torque = six.find(row => row[0] === 'Results comparison' && row[2] === 'Average torque' && row[3] === 'value')!;
  expect(torque[15]).toBe('-2');
  expect(Number(torque[20])).toBeCloseTo(-16.6666666667);
  expect(six.find(row => row[0] === 'Losses & efficiency' && row[2] === 'Shaft power' && row[3] === 'value')![17]).toBe('');
  expect(six.find(row => row[0] === 'Inductance & d/q' && row[2] === 'λd · d-axis flux linkage' && row[3] === 'status')![9]).toBe('qualified');
  expect(six.some(row => row[0] === 'Torque–speed samples' && row[2] === 'Power' && row[4] === 'kW')).toBe(true);
  await expect(dialog.getByRole('status').filter({ hasText: 'Exported 6 runs with Run C as the baseline.' })).toBeVisible();
  await page.setViewportSize({ width: 600, height: 950 });
  await expect(button).toBeVisible();
  const box = await button.boundingBox();
  expect(box!.x + box!.width).toBeLessThanOrEqual(600);
  await button.screenshot({ path: info.outputPath('export-csv-button.png') });

  let release: () => void = () => {};
  const held = new Promise<void>(resolve => { release = resolve; });
  let fail = true;
  await page.route('**/runs/multi/r6/comparison', async route => {
    await held;
    await route.fulfill(fail ? { status: 500, json: { detail: 'Comparison fixture is unavailable.' } } : { json: multiRunFixture(6) });
  });
  await dialog.getByRole('combobox', { name: 'Run B · candidate', exact: true }).selectOption('multi/r6');
  await expect(button).toBeDisabled();
  release();
  await expect(dialog.getByRole('alert').filter({ hasText: 'Run B' })).toBeVisible();
  await expect(button).toBeDisabled();
  fail = false;
  await dialog.getByRole('button', { name: 'Retry Run B', exact: true }).click();
  await expect(button).toBeEnabled();
  const retried = await download('comparison-after-retry.csv');
  expect(retried.find(row => row[0] === 'Run details' && row[2] === 'Run ID')!.slice(9, 15)).toEqual(['r2', 'r0', 'r6', 'r3', 'r4', 'r5']);
  expect(errors).toEqual([]); expect(forbidden).toEqual([]);
});

test('Compare reads a running point again when a calculation finishes while it is open', async ({ page }, info) => {
  const point = (efficiency: number) => ({ id: 'a'.repeat(32), kind: 'running', result: { kind: 'running_point', status: 'experimental', state: 'settled', status_reason: 'Estimate.',
    inputs: { ambient_C: 25 }, running: { efficiency_pct: efficiency, winding_temperature_C: 90, magnet_temperature_C: 60, shaft_torque_Nm: 9, shaft_power_W: 900, loss_table: { total_loss_W: 100, parts: [] } } } });
  const saved: Record<string, number | null> = { r0: 90, r1: null, r2: 80 };
  let release: () => void = () => {};
  let held: Promise<void> | null = null;
  await page.route('**/performance/thermal/latest/multi/*/running', async route => {
    const efficiency = saved[new URL(route.request().url()).pathname.split('/').at(-2)!];
    if (held) await held;
    await route.fulfill({ json: efficiency == null ? null : point(efficiency) }).catch(() => undefined);
  });
  const { dialog } = await multiRunPage(page);
  const values = dialog.getByRole('region', { name: 'Efficiency at running temperature comparison', exact: true })
    .getByRole('rowheader', { name: 'Efficiency', exact: true }).locator('..').locator('.public-run-compare-loss-value');
  const finished = () => page.evaluate(() => window.dispatchEvent(new Event('coilem-thermal-updated')));
  const exported = async (name: string) => {
    const pending = page.waitForEvent('download');
    await dialog.getByRole('button', { name: 'Export CSV', exact: true }).click();
    const path = info.outputPath(name);
    await (await pending).saveAs(path);
    return (parseCsv(await readFile(path, 'utf8')) as string[][]).find(row => row[0] === 'Efficiency at running temperature' && row[2] === 'Efficiency' && row[3] === 'value')!.slice(9, 11);
  };
  await expect(values).toHaveText(['90.0 %', 'Not calculated']);

  saved.r1 = 85;
  await finished();
  await expect(values).toHaveText(['90.0 %', '85.0 %']);
  expect(await exported('comparison-after-calculation.csv')).toEqual(['90', '85']);

  // An answer that was on its way when the next calculation finished does not replace the newer one.
  held = new Promise<void>(resolve => { release = resolve; });
  saved.r1 = 70;
  const overtaken = page.waitForRequest('**/performance/thermal/latest/multi/r1/running');
  await finished();
  await overtaken;
  held = null; saved.r1 = 88;
  await finished();
  await expect(values).toHaveText(['90.0 %', '88.0 %']);
  release();
  await page.waitForTimeout(300);
  await expect(values).toHaveText(['90.0 %', '88.0 %']);

  // A run that was off the screen while its calculation finished is read again when it comes back.
  await dialog.getByRole('combobox', { name: 'Run B · candidate', exact: true }).selectOption('multi/r2');
  await expect(values).toHaveText(['90.0 %', '80.0 %']);
  saved.r1 = 86;
  await finished();
  await dialog.getByRole('combobox', { name: 'Run B · candidate', exact: true }).selectOption('multi/r1');
  await expect(values).toHaveText(['90.0 %', '86.0 %']);
  expect(await exported('comparison-after-return.csv')).toEqual(['90', '86']);
});

test('Compare views: envelopes use rpm, independent toggles and a pinned baseline for six runs', async ({ page }, info) => {
  const forbidden: string[] = [], fieldRequests: string[] = [];
  page.on('request', request => {
    const path = new URL(request.url()).pathname;
    if (/\/(solve|solve\/stream|performance\/(?!thermal\/latest\/).*)$/.test(path)) forbidden.push(path);
    if (path.endsWith('/comparison/field') || path.includes('/solve/field-frame/')) fieldRequests.push(path);
  });
  const { dialog } = await multiRunPage(page);
  await dialog.getByRole('tab', { name: 'Torque–speed', exact: true }).click();
  const envelope = dialog.getByRole('region', { name: 'Torque–speed comparison', exact: true });
  const chart = envelope.getByRole('img', { name: 'Torque–speed comparison', exact: true });
  const metrics = envelope.getByRole('region', { name: 'Envelope metrics and drive limits', exact: true });
  const row = (name: string | RegExp) => metrics.getByRole('rowheader', { name }).locator('..');
  await expect(chart.locator('path[stroke]')).toHaveCount(2);
  await expect(chart.locator('path[stroke="#22d3ee"]')).toHaveAttribute('stroke-dasharray', '7 5');
  await envelope.getByRole('spinbutton', { name: 'Envelope readout speed' }).fill('2000');
  await expect(row(/^Torque at 2,000 rpm/).locator('td').nth(0)).toHaveText('7.50 N·m');
  await expect(row(/^Torque at 2,000 rpm/).locator('td').nth(1)).toHaveText('6.00 N·m');
  await expect(row(/^Torque at 2,000 rpm/).locator('td').nth(2)).toHaveText('−1.50 N·m');
  await envelope.getByRole('spinbutton', { name: 'Envelope readout speed' }).fill('2500');
  await expect(row(/^Torque at 2,500 rpm/).locator('td').nth(1)).toHaveText('—');
  await envelope.getByRole('button', { name: 'Hide Run A envelope', exact: true }).click();
  await expect(chart.locator('path[stroke]')).toHaveCount(1);
  await envelope.getByRole('button', { name: 'Hide Run B envelope', exact: true }).click();
  await expect(envelope.getByRole('status')).toContainText('All envelopes are hidden');
  await envelope.getByRole('button', { name: 'Show Run B envelope', exact: true }).click();
  await envelope.getByRole('button', { name: 'Show Run A envelope', exact: true }).click();
  await envelope.getByRole('button', { name: 'Power', exact: true }).click();
  await expect(envelope.getByRole('img', { name: 'Power–speed comparison', exact: true })).toBeVisible();
  for (let i = 0; i < 4; i++) {
    await dialog.getByRole('button', { name: '+ Add run', exact: true }).click();
    await expect(metrics.getByRole('columnheader')).toHaveCount(4 + i);
  }
  await dialog.getByRole('button', { name: 'Pin Run C as baseline', exact: true }).click();
  await expect(metrics.getByRole('columnheader').nth(1)).toHaveText('Run C · baseline');
  await expect(row('Base speed').locator('td[data-run-column="run-a"]')).toContainText('Δ −200 rpm · -16.7%');
  await expect(row('Envelope status').locator('td[data-run-column="run-d"]')).toHaveText('Incomplete map');
  await expect(row('Envelope status').locator('td[data-run-column="run-e"]')).toContainText('Unavailable');
  await expect(row('Envelope status').locator('td[data-run-column="run-f"]')).toHaveText('Not recorded');
  await envelope.getByRole('button', { name: 'Run A envelope: Experimental', exact: true }).click();
  await expect(page.getByRole('tooltip').filter({ hasText: 'Recorded envelope coverage.' })).toBeVisible();
  await page.keyboard.press('Escape');
  await envelope.getByRole('button', { name: 'Continuous', exact: true }).click();
  await expect(envelope.getByRole('img', { name: 'Power–speed comparison', exact: true }).locator('path[stroke]')).toHaveCount(2);
  await expect(row('Base speed').locator('td[data-run-column="run-b"]')).toContainText('Unavailable');
  await envelope.screenshot({ path: info.outputPath('envelope-comparison-six.png') });
  await page.setViewportSize({ width: 600, height: 950 });
  expect(await metrics.evaluate(element => element.scrollWidth > element.clientWidth)).toBe(true);
  await metrics.screenshot({ path: info.outputPath('envelope-comparison-narrow.png') });
  expect(fieldRequests).toEqual([]); expect(forbidden).toEqual([]);
});

test('Compare views: fields load lazily, retry, match exact angles and ignore stale responses', async ({ page }, info) => {
  const requests: string[] = [], errors: string[] = [], forbidden: string[] = [];
  let failB = true;
  let release: () => void = () => {};
  const held = new Promise<void>(resolve => { release = resolve; });
  page.on('pageerror', error => errors.push(error.message));
  page.on('request', request => {
    const path = new URL(request.url()).pathname;
    if (/\/(solve|solve\/stream|performance\/(?!thermal\/latest\/).*)$/.test(path)) forbidden.push(path);
    if (path.endsWith('/comparison/field') || path.includes('/solve/field-frame/')) requests.push(path);
  });
  await page.route('**/runs/multi/*/comparison/field', route => {
    const index = Number(new URL(route.request().url()).pathname.split('/')[3].slice(1));
    return index === 1 && failB ? route.fulfill({ status: 500, json: { detail: 'Temporary field load failure.' } })
      : route.fulfill({ json: comparisonFieldFixture(index, index === 1 ? 15 : 0) });
  });
  await page.route('**/solve/field-frame/*', async route => {
    const match = route.request().url().match(/comparison-r(\d+)-a(\d+)/)!;
    if (match[1] === '0' && match[2] === '0') await held;
    await route.fulfill({ json: comparisonFieldFixture(Number(match[1]), Number(match[2])) }).catch(() => {});
  });
  const { dialog } = await multiRunPage(page);
  await expect(dialog.getByRole('region', { name: 'Run comparison metric differences' })).toBeVisible();
  expect(requests).toEqual([]);
  await dialog.getByRole('tab', { name: 'Fields', exact: true }).click();
  const fields = dialog.getByRole('region', { name: 'Side-by-side field comparison', exact: true });
  const a = fields.getByRole('article', { name: 'Run A field', exact: true });
  const b = fields.getByRole('article', { name: 'Run B field', exact: true });
  await expect(a.getByRole('img').first()).toBeVisible();
  await expect(b.getByRole('button', { name: 'Retry Run B field', exact: true })).toBeVisible();
  failB = false;
  await b.getByRole('button', { name: 'Retry Run B field', exact: true }).click();
  await expect(b.getByRole('img').first()).toBeVisible();
  await expect(b).toContainText('Stored snapshot · 15° electrical');
  await expect(fields).toContainText('Fixed color scale · 0–2.0 T');
  await fields.getByRole('combobox', { name: 'Comparison field position' }).selectOption('30');
  await expect(a).toContainText('Recorded frame · 30° electrical');
  await expect(a.getByRole('img').first()).toBeVisible();
  await expect(b).toContainText('No field frame was recorded at 30° electrical.');
  await fields.getByRole('combobox', { name: 'Comparison field position' }).selectOption('0');
  await expect(a.getByRole('status')).toHaveText('Loading Run A field…');
  await fields.getByRole('combobox', { name: 'Comparison field position' }).selectOption('30');
  release();
  await expect(a.getByRole('img').first()).toBeVisible();
  await expect(a).toContainText('Recorded frame · 30° electrical');
  expect(requests.filter(path => path.endsWith('comparison-r0-a30')).length).toBe(1);
  await fields.getByRole('combobox', { name: 'Comparison field source' }).selectOption('pm');
  await expect(a.getByRole('img').first()).toBeVisible();
  expect(requests.filter(path => path.endsWith('comparison-r0-a30')).length).toBe(1);
  await fields.getByRole('combobox', { name: 'Comparison field position' }).selectOption('snapshot');
  await expect(b.getByRole('img').first()).toBeVisible();
  const countBefore = requests.length;
  await dialog.getByRole('button', { name: 'Pin Run B as baseline', exact: true }).click();
  await expect(fields.getByRole('article').first()).toHaveAttribute('aria-label', 'Run B field');
  await expect(b).toContainText('Run B · baseline');
  expect(requests.length).toBe(countBefore);
  await fields.screenshot({ path: info.outputPath('field-comparison-two.png') });
  await page.setViewportSize({ width: 600, height: 950 });
  await fields.screenshot({ path: info.outputPath('field-comparison-narrow.png') });
  expect(await fields.evaluate(element => element.scrollWidth <= element.clientWidth)).toBe(true);
  await page.setViewportSize({ width: 1753, height: 980 });
  const beforeAdding = requests.length;
  for (let index = 0; index < 4; index++) {
    await dialog.getByRole('button', { name: '+ Add run', exact: true }).click();
    await expect(fields.getByRole('article')).toHaveCount(3 + index);
    const added = fields.getByRole('article', { name: `Run ${String.fromCharCode(67 + index)} field`, exact: true });
    if (index < 3) await expect(added.getByRole('img').first()).toBeVisible();
    else await expect(added).toContainText('A field snapshot was not recorded.');
  }
  await expect(fields.getByRole('combobox', { name: 'Comparison field source' })).toHaveValue('pm');
  expect(requests.length).toBe(beforeAdding + 3);
  await fields.getByRole('combobox', { name: 'Comparison field position' }).selectOption('30');
  await expect(fields.getByRole('article', { name: 'Run D field', exact: true })).toContainText('Field playback was removed to free storage.');
  await expect(a).toContainText('Recorded frame · 30° electrical');
  await fields.screenshot({ path: info.outputPath('field-comparison-six.png') });
  expect(errors).toEqual([]); expect(forbidden).toEqual([]);
});

test('D/q Compare: Ke units, archived statuses and deltas follow the pinned baseline for two to six runs', async ({ page }, info) => {
  const solves: string[] = [], errors: string[] = [];
  page.on('pageerror', error => errors.push(error.message));
  page.on('request', request => {
    if (/\/(solve|solve\/stream|performance\/map\/stream)$/.test(new URL(request.url()).pathname)) solves.push(request.url());
  });
  const { dialog } = await multiRunPage(page);
  const table = dialog.getByRole('region', { name: 'Inductance and d/q comparison', exact: true });
  const metrics = dialog.getByRole('region', { name: 'Run comparison metric differences', exact: true });
  const row = (label: string) => table.getByRole('rowheader', { name: label, exact: true }).locator('..');
  const cell = (label: string, run: string) => row(label).locator(`td[data-run-column="${run}"]`);
  await expect(table.getByRole('columnheader')).toHaveText(['Metric', 'Run A · baseline', 'Run B · candidate', 'Δ (B − A)', 'Δ vs A (%)']);
  const ke = metrics.getByRole('rowheader', { name: 'Back EMF constant (Ke)', exact: true }).locator('..');
  await expect(ke.locator('td').nth(0)).toHaveText('12.83 V/krpm L-L rms');
  await expect(ke.locator('td').nth(1)).toHaveText('15.39 V/krpm L-L rms');
  await expect(ke.locator('td').nth(3)).toHaveText('+20.0%');
  await expect(cell('Ld · d-axis inductance', 'run-a')).toContainText('0.100 mH');
  await expect(cell('Ld · d-axis inductance', 'run-b')).toContainText('0.150 mH');
  await expect(row('Ld · d-axis inductance').locator('td').nth(2)).toHaveText('+0.050 mH');
  await expect(row('Ld · d-axis inductance').locator('td').nth(3)).toHaveText('+50.0%');
  await expect(cell('id · d-axis current', 'run-a')).toHaveText('-10.0 A peak');
  await expect(cell('λd · d-axis flux linkage', 'run-b')).toContainText('11.0 mWb');
  await table.getByRole('button', { name: 'Run A Ld · d-axis inductance: Experimental', exact: true }).click();
  await expect(page.getByRole('tooltip').filter({ hasText: 'Recorded apparent inductance uncertainty.' })).toBeVisible();
  await page.keyboard.press('Escape');
  await table.getByRole('button', { name: 'Run A λd · d-axis flux linkage: Qualified', exact: true }).click();
  await expect(page.getByRole('tooltip').filter({ hasText: 'Recorded flux qualification.' })).toBeVisible();
  await page.keyboard.press('Escape');

  for (let index = 0; index < 4; index++) {
    await dialog.getByRole('button', { name: '+ Add run', exact: true }).click();
    await expect(table.getByRole('columnheader')).toHaveCount(4 + index);
  }
  await dialog.getByRole('button', { name: 'Pin Run C as baseline', exact: true }).click();
  await expect(table.getByRole('columnheader')).toHaveText(['Metric', 'Run C · baseline', 'Run A · candidate', 'Run B · candidate', 'Run D · candidate', 'Run E · candidate', 'Run F · candidate']);
  await expect(cell('Ld · d-axis inductance', 'run-a').locator('.public-run-compare-cell-delta')).toHaveText('Δ −0.100 mH · -50.0%');
  await expect(cell('id · d-axis current', 'run-a').locator('.public-run-compare-cell-delta')).toHaveText('Δ +10.0 A peak · +50.0%');
  await expect(cell('λq · q-axis flux linkage', 'run-d').locator('.public-run-compare-cell-delta')).toHaveText('Δ — · —');
  await expect(row('D-axis reference').locator('td[data-run-column="run-d"]')).toHaveText('Applied current angle');
  await expect(table.getByRole('note')).toContainText('Run D: Component and inductance deltas are hidden');
  await expect(cell('λd · d-axis flux linkage', 'run-e')).toContainText('Unavailable');
  await expect(cell('λd · d-axis flux linkage', 'run-e')).not.toContainText('14.0');
  await expect(cell('λd · d-axis flux linkage', 'run-f')).toContainText('Not recorded');
  await table.getByRole('button', { name: 'Run E λd · d-axis flux linkage: Unavailable', exact: true }).click();
  await expect(page.getByRole('tooltip').filter({ hasText: 'Recorded d/q unavailable.' })).toBeVisible();
  await page.keyboard.press('Escape');
  await table.screenshot({ path: info.outputPath('dq-six-run-comparison.png') });
  await page.setViewportSize({ width: 600, height: 950 });
  expect(await table.evaluate(element => element.scrollWidth > element.clientWidth)).toBe(true);
  await table.screenshot({ path: info.outputPath('dq-six-run-comparison-narrow.png') });
  expect(errors).toEqual([]);
  expect(solves).toEqual([]);
});

test('Multi-run Compare: six runs retain identities and every table follows the pinned baseline', async ({ page }, info) => {
  const errors: string[] = [], solves: string[] = [], comparisons: string[] = [];
  page.on('pageerror', error => errors.push(error.message));
  page.on('request', request => {
    const path = new URL(request.url()).pathname;
    if (/\/(solve|solve\/stream|performance\/map\/stream)$/.test(path)) solves.push(path);
    if (path.endsWith('/comparison')) comparisons.push(path);
  });
  const { dialog } = await multiRunPage(page);
  const metrics = dialog.getByRole('region', { name: 'Run comparison metric differences', exact: true });
  await expect(metrics.getByRole('columnheader')).toHaveCount(5);
  for (let index = 0; index < 4; index++) {
    await dialog.getByRole('button', { name: '+ Add run', exact: true }).click();
    await expect(dialog.getByRole('combobox')).toHaveCount(3 + index);
  }
  await expect(dialog.getByRole('button', { name: '+ Add run', exact: true })).toBeDisabled();
  await expect(metrics.getByRole('columnheader')).toHaveCount(7);
  await expect(dialog.getByRole('combobox', { name: 'Run A · baseline', exact: true })).toHaveValue('multi/r0');
  await expect(dialog.getByRole('combobox', { name: 'Run F · candidate', exact: true }).locator('option[value="multi/r0"]')).toHaveAttribute('disabled', '');
  const torque = dialog.getByRole('img', { name: 'Torque comparison waveform', exact: true });
  await expect(torque.locator('path[stroke]')).toHaveCount(6);
  await dialog.getByRole('button', { name: 'Pin Run C as baseline', exact: true }).click();
  await expect(dialog.getByRole('combobox', { name: 'Run C · baseline', exact: true })).toHaveValue('multi/r2');
  await expect(dialog.getByRole('button', { name: 'Remove Run C from comparison', exact: true })).toBeDisabled();
  await expect(metrics.getByRole('columnheader')).toHaveText(['Metric', 'Run C · baseline', 'Run A · candidate', 'Run B · candidate', 'Run D · candidate', 'Run E · candidate', 'Run F · candidate']);
  await expect(metrics.getByRole('rowheader', { name: 'Average torque', exact: true }).locator('..').locator('td[data-run-column="run-a"] .public-run-compare-cell-delta')).toContainText('-16.7%');
  await expect(torque.locator('path[stroke="#c4b5fd"]')).toHaveAttribute('stroke-dasharray', '2 4');
  const inputs = dialog.getByRole('region', { name: 'What changed between runs', exact: true });
  await expect(inputs.locator('[data-input-path="config.rotor.magnet_thickness_mm"] td')).toHaveText(['4.2 mm', '4 mm', '4.1 mm', '4.3 mm', '4.4 mm', 'Not recorded']);
  const losses = dialog.getByRole('region', { name: 'Losses and efficiency comparison', exact: true });
  await expect(losses.getByRole('rowheader', { name: 'Shaft power', exact: true }).locator('..').locator('td[data-run-column="run-d"] .public-run-compare-cell-delta')).toHaveText('Δ — · —');
  await expect(losses.getByRole('rowheader', { name: 'Known loss subtotal', exact: true }).locator('..').locator('.public-run-compare-loss-value')).toHaveText(['Not applicable', 'Not applicable', 'Not applicable', '60.0 W', 'Not recorded', 'Not applicable']);
  const timing = dialog.getByRole('region', { name: 'Solve time breakdown comparison', exact: true });
  await expect(timing.getByRole('rowheader', { name: 'Solver time', exact: true }).locator('..').locator('td[data-run-column="run-a"]')).toContainText('−10.0 s');
  await expect(timing).toContainText('Run F: stage timings were not recorded.');
  await torque.click({ position: { x: 250, y: 110 } });
  await expect(dialog.locator('.public-waveform-readout-difference')).toHaveCount(5);
  await expect(dialog.locator('.public-waveform-readout-difference').first()).toContainText('Run A − Run C');
  const legend = dialog.locator('[aria-label="Torque comparison series"]');
  for (const button of await legend.getByRole('button').all()) await button.click();
  await expect(dialog.getByRole('status').filter({ hasText: 'All curves are hidden.' })).toBeVisible();
  await legend.getByRole('button', { name: /^Run C ·/ }).click();
  await expect(torque.locator('path[stroke]')).toHaveCount(1);
  await dialog.getByRole('tab', { name: 'Back EMF overlay', exact: true }).click();
  await expect(dialog.getByRole('img', { name: 'Three-phase back EMF comparison waveform', exact: true }).locator('path[stroke]')).toHaveCount(18);
  await dialog.getByRole('tab', { name: 'Cogging overlay', exact: true }).click();
  await expect(dialog.getByRole('img', { name: 'Cogging torque comparison waveform', exact: true }).locator('path[stroke]')).toHaveCount(6);
  await metrics.screenshot({ path: info.outputPath('six-run-results.png') });
  await page.setViewportSize({ width: 600, height: 950 });
  expect(await metrics.evaluate(element => element.scrollWidth > element.clientWidth)).toBe(true);
  await metrics.screenshot({ path: info.outputPath('six-run-results-narrow.png') });
  await dialog.getByRole('button', { name: 'Remove Run A from comparison', exact: true }).click();
  await expect(dialog.getByRole('combobox')).toHaveCount(5);
  await expect(dialog.getByRole('combobox', { name: 'Run C · baseline', exact: true })).toHaveValue('multi/r2');
  expect(errors).toEqual([]); expect(solves).toEqual([]);
  expect(comparisons).toHaveLength(6);
  expect(new Set(comparisons).size).toBe(6);
});

test('Multi-run Compare: failed and stale loads recover without replacing the pinned run', async ({ page }) => {
  const { dialog, records, storage } = await multiRunPage(page, 'run-comparison-with-history');
  let fail = true;
  let release: () => void = () => {};
  const held = new Promise<void>(resolve => { release = resolve; });
  await page.route('**/runs/multi/r2/comparison', route => fail ? route.fulfill({ status: 500, json: { detail: 'Recorded run is unavailable.' } }) : route.fulfill({ json: multiRunFixture(2) }));
  await page.route('**/runs/multi/r6/comparison', async route => { await held; await route.fulfill({ json: multiRunFixture(6) }); });
  const metrics = dialog.getByRole('region', { name: 'Run comparison metric differences', exact: true });
  await expect(metrics).toBeVisible();
  await dialog.getByRole('button', { name: '+ Add run', exact: true }).click();
  await expect(dialog.getByRole('alert')).toContainText('Run C');
  await expect(dialog.getByRole('combobox', { name: 'Run A · baseline', exact: true })).toHaveValue('multi/r0');
  fail = false;
  await dialog.getByRole('button', { name: 'Retry Run C', exact: true }).click();
  await expect(metrics.getByRole('columnheader')).toHaveCount(4);
  await dialog.getByRole('combobox', { name: 'Run C · candidate', exact: true }).selectOption('multi/r6');
  await expect(dialog.getByRole('status').filter({ hasText: 'Preparing comparison' })).toBeVisible();
  await dialog.getByRole('button', { name: 'Remove Run C from comparison', exact: true }).click();
  await expect(metrics.getByRole('columnheader')).toHaveCount(5);
  release();
  await expect(dialog.getByRole('combobox')).toHaveCount(2);
  await dialog.getByRole('button', { name: 'Pin Run B as baseline', exact: true }).click();
  await expect(metrics.getByRole('columnheader')).toHaveText(['Metric', 'Run B · baseline', 'Run A · candidate', 'Δ (A − B)', 'Δ vs B (%)']);
  await page.route('**/runs/multi/r1', route => { records.splice(records.findIndex(record => record.run_id === 'r1'), 1); return route.fulfill({ json: { storage } }); });
  // The run is deleted in the run list; the open comparison hears of it and lets the run go.
  const stored = page.getByRole('region', { name: 'Saved runs', exact: true }).locator('[data-run-id="r1"]');
  await stored.getByRole('button', { name: 'Delete run', exact: true }).click();
  await stored.getByRole('button', { name: 'Delete permanently', exact: true }).click();
  await expect(dialog.getByRole('combobox', { name: 'Run B · baseline', exact: true })).toHaveValue('');
  await expect(dialog.getByRole('combobox', { name: 'Run A · candidate', exact: true })).toHaveValue('multi/r0');
});

/** A solve the test feeds event by event, with a stored field for every position it names. */
async function openSteppedSolve(page: Page) {
  await page.addInitScript(() => {
    const realFetch = window.fetch.bind(window);
    window.fetch = (input, init) => {
      const url = new URL(input instanceof Request ? input.url : String(input), window.location.href);
      if (url.pathname !== '/solve/stream') return realFetch(input, init);
      const encoder = new TextEncoder();
      const body = new ReadableStream<Uint8Array>({
        start(controller) {
          (window as any).solveStream = {
            send: (events: [string, unknown][]) => controller.enqueue(encoder.encode(events.map(([name, data]) => `event: ${name}\ndata: ${JSON.stringify(data)}\n\n`).join(''))),
            close: () => controller.close(),
          };
          init?.signal?.addEventListener('abort', () => controller.error(new DOMException('Aborted', 'AbortError')));
        },
      });
      return Promise.resolve(new Response(body, { headers: { 'Content-Type': 'text/event-stream' } }));
    };
  });
  const result = JSON.parse(execFileSync(process.env.COILEM_TEST_PYTHON || 'python', ['-c', `
import json
from backend.convergence_reporting import convergence_report
from tests.test_convergence_reporting import mixed_result
r = mixed_result()
r['solver_convergence'] = convergence_report(r)
print(json.dumps(r))
`], { cwd: fileURLToPath(new URL('../..', import.meta.url)), encoding: 'utf8' }));
  const angles = Array.from({ length: 48 }, (_, index) => index * 7.5);
  const torque = (index: number) => 10 + index / 100;
  const phases = (index: number) => [0, 120, 240].map(shift => 100 * Math.sin(((angles[index] - shift) * Math.PI) / 180));
  const grid = { positions: 48, first_angle_deg: 0, last_angle_deg: 352.5 };
  const frame = (index: number) => ({ angle_deg: angles[index], field_frame_artifact: { artifact_id: `position-${index}` } });
  const read: number[] = [];
  const held = new Map<number, Promise<void>>();
  await page.route('**/solve/field-frame/position-**', async route => {
    const [, digits, loaded] = /position-(\d+)(\/loaded)?$/.exec(new URL(route.request().url()).pathname)!;
    const index = Number(digits);
    const { field_line_frame: { noload_plot, ...field } } = comparisonFieldFixture(0, angles[index]);
    if (!loaded) return route.fulfill({ json: { field_line_frame: { ...field, noload_plot } } });
    read.push(index);
    await held.get(index);
    // The running view gets the loaded field alone, in the form of backend/field_frame_codec.py.
    const header = Buffer.from(JSON.stringify({ schema_version: 'coilem.compact_field_frame.v1', arrays: [], value: field }));
    const length = Buffer.alloc(8);
    length.writeBigUInt64LE(BigInt(header.length));
    // An aborted read has no page left to answer.
    await route.fulfill({ contentType: 'application/x-coilem-field-frame', body: Buffer.concat([Buffer.from('COILEMF0'), length, header]) }).catch(() => undefined);
  });
  const send = (events: [string, unknown][]) => page.evaluate(sent => (window as any).solveStream.send(sent), events);
  let solved = 0;
  const progress = (stage: string, extra: object) => ['progress', { position: solved, total: 97, elapsed_s: 1, stage, ...extra }] as [string, unknown];
  const mesh = (ready: number) => progress('gmsh_mesh', { solver_detail: { mesh_completed: ready, mesh_total: 48 } });
  /** The torque of a position, then its picture, as the solver reports them. */
  const position = (index: number) => {
    solved += 1;
    return [
      progress('magneto2d_sweep', { angle_deg: angles[index], torque_Nm: torque(index), solver_detail: { solve_kind: 'loaded', torque_curve: { ...grid, index } } }),
      progress('magneto2d_sweep', { angle_deg: angles[index], field_line_frame: frame(index),
        solver_detail: { stream_field_line_frame: true, field_position: index + 1, field_positions: 48, field_torque_Nm: torque(index) } }),
    ];
  };
  /** A position solved without current, with the back EMF of the neighbors that it completes. */
  let withoutCurrent = new Set<number>();
  const noLoad = (index: number) => {
    solved += 1;
    withoutCurrent.add(index);
    const samples = [(index + 47) % 48, (index + 1) % 48]
      .filter(middle => withoutCurrent.has((middle + 47) % 48) && withoutCurrent.has((middle + 1) % 48))
      .map(middle => ({ index: middle, angle_deg: angles[middle], phase_V: phases(middle) }));
    return progress('noload_sweep', { angle_deg: angles[index], torque_Nm: 0, solver_detail: { solve_kind: 'no_load', back_emf_curve: { ...grid, samples } } });
  };
  const complete = ['complete', { ...result,
    torque_waveform: { electrical_angle_deg: angles, torque_Nm: angles.map((_, index) => torque(index)) },
    back_emf_waveform: { electrical_angle_deg: angles, ...Object.fromEntries(['a', 'b', 'c'].map((phase, at) => [`phase_${phase}_V`, angles.map((_, index) => phases(index)[at])])) },
    field_line_plot: comparisonFieldFixture(0).field_line_frame, field_line_frames: angles.map((_, index) => ({ ...frame(index), has_pm_only: true })),
  }] as [string, unknown];
  await page.goto('/');
  await openSpmExample(page);
  await page.getByRole('button', { name: 'Continue to Solve', exact: true }).click();
  // The button of a design that has a result.
  const run = page.getByRole('button', { name: /^(▶ Run analysis|Run again)$/ });
  const start = async () => {
    await expect(run).toBeEnabled({ timeout: 120_000 });
    await page.evaluate(() => { (window as any).solveStream = null; });
    solved = 0;
    withoutCurrent = new Set();
    await run.click();
    await page.waitForFunction(() => Boolean((window as any).solveStream), undefined, { timeout: 60_000 });
  };
  const views = page.getByRole('group', { name: 'Solve viewport', exact: true });
  return {
    send, mesh, position, noLoad, complete, start, read, held, run,
    tab: (name: string) => views.getByRole('button', { name, exact: true }),
    caption: page.locator('.public-running-field-caption'),
    monitor: page.getByRole('region', { name: 'Live solve status', exact: true }),
  };
}

test('a running solve shows the field of the newest solved position with its torque, and the result keeps the view', async ({ page }) => {
  test.setTimeout(240_000);
  const errors: string[] = [];
  page.on('pageerror', error => errors.push(error.message));
  const solve = await openSteppedSolve(page);
  await solve.start();
  await solve.send([solve.mesh(1)]);
  await expect(solve.monitor.locator('.public-live-monitor-heading strong')).toHaveText('Meshing rotor positions');
  await expect(solve.tab('Field solution')).toBeDisabled();

  // The first solved position opens the field while 47 meshes are still to come.
  await solve.send(solve.position(0));
  await expect(solve.tab('Field solution')).toHaveAttribute('aria-pressed', 'true');
  await expect(solve.caption).toHaveText('Position 1 of 480.0° elec10.00 N·m');
  await expect(solve.monitor.locator('.public-live-monitor-heading strong')).toHaveText('Meshing and solving');
  await expect(solve.monitor).toContainText('Starts when neighboring positions are solved');

  // The layers, the zoom and the drawing itself are those of the finished view.
  const viewer = page.locator('.public-solved-field-viewer');
  const canvas = viewer.locator('.public-field-result-canvas > canvas').first();
  await canvas.evaluate(element => { element.dataset.kept = 'yes'; });
  await viewer.getByRole('button', { name: 'Field lines', exact: true }).click();
  await viewer.getByRole('button', { name: 'Zoom in', exact: true }).click();
  const zoom = await viewer.locator('.public-field-zoom-slot').innerText();
  await expect(viewer.getByRole('button', { name: 'Play field clockwise', exact: true })).toBeDisabled();

  // Positions that finish while one picture is read are skipped, not queued.
  let release!: () => void;
  solve.held.set(3, new Promise<void>(resolve => { release = resolve; }));
  await solve.send([solve.mesh(5), ...solve.position(3)]);
  await expect.poll(() => solve.read).toContain(3);
  for (const index of [4, 5, 6, 9]) await solve.send([solve.mesh(index + 3), ...solve.position(index)]);
  await expect(solve.caption).toContainText('Position 1 of 48');
  release();
  await expect(solve.caption).toHaveText('Position 10 of 4867.5° elec10.09 N·m');
  expect(solve.read).toEqual([0, 3, 9]);
  await expect(viewer.locator('.public-dock-strip-end')).toContainText('67.5° elec');
  // The torque chart marks the position of the picture.
  const marker = solve.monitor.locator('.public-live-chart-playhead circle');
  await expect(marker).toHaveCount(1);
  // On an axis that is the whole sweep from the start: 67.5° of 352.5°, between 38 and 264.
  expect(Number(await marker.getAttribute('cx'))).toBeCloseTo(38 + (67.5 / 352.5) * 226, 1);

  // The finished result takes over at the same position, in the same view.
  await solve.send([solve.complete]);
  await expect(solve.caption).toHaveCount(0);
  await expect(page.getByRole('region', { name: 'Completed field solution', exact: true })).toBeVisible();
  await expect(viewer.locator('.public-dock-strip-end')).toContainText('67.5° elec');
  await expect(viewer.getByRole('button', { name: 'Field lines', exact: true })).toHaveAttribute('aria-pressed', 'true');
  expect(await viewer.locator('.public-field-zoom-slot').innerText()).toBe(zoom);
  await expect(canvas).toHaveAttribute('data-kept', 'yes');
  await expect(viewer.getByRole('button', { name: 'Play field clockwise', exact: true })).toBeEnabled();

  // The next solve starts without the last picture.
  await solve.start();
  await solve.send([solve.mesh(1)]);
  await expect(solve.tab('Field solution')).toBeDisabled();
  await expect(viewer).toHaveCount(0);
  expect(errors).toEqual([]);
});

test('a position solved while a picture is drawn does not stop the pictures', async ({ page }) => {
  test.setTimeout(240_000);
  // Holds the timers without a delay, which the page runs only after a picture is drawn.
  await page.addInitScript(() => {
    const [set, clear] = [window.setTimeout.bind(window), window.clearTimeout.bind(window)];
    const held = new Map<number, () => void>();
    let drawing = false;
    window.setTimeout = ((run: () => void, delay?: number, ...rest: unknown[]) => {
      if (!drawing || delay) return set(run, delay, ...rest);
      const id = set(() => undefined, 0);
      held.set(id, run);
      return id;
    }) as typeof window.setTimeout;
    window.clearTimeout = (id) => { held.delete(id as number); clear(id); };
    (window as any).drawing = (on: boolean) => {
      drawing = on;
      if (on) return;
      const runs = [...held.values()];
      held.clear();
      runs.forEach(run => run());
    };
  });
  const solve = await openSteppedSolve(page);
  await solve.start();
  await page.evaluate(() => (window as any).drawing(true));
  await solve.send([solve.mesh(1), ...solve.position(0)]);
  await expect(solve.caption).toContainText('Position 1 of 48');
  await solve.send([solve.mesh(2), ...solve.position(1)]);
  await expect(solve.monitor).toContainText('2 / 97');
  await page.evaluate(() => (window as any).drawing(false));
  await expect(solve.caption).toContainText('Position 2 of 48');
  await solve.send([solve.mesh(3), ...solve.position(2)]);
  await expect(solve.caption).toContainText('Position 3 of 48');
});

test('Geometry or Mesh opened during a solve stays, and a canceled or failed solve leaves no field', async ({ page }) => {
  test.setTimeout(240_000);
  const solve = await openSteppedSolve(page);
  let canceled!: () => void;
  await page.route('**/solve/cancel', async route => {
    await new Promise<void>(resolve => { canceled = resolve; });
    await route.fulfill({ json: { status: 'cancelled' } });
  });
  await solve.start();
  await solve.send([solve.mesh(1), ...solve.position(0)]);
  await expect(solve.caption).toBeVisible();
  await page.getByRole('button', { name: /Cancel/ }).click();
  // Gone at once, although the solver takes a while to stop.
  await expect(solve.caption).toHaveCount(0);
  await expect(solve.tab('Field solution')).toHaveAttribute('aria-pressed', 'false');
  canceled();

  await solve.start();
  await solve.send([solve.mesh(1), ...solve.position(0)]);
  await expect(solve.caption).toBeVisible();
  await solve.send([['error', { message: 'The solver stopped.' }]]);
  await expect(solve.caption).toHaveCount(0);
  await expect(solve.tab('Field solution')).toBeDisabled();

  await solve.start();
  await solve.send([solve.mesh(1)]);
  await solve.tab('Geometry').click();
  const before = solve.read.length;
  await solve.send([...solve.position(0), solve.mesh(2), ...solve.position(1)]);
  await expect(solve.tab('Field solution')).toBeEnabled();
  await expect(solve.tab('Geometry')).toHaveAttribute('aria-pressed', 'true');
  expect(solve.read.length, 'a field nobody looks at is not read').toBe(before);
  // Opening it shows the newest position and follows the solve again.
  await solve.tab('Field solution').click();
  await expect(solve.caption).toContainText('Position 2 of 48');
  await solve.send(solve.position(2));
  await expect(solve.caption).toContainText('Position 3 of 48');
  await solve.tab('Mesh').click();
  await solve.send([solve.complete]);
  await expect(page.getByRole('button', { name: 'Full results →', exact: true })).toBeVisible();
  await expect(solve.tab('Mesh')).toHaveAttribute('aria-pressed', 'true');
  await expect(solve.tab('Field solution')).toBeEnabled();
});

test('a running solve fills in its torque and back EMF, and the finished curves are the same', async ({ page }) => {
  test.setTimeout(240_000);
  const solve = await openSteppedSolve(page);
  await solve.start();
  const chart = (name: string) => page.locator('.public-live-chart').filter({ has: page.getByRole('group', { name: `${name} plot`, exact: true }) });
  const torque = chart('Torque');
  const backEmf = chart('Three-phase back EMF');
  /** The angles where each unbroken piece of a curve begins and ends, read from its drawing. */
  const pieces = (curve: typeof torque) => curve.locator('svg path').first().evaluate(path => path.getAttribute('d')!.split('M ').slice(1).map(piece => {
    const at = piece.split('L ').map(point => Math.round((((Number(point.split(' ')[0]) - 38) / 226) * 352.5) / 7.5));
    return [at[0], at[at.length - 1]];
  }));

  // Positions 0, 1 and 3 are solved: a line, a gap and a dot, on the axis of the whole sweep.
  await solve.send([solve.mesh(4), ...solve.position(0), ...solve.position(3), ...solve.position(1)]);
  await expect(torque.locator('.public-live-chart-heading')).toHaveText('Torque7.5° elec · 10.01 N·m');
  expect(await pieces(torque)).toEqual([[0, 1], [3, 3]]);
  await expect(torque.locator('svg > text').last()).toHaveText('353° · N·m');
  await solve.send(solve.position(2));
  await expect(torque.locator('.public-live-chart-heading')).toHaveText('Torque15° elec · 10.02 N·m');
  expect(await pieces(torque)).toEqual([[0, 3]]);

  // The back EMF of a position needs the positions on both sides of it.
  await expect(solve.monitor).toContainText('Starts when neighboring positions are solved');
  await solve.send([solve.noLoad(0), solve.noLoad(1)]);
  await expect(backEmf).toHaveCount(0);
  await solve.send([solve.noLoad(2)]);
  await expect(backEmf.locator('.public-live-chart-heading')).toHaveText('Three-phase back EMF1 sample');
  expect(await pieces(backEmf)).toEqual([[1, 1]]);
  await expect(backEmf.locator('svg path')).toHaveCount(3);
  await solve.send([solve.noLoad(3), solve.noLoad(6), solve.noLoad(8)]);
  await expect(backEmf.locator('.public-live-chart-heading')).toContainText('3 samples');
  expect(await pieces(backEmf)).toEqual([[1, 2], [7, 7]]);
  // These solves report 0 N·m, which is no torque of this motor.
  await expect(torque.locator('.public-live-chart-heading')).toContainText('10.02 N·m');

  // With every position in, the curves are those of the result, point by point.
  const rest = Array.from({ length: 48 }, (_, index) => index);
  await solve.send([...rest.slice(4).flatMap(solve.position), ...rest.filter(index => ![0, 1, 2, 3, 6, 8].includes(index)).map(solve.noLoad)]);
  await expect(backEmf.locator('.public-live-chart-heading')).toContainText('48 samples');
  const drawn = (curve: typeof torque) => curve.locator('svg path').evaluateAll(paths => paths.map(path => path.getAttribute('d')));
  const running = [await drawn(torque), await drawn(backEmf)];
  expect(running.map(paths => paths.length)).toEqual([1, 3]);
  await solve.send([solve.complete]);
  await expect(page.getByRole('img', { name: 'Completed Torque curve from 48 solver samples' })).toBeVisible();
  expect(await drawn(torque)).toEqual(running[0]);
  await page.getByRole('tab', { name: 'Back EMF', exact: true }).click();
  await expect(page.getByRole('img', { name: 'Completed Three-phase back EMF curve from 48 solver samples' })).toBeVisible();
  expect(await drawn(backEmf)).toEqual(running[1]);
});

test('a new solve shows its field without the magnifier, and the field data goes with it', async ({ page }) => {
  test.setTimeout(240_000);
  const solve = await openSteppedSolve(page);
  const viewer = page.locator('.public-solved-field-viewer');
  const loupe = page.locator('.public-run-magnifier-slot .public-field-loupe');
  const fieldData = page.locator('.public-run-field-data-slot .public-field-probe');
  const toggle = async (pressed: 'true' | 'false') => {
    await viewer.locator('.public-field-layer-menu summary').click();
    const button = viewer.getByRole('button', { name: 'Magnifier', exact: true });
    await expect(button).toHaveAttribute('aria-pressed', pressed === 'true' ? 'false' : 'true');
    await button.click();
    await expect(button).toHaveAttribute('aria-pressed', pressed);
    await page.keyboard.press('Escape');
  };
  const overMotor = async (share: number) => {
    const box = (await viewer.locator('.public-field-result-canvas > canvas').first().boundingBox())!;
    await page.mouse.move(box.x + box.width / 2 + box.height * share, box.y + box.height / 2);
  };

  await solve.start();
  await solve.send([solve.mesh(1), ...solve.position(0)]);
  await expect(solve.caption).toContainText('Position 1 of 48');
  await overMotor(0.2);
  await overMotor(0.21);
  await expect(loupe).toHaveCount(0);
  await expect(fieldData).toHaveCount(0);

  // Turned on while the motor is solved, it stays on through the next positions and in the result.
  await toggle('true');
  await expect(loupe).toBeVisible();
  await expect(fieldData).toBeVisible();
  await solve.send(solve.position(1));
  await expect(solve.caption).toContainText('Position 2 of 48');
  await expect(loupe).toBeVisible();
  await solve.send([solve.complete]);
  await expect(solve.caption).toHaveCount(0);
  await expect(loupe).toBeVisible();
  await expect(fieldData).toBeVisible();

  // The next solve starts without it again.
  await solve.start();
  await solve.send([solve.mesh(1), ...solve.position(0)]);
  await expect(solve.caption).toContainText('Position 1 of 48');
  await expect(loupe).toHaveCount(0);
  await expect(fieldData).toHaveCount(0);
  await solve.send([solve.complete]);
  await expect(solve.caption).toHaveCount(0);
  await expect(fieldData).toHaveCount(0);
  await toggle('true');
  await expect(fieldData).toBeVisible();
  await toggle('false');
  await expect(loupe).toHaveCount(0);
  await expect(fieldData).toHaveCount(0);
});

test('the field of a running solve fits a phone and reduced motion', async ({ page }, info) => {
  test.setTimeout(240_000);
  await page.emulateMedia({ reducedMotion: 'reduce' });
  const solve = await openSteppedSolve(page);
  await solve.start();
  await page.setViewportSize({ width: 390, height: 844 });
  await solve.send([solve.mesh(1), ...solve.position(0)]);
  await expect(solve.caption).toBeVisible();
  const box = (await solve.caption.boundingBox())!;
  const canvas = (await page.locator('.public-solved-field-canvas').boundingBox())!;
  expect(box.x).toBeGreaterThanOrEqual(canvas.x);
  expect(box.x + box.width).toBeLessThanOrEqual(canvas.x + canvas.width + 0.5);
  expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(0);
  // Both live curves, with their gaps, stay inside the card.
  await solve.send([...solve.position(1), ...solve.position(5), ...[0, 1, 2, 3, 6, 8].map(solve.noLoad)]);
  const curves = solve.monitor.locator('.public-live-chart');
  await expect(curves).toHaveCount(2);
  for (const curve of await curves.all()) {
    await curve.scrollIntoViewIfNeeded();
    expect(await curve.evaluate(element => element.scrollWidth - element.clientWidth)).toBeLessThanOrEqual(0);
    const { x, width } = (await curve.boundingBox())!;
    expect(x).toBeGreaterThanOrEqual(0);
    expect(x + width).toBeLessThanOrEqual(390);
  }
  const capture = info.outputPath('running-field-phone.png');
  await page.screenshot({ path: capture });
  await info.attach('running-field-phone', { path: capture, contentType: 'image/png' });
});

test('a page reload during a solve leaves nothing of its field, and the next solve starts clean', async ({ page }) => {
  test.setTimeout(240_000);
  const errors: string[] = [];
  page.on('pageerror', error => errors.push(error.message));
  const solve = await openSteppedSolve(page);
  await solve.start();
  await solve.send([solve.mesh(1), ...solve.position(0), ...solve.position(1)]);
  await expect(solve.caption).toBeVisible();
  await page.reload();
  await openSpmExample(page);
  await page.getByRole('button', { name: 'Continue to Solve', exact: true }).click();
  await expect(solve.run).toBeEnabled({ timeout: 120_000 });
  await expect(solve.caption).toHaveCount(0);
  await expect(solve.tab('Field solution')).toBeDisabled();
  await solve.start();
  await solve.send([solve.mesh(1), ...solve.position(4)]);
  await expect(solve.caption).toHaveText('Position 5 of 4830.0° elec10.04 N·m');
  expect(errors).toEqual([]);
});

test.describe('with the 3D motor', () => {
  test.use({ motor3D: 'drawn' });

  test('the 3D view opened during a solve works, and the field is there on return', async ({ page }) => {
    test.setTimeout(240_000);
    const errors: string[] = [];
    page.on('pageerror', error => errors.push(error.message));
    const solve = await openSteppedSolve(page);
    await solve.start();
    await solve.send([solve.mesh(1), ...solve.position(0)]);
    await expect(solve.caption).toContainText('Position 1 of 48');
    await page.getByRole('button', { name: '← Back to Design', exact: true }).click();
    const view3d = page.getByRole('button', { name: 'Show 3D motor view', exact: true });
    await view3d.click();
    const motor = page.locator('.public-motor-3d-stage canvas').first();
    await expect(motor).toBeVisible();
    const before = solve.read.length;
    for (const index of [1, 2, 3]) await solve.send([solve.mesh(index + 1), ...solve.position(index)]);
    await expect(view3d).toHaveAttribute('aria-pressed', 'true');
    await expect(motor).toBeVisible();
    expect(solve.read.length, 'a field nobody looks at is not read').toBe(before);
    await page.getByRole('navigation', { name: 'Motor workflow', exact: true }).getByRole('button', { name: '2 Solve', exact: true }).click();
    await expect(solve.tab('Field solution')).toHaveAttribute('aria-pressed', 'true');
    await expect(solve.caption).toHaveText('Position 4 of 4822.5° elec10.03 N·m');
    await solve.send([solve.complete]);
    await expect(solve.caption).toHaveCount(0);
    await expect(page.getByRole('region', { name: 'Completed field solution', exact: true })).toBeVisible();
    expect(errors).toEqual([]);
  });
});
