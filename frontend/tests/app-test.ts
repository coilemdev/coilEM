import { test as base } from '@playwright/test';

export { expect, type Page, type TestInfo } from '@playwright/test';

/** The components that draw a motor with WebGL as soon as the landing page or a design opens. */
const DRAWS_3D = /\/(Landing3DPreview|PublicMotor3D)\.tsx(?:\?|$)/;

/**
 * The browser test, with the 3D motors left out unless a test asks for them.
 *
 * GitHub's test computers have no graphics card. There, the landing scene and the small 3D motor of the
 * design view take about 15 seconds in every test that opens an example, also when the test is about something
 * else. The dev server then gets an empty component in their place; everything else of the page is real.
 *
 * A test about the 3D motor says `test.use({ motor3D: 'drawn' })`. COILEM_TEST_DRAW_3D=1 draws it in every
 * test, as the full CI lane does.
 */
export const test = base.extend<{ motor3D: 'drawn' | 'left out'; leaveOut3D: void }>({
  motor3D: [process.env.COILEM_TEST_DRAW_3D === '1' ? 'drawn' : 'left out', { option: true }],
  leaveOut3D: [async ({ context, motor3D }, use) => {
    if (motor3D === 'left out') {
      await context.route(DRAWS_3D, (route) => route.fulfill({
        contentType: 'text/javascript',
        body: `export function ${DRAWS_3D.exec(route.request().url())![1]}() { return null; }`,
      }));
    }
    await use();
  }, { auto: true }],
});
