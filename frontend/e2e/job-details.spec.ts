import { AxeBuilder } from "@axe-core/playwright";
import { expect, json, settleAnimations, test } from "./fixtures";

const detail = {
  preparation_state: "needs_analysis",
  content_check: "none",
  review_reasons: [],
  warnings: [],
  job_text_hash: "c".repeat(64),
  available_actions: ["analyze"],
  blocked_actions: [],
  recommended_action: "analyze",
  application: {
    id: "app-1",
    company: "Acme",
    target_role: "Backend Engineer",
    notes: "Referral from a former colleague",
    created_at: "2026-08-24T07:00:00Z",
    updated_at: "2026-08-25T08:00:00Z",
  },
  job_posting: {
    job_text: "Senior Backend Engineer",
    source_url: "https://example.com/jobs/1",
    job_text_hash: "c".repeat(64),
    job_text_updated_at: "2026-08-24T07:00:00Z",
  },
};

/* An Application has no screen of its own: its address opens the step its CV waits on,
   and the record's commands are in that step's ⋮ menu. */
test.describe("an Application's record menu", () => {
  test.beforeEach(({ api }) => {
    api.stub("GET /api/v1/applications/app-1", json(detail));
  });

  test("opens the job on the step it waits on, with no accessibility violations", async ({ page }) => {
    await page.goto("/applications/app-1");
    await expect(page).toHaveURL(/\/applications\/app-1\/analysis$/);
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();

    await settleAnimations(page);
    const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();

    expect(results.violations).toEqual([]);
  });

  test("edits the posting from the step's menu in an accessible dialog", async ({ page }) => {
    await page.goto("/applications/app-1/analysis");

    await page.locator('button[aria-label="פעולות נוספות"]:visible').click();
    await page.getByRole("menuitem", { name: "עריכת נוסח המשרה" }).click();
    const dialog = page.getByRole("dialog", { name: "עריכת נוסח המשרה" });
    await expect(dialog).toBeVisible();
    await expect(dialog).toHaveCSS("opacity", "1");
    await expect(dialog.getByRole("textbox", { name: "טקסט המשרה" })).toHaveValue("Senior Backend Engineer");

    await settleAnimations(page);
    const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
    expect(results.violations).toEqual([]);
  });

  /* A transform held on the page stands in for the entrance an iPhone can leave behind. */
  test("opens the phone's action sheet on the screen's edge and closes it from outside", async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 700 });
    await page.goto("/applications/app-1/analysis");
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await settleAnimations(page);
    await page.addStyleTag({
      content: ".cv-page-enter { transform: translateY(0) !important; padding-bottom: 600px; }",
    });
    await page.evaluate(() => window.scrollTo(0, 40));

    const menu = page.getByRole("menu");
    await page.getByRole("button", { name: "פעולות נוספות" }).click();
    await expect(page.getByRole("menuitem", { name: "פרטי משרה" })).toBeFocused();
    expect(await menu.evaluate((element) => Math.round(element.getBoundingClientRect().bottom))).toBe(700);
    await page.mouse.click(195, 100);
    await expect(menu).toHaveCount(0);

    await page.getByRole("button", { name: "פעולות נוספות" }).click();
    await page.getByRole("menuitem", { name: "פרטי משרה" }).click();
    await expect(page.getByRole("dialog")).toBeVisible();
  });
});
