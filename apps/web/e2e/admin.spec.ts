import { readFileSync } from "node:fs";

import { expect, type Page, test } from "@playwright/test";

const env = readFileSync(new URL("../../../.env", import.meta.url), "utf-8");
const demoPassword = (user: string) => {
  const line = env.split(/\r?\n/).find((l) => l.startsWith(`DEMO_PASSWORD_${user.toUpperCase()}=`));
  if (!line) throw new Error(`No demo password for ${user}; run: python -m tracevault.db.seed --generate-secrets`);
  return line.slice(line.indexOf("=") + 1).trim();
};

// Set SHOTS to a folder to save screenshots for checking the design.
const shot = async (page: Page, name: string, fullPage = false) => {
  if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/${name}.png`, fullPage });
};

const problems: string[] = [];
test.beforeEach(({ page }) => {
  problems.length = 0;
  page.on("pageerror", (error) => problems.push(error.message));
});
test.afterEach(() => expect(problems, "no script errors").toEqual([]));

async function signIn(page: Page, user: string, password = demoPassword(user)) {
  await page.getByLabel("Username").fill(user);
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
}

/** Signs in someone who already has their own password, and waits for the app. */
async function signInAndWait(page: Page, user: string) {
  await signIn(page, user);
  await expect(page.getByRole("heading", { name: "Ask", exact: true })).toBeVisible();
}

const TESTER = "e2e_temp";
// Only ever used on this machine, for a throwaway test person.
const CHOSEN = "Violet-lantern-42-brook";

/** Nothing may scroll sideways, and no label may spill out of its control. */
async function expectNothingSideways(page: Page, where: string) {
  const found = await page.evaluate(() => {
    const wide: string[] = [];
    if (document.documentElement.scrollWidth > window.innerWidth) wide.push("the page");
    for (const el of document.querySelectorAll<HTMLElement>("body *")) {
      const spills = el.scrollWidth > el.clientWidth + 1;
      if (!spills || !el.clientWidth) continue;
      const scrolls = ["auto", "scroll"].includes(getComputedStyle(el).overflowX);
      if (scrolls || el.matches("button, a, th, td")) wide.push(`${el.tagName} ${el.textContent?.slice(0, 40)}`);
    }
    return wide;
  });
  expect(found, where).toEqual([]);
}

test("an administrator adds someone, who must choose a password before anything else", async ({ page }) => {
  await page.goto("/signin");
  await signIn(page, "dev");
  await page.getByRole("link", { name: /^Admin/ }).click();
  await expect(page.getByRole("heading", { name: "Admin", exact: true })).toBeVisible();
  await expect(page.getByRole("heading", { name: "People" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "System" })).toBeVisible();
  await expect(page.getByText("Running for")).toBeVisible();

  // The test person may be left over from an earlier run: then reset them instead.
  await page.getByLabel("Username", { exact: true }).fill(TESTER);
  await page.getByLabel("Name", { exact: true }).fill("Test Person");
  // A select's accessible name includes its options, so find it inside the form instead.
  const form = page.locator("form").filter({ has: page.getByRole("heading", { name: "Add employee" }) });
  await form.locator("select").nth(1).selectOption("finance");
  await page.getByRole("button", { name: "Add employee", exact: true }).click();
  const taken = page.getByRole("alert").filter({ hasText: "username is taken" });
  const secret = page.locator("[role=status] code");
  await expect(secret.or(taken)).toBeVisible();
  const row = page.getByRole("listitem").filter({ hasText: TESTER });
  if (await taken.isVisible()) {
    if (await row.getByRole("button", { name: "Reactivate" }).isVisible()) {
      await row.getByRole("button", { name: "Reactivate" }).click();
    }
    await row.getByRole("button", { name: "Reset password" }).click();
    await row.getByRole("button", { name: "Confirm reset" }).click();
    await expect(secret).toBeVisible();
  }
  const temporary = (await secret.textContent())!.trim();
  expect(temporary.length).toBeGreaterThanOrEqual(16);
  await expect(page.getByText("shown only once")).toBeVisible();
  await expect(row).toContainText("Has not chosen a password yet");
  await shot(page, "20-admin");

  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page).toHaveURL(/signin/);
  await signIn(page, TESTER, temporary);

  // Nothing else is reachable until they choose their own password.
  await expect(page.getByRole("heading", { name: /^Welcome/ })).toBeVisible();
  await expect(page.getByRole("link", { name: /^Documents/ })).toHaveCount(0);
  await shot(page, "21-choose-password");
  await page.getByLabel("Current password").fill(temporary);
  await page.getByLabel("New password", { exact: true }).fill("short");
  await page.getByLabel("New password again").fill("short");
  await page.getByRole("button", { name: "Change password" }).click();
  await expect(page.getByRole("alert")).toContainText("at least 12");
  await page.getByLabel("New password", { exact: true }).fill(CHOSEN);
  await page.getByLabel("New password again").fill(CHOSEN);
  await page.getByRole("button", { name: "Change password" }).click();
  // They land where they were headed, which is an administrator screen they may not open.
  await expect(page.getByRole("alert")).toContainText("does not have access");
  await page.getByRole("link", { name: /^Ask/ }).click();
  await expect(page.getByRole("heading", { name: "Ask", exact: true })).toBeVisible();
  await shot(page, "29-new-person");
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page).toHaveURL(/signin/);

  // Clean up: someone who is deactivated cannot sign in.
  await signIn(page, "dev");
  await page.getByRole("link", { name: /^Admin/ }).click();
  await expect(row).toContainText("Active");
  await row.getByRole("button", { name: "Deactivate" }).click();
  await expect(row).toContainText("Deactivated");
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page).toHaveURL(/signin/);
  await signIn(page, TESTER, CHOSEN);
  await expect(page.getByRole("alert")).toBeVisible();
  await expect(page).toHaveURL(/signin/);
});

test("an administrator can clear old history and sees what was removed", async ({ page }) => {
  await page.goto("/signin");
  await signIn(page, "dev");
  await page.getByRole("link", { name: /^Audit log/ }).click();
  await page.getByRole("button", { name: "Admin actions" }).click();

  await page.getByRole("button", { name: "Clear history" }).click();
  const dialog = page.getByRole("dialog", { name: "Clear audit history" });
  await expect(dialog).toContainText("cannot be undone");
  await shot(page, "22-clear-dialog");
  // The default is "older than 90 days", so the real log is left alone.
  await dialog.getByRole("button", { name: "Cancel" }).click();
  await expect(dialog).toHaveCount(0);
  await page.getByRole("button", { name: "Clear history" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Clear history" }).click();
  await expect(page.getByRole("status").filter({ hasText: "Removed" })).toContainText(
    "A note that you did this stays in the log",
  );
  await page.getByRole("button", { name: "Everything" }).click();
  await expect(page.getByText("Cleared history").first()).toBeVisible();
  await shot(page, "23-audit-cleared");
});

test("the role lens shows each person only their own documents", async ({ page }) => {
  await page.goto("/signin");
  await signIn(page, "dev");
  await page.getByRole("link", { name: /^Role lens/ }).click();
  await expect(page.getByRole("heading", { name: "Role lens" })).toBeVisible();
  await page.getByRole("button", { name: "Compare", exact: true }).click();
  const asha = page.getByRole("region", { name: "Asha" });
  const dev = page.getByRole("region", { name: "Dev" });
  await expect(asha).toBeVisible();
  await expect(dev.getByText("Salary Bands 2026")).toBeVisible();
  await expect(asha.getByText("Salary Bands 2026")).toHaveCount(0);
  await expect(asha.getByText("Sealed").first()).toBeVisible();
  await shot(page, "24-lens");
  await page.setViewportSize({ width: 320, height: 700 });
  await expectNothingSideways(page, "role lens");
  await shot(page, "25-lens-narrow", true);
});

test("the evaluations screen shows the measured results and runs a live check", async ({ page }) => {
  await page.goto("/signin");
  await signIn(page, "dev");
  await page.getByRole("link", { name: /^Evaluations/ }).click();
  await expect(page.getByRole("heading", { name: "Evaluations" })).toBeVisible();
  await expect(page.getByText("Right document in the top five").first()).toBeVisible();
  await expect(page.getByText(/\d+ of \d+ passed/)).toBeVisible();
  await shot(page, "26-evals", true);
  await page.getByRole("button", { name: "Run the search check now" }).click();
  const outcome = page.getByRole("status").filter({ hasText: /Passed|Failed/ });
  await expect(outcome).toBeVisible({ timeout: 60_000 });
  await expect(outcome).toContainText("Passed");
  await page.setViewportSize({ width: 320, height: 700 });
  await expectNothingSideways(page, "evaluations");
  await shot(page, "27-evals-narrow", true);
  await page.goto("/admin");
  await expect(page.getByRole("heading", { name: "People" })).toBeVisible();
  await expect(page.getByRole("listitem").filter({ hasText: "asha" })).toBeVisible();
  await expectNothingSideways(page, "admin");
  await shot(page, "28-admin-narrow", true);
});

test("an employee cannot reach the administrator screens", async ({ page }) => {
  await page.goto("/signin");
  await signInAndWait(page, "asha");
  for (const path of ["/admin", "/role-lens", "/evals", "/audit"]) {
    await page.goto(path);
    await expect(page.getByRole("alert")).toContainText("does not have access");
  }
});

test("the sign-in page offers only the demo accounts, and the server sends security headers", async ({ page }) => {
  await page.goto("/signin");
  await expect(page.getByRole("button", { name: /^Demo Employee/ })).toBeVisible();
  // The personal accounts used while building are not on offer to visitors.
  for (const name of ["Asha", "Neha", "Dev"]) {
    await expect(page.getByRole("button", { name: new RegExp(`^${name}`) })).toHaveCount(0);
  }
  await page.waitForTimeout(900); // the list fades in
  await shot(page, "30-signin");
  const reply = await page.request.get("/api/health");
  const headers = reply.headers();
  expect(headers["content-security-policy"]).toContain("script-src 'self'");
  expect(headers["x-frame-options"]).toBe("DENY");
  expect(headers["x-content-type-options"]).toBe("nosniff");
  expect(headers["x-request-id"]).toHaveLength(16);
  expect((await page.request.get("/api/metrics")).status()).toBe(404);
});

test("the menu marker slides to the page that was opened", async ({ page }) => {
  await page.goto("/signin");
  await signIn(page, "dev");
  const marker = page.locator("nav[aria-label=Main] a[aria-current=page] > span[aria-hidden]");
  await expect(marker).toHaveCount(1);
  await page.getByRole("link", { name: /^Evaluations/ }).click();
  await expect(page.getByRole("heading", { name: "Evaluations" })).toBeVisible();
  await expect(marker).toHaveCount(1);
  await expect(page.getByRole("link", { name: /^Evaluations/ })).toHaveAttribute("aria-current", "page");
});

test("a visitor can try the demo people, who can look but not change", async ({ page }) => {
  await page.goto("/signin");
  await expect(page.getByText("Why demo accounts cannot change their password")).toBeVisible();
  await shot(page, "31-signin-demo");
  await page.getByRole("button", { name: /^Demo Admin/ }).click();
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Ask", exact: true })).toBeVisible();

  await page.getByRole("link", { name: /^Admin/ }).click();
  await expect(page.getByText(/read-only demo/)).toBeVisible();
  await expect(page.getByRole("button", { name: "Add employee", exact: true })).toBeDisabled();
  await shot(page, "32-demo-admin");

  // The server refuses too, not only the screen.
  const refused = await page.evaluate(async () => {
    const reply = await fetch("/api/audit/clear", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: "{}",
    });
    return [reply.status, (await reply.json()).detail];
  });
  expect(refused[0]).toBe(403);
  expect(refused[1]).toContain("read-only demo");

  await page.goto("/account");
  await expect(page.getByText(/cannot be changed/)).toBeVisible();
  await page.getByRole("link", { name: /^Audit log/ }).click();
  await expect(page.getByRole("button", { name: "Clear history" })).toBeDisabled();
});

test("the demo employee sees only what an employee may", async ({ page }) => {
  await page.goto("/signin");
  await page.getByRole("button", { name: /^Demo Employee/ }).click();
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Ask", exact: true })).toBeVisible();
  await page.getByRole("link", { name: /^Documents/ }).click();
  await expect(page.getByRole("link", { name: "Password and MFA Standard" })).toBeVisible();
  await expect(page.getByText("Salary Bands 2026")).toHaveCount(0);
});

test("research mode plans several searches and cites both documents", async ({ page }) => {
  await page.goto("/signin");
  await signIn(page, "asha");
  await expect(page.getByRole("heading", { name: "Ask", exact: true })).toBeVisible();
  await page.getByLabel(/Research mode/).check();
  await page.getByLabel("Your question").fill("How long must my password be, and how many days of annual leave do I get?");
  await page.keyboard.press("Enter");
  await expect(page.getByText("Research mode").first()).toBeVisible();
  await expect(page.getByRole("button", { name: /^Source \d: / }).first()).toBeVisible({ timeout: 90_000 });
  await page.getByText("How this was answered").last().click();
  await expect(page.getByText(/Split your question into \d searches/)).toBeVisible();
  await expect(page.getByText(/Read \d documents? you are allowed to see/)).toBeVisible();
  await shot(page, "33-research");
});
