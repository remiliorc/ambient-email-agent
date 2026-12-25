import { expect, test } from "@playwright/test";

const REPORT_EMAIL = "Review of the commissioning report"; // demo flow: write_email -> Done

test.beforeEach(async ({ request }) => {
  const res = await request.post("/api/reset");
  expect(res.ok()).toBeTruthy();
});

test("shows the demo banner and the inbox", async ({ page }) => {
  await page.goto("/");
  await expect(page).toHaveURL(/\/inbox$/);
  await expect(page.getByText("Demo mode: scripted model responses")).toBeVisible();
  await expect(page.getByRole("row", { name: new RegExp(REPORT_EMAIL) })).toBeVisible();
});

test("run an email, approve the reply and find it in the outbox", async ({ page }) => {
  await page.goto("/inbox");
  await page.getByRole("button", { name: `Run agent on: ${REPORT_EMAIL}` }).click();
  await expect(page).toHaveURL(/\/threads\/[0-9a-f-]{36}$/);

  const card = page.getByTestId("approval-card");
  await expect(card.getByRole("heading", { name: "Send this email?" })).toBeVisible();
  await expect(page.locator('[data-event-type="triage"]')).toContainText("respond");
  await card.getByRole("button", { name: "Accept" }).click();

  await expect(page.getByTestId("thread-status")).toHaveText("Done");
  await expect(page.locator('[data-event-type="done"]')).toBeVisible();

  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Outbox" }).click();
  const sent = page.getByTestId("sent-email").filter({ hasText: `Re: ${REPORT_EMAIL}` });
  await expect(sent).toBeVisible();
  await expect(sent).toContainText("user1@example.com");

  await page.goto("/inbox");
  await expect(page.getByRole("row", { name: new RegExp(REPORT_EMAIL) })).toContainText("respond");
});

test("edit a reply before sending and see the memory change", async ({ page }) => {
  const myText = "Hi User 1, happy to review it on Thursday morning. Talk soon, Alex";

  await page.goto("/memory");
  const replies = page.getByTestId("memory-response_preferences");
  await expect(replies).toContainText("Default");
  await expect(replies).not.toContainText("Thursday morning");

  await page.goto("/inbox");
  await page.getByRole("button", { name: `Run agent on: ${REPORT_EMAIL}` }).click();
  const card = page.getByTestId("approval-card");
  await card.getByRole("button", { name: "Edit" }).click();
  const content = card.getByLabel("content");
  await content.fill(myText);
  await card.getByRole("button", { name: "Save and send" }).click();

  await expect(page.getByTestId("thread-status")).toHaveText("Done");
  await expect(page.locator('[data-event-type="memory_update"]')).toContainText("response_preferences");

  await page.goto("/outbox");
  await expect(page.getByTestId("sent-email").first()).toContainText(myText);

  await page.goto("/memory");
  await expect(replies).toContainText("Learned");
  await expect(replies).toContainText("Thursday morning");
});
