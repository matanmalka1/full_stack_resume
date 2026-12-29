import { AxeBuilder } from "@axe-core/playwright";
import { expect, settleAnimations, test } from "./fixtures";

/* Accessibility runs independently; creation and duplicate choices against real
   FastAPI live in integration/intake.spec.ts, launched by pytest. The empty form reads
   only Settings, which the fixture answers by default. */
test.describe("the New Application screen", () => {
  test("has no automatically detectable accessibility violations", async ({ page }) => {
    await page.goto("/applications/new");
    /* The screen fades in once it mounts; settle that entrance, not the empty page. */
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();

    await settleAnimations(page);
    const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();

    expect(results.violations).toEqual([]);
  });

  /* An iPhone can keep the page's entrance transform after the animation ends, and a
     transformed ancestor carries its fixed descendants along with the scroll. Holding a
     transform on the page reproduces that in any browser. */
  test("keeps the phone's action bar on the screen's edge while the page scrolls", async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 500 });
    await page.goto("/applications/new");
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await settleAnimations(page);
    await page.addStyleTag({ content: ".cv-page-enter { transform: translateY(0) !important; }" });

    const bar = page.locator("main .fixed.bottom-0");
    const bottomEdge = () => bar.evaluate((element) => Math.round(element.getBoundingClientRect().bottom));
    await expect.poll(bottomEdge).toBe(500);
    await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight));
    await expect.poll(() => page.evaluate(() => window.scrollY)).toBeGreaterThan(0);
    await expect.poll(bottomEdge).toBe(500);
  });
});
