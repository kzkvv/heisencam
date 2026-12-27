/**
 * Auth and role tests -- HIGH tier.
 *
 * Admin access to /system, /config, /logs; viewer access denied
 * markers (via i18n heading, not a data-testid we don't own);
 * viewer nav restrictions; all-routes smoke.
 */

import { test, expect } from "../fixtures/frigate-test";
import { viewerProfile } from "../fixtures/mock-data/profile";

test.describe("Guest live view @high @mobile", () => {
  test("opens only guest streams and keeps the sign-in link", async ({
    frigateApp,
  }) => {
    const { page } = frigateApp;
    const sockets: string[] = [];
    const privateRequests: string[] = [];
    await page.route("**/api/auth/first_time_login", (route) =>
      route.fulfill({ json: { admin_first_time_login: false } }),
    );
    await page.route("**/api/guest/cameras", (route) =>
      route.fulfill({
        json: [
          { name: "entry", width: 640, height: 360 },
          { name: "garden", width: 640, height: 360 },
        ],
      }),
    );
    await page.routeWebSocket(/\/(live\/.*|ws)$/, (socket) => {
      sockets.push(new URL(socket.url()).pathname);
    });
    await page.goto("/login.html");
    const guestLink = page.getByRole("link", { name: "Continue as guest" });
    await expect(guestLink).toBeVisible();
    await page.evaluate(() => document.fonts.ready.then(() => {}));
    page.on("request", (request) => {
      const path = new URL(request.url()).pathname;
      if (path.startsWith("/api/") && path !== "/api/guest/cameras") {
        privateRequests.push(path);
      }
    });
    await guestLink.click();
    const selector = page.getByRole("combobox", { name: "Camera" });
    await expect(selector).toHaveValue("entry");
    await expect.poll(() => sockets).toEqual(["/live/guest/jsmpeg/entry"]);
    await selector.selectOption("garden");
    await expect
      .poll(() => sockets)
      .toEqual(["/live/guest/jsmpeg/entry", "/live/guest/jsmpeg/garden"]);

    const login = page.getByRole("link", { name: "Sign in" });
    await expect(login).toHaveAttribute("href", /\/login$/);
    await expect(login.locator("svg")).toBeVisible();
    expect(privateRequests).toEqual([]);
  });

  test("an empty camera list opens no video", async ({ frigateApp }) => {
    const { page } = frigateApp;
    const sockets: string[] = [];
    await page.route("**/api/guest/cameras", (route) =>
      route.fulfill({ json: [] }),
    );
    await page.routeWebSocket("**/live/**", (socket) => {
      sockets.push(socket.url());
    });
    await page.goto("/guest/");
    await expect(page.getByText("No live cameras are shared.")).toBeVisible();
    await expect(page.getByRole("combobox")).toHaveCount(0);
    expect(sockets).toEqual([]);
  });

  test("a revoked stream switches to the remaining guest camera", async ({
    frigateApp,
  }) => {
    const { page } = frigateApp;
    const entry = { name: "entry", width: 640, height: 360 };
    const garden = { ...entry, name: "garden" };
    let catalog = [entry, garden];
    const sockets: string[] = [];
    await page.route("**/api/guest/cameras", (route) =>
      route.fulfill({ json: catalog }),
    );
    await page.routeWebSocket("**/live/**", (socket) => {
      const path = new URL(socket.url()).pathname;
      sockets.push(path);
      if (path === "/live/guest/jsmpeg/entry") {
        catalog = [garden];
        void socket.close();
      }
    });

    await page.goto("/guest");
    const selector = page.getByRole("combobox", { name: "Camera" });
    await expect(selector).toHaveValue("garden");
    await expect(selector.getByRole("option")).toHaveCount(1);
    await expect
      .poll(() => sockets)
      .toEqual(["/live/guest/jsmpeg/entry", "/live/guest/jsmpeg/garden"]);
  });

  test("losing the final guest stream clears the player", async ({
    frigateApp,
  }) => {
    const { page } = frigateApp;
    let shared = true;
    await page.route("**/api/guest/cameras", (route) =>
      route.fulfill({
        json: shared ? [{ name: "entry", width: 640, height: 360 }] : [],
      }),
    );
    await page.routeWebSocket("**/live/guest/jsmpeg/entry", (socket) => {
      shared = false;
      void socket.close();
    });

    await page.goto("/guest");
    await expect(page.getByText("No live cameras are shared.")).toBeVisible();
    await expect(page.getByRole("combobox")).toHaveCount(0);
    await expect(page.locator("canvas")).toHaveCount(0);
    await expect(page.getByRole("link", { name: "Sign in" })).toBeVisible();
  });

  test("invalid camera data stays unavailable until a valid reload", async ({
    frigateApp,
  }) => {
    const { page } = frigateApp;
    const camera = { name: "entry", width: 640, height: 360 };
    const sockets: string[] = [];
    let catalog: unknown = { cameras: [camera] };
    await page.route("**/api/guest/cameras", (route) =>
      route.fulfill({ json: catalog }),
    );
    await page.routeWebSocket("**/live/**", (socket) => {
      sockets.push(new URL(socket.url()).pathname);
    });

    await page.goto("/guest");
    const unavailable = page.getByText("Guest live view is unavailable.");
    await expect(unavailable).toBeVisible();
    await page.evaluate(() => document.fonts.ready.then(() => {}));
    catalog = [{ ...camera, width: "640" }];
    await page.reload();
    await expect(unavailable).toBeVisible();
    await expect(page.getByRole("link", { name: "Sign in" })).toBeVisible();
    await page.evaluate(() => document.fonts.ready.then(() => {}));
    expect(sockets).toEqual([]);

    catalog = [camera];
    await page.reload();
    await expect.poll(() => sockets).toEqual(["/live/guest/jsmpeg/entry"]);
  });
});

test.describe("Auth — admin access @high", () => {
  test("admin /system renders general tab", async ({ frigateApp }) => {
    await frigateApp.goto("/system");
    await expect(frigateApp.page.getByLabel("Select general")).toBeVisible({
      timeout: 15_000,
    });
  });

  test("admin /config renders Monaco editor", async ({ frigateApp }) => {
    await frigateApp.goto("/config");
    await expect(
      frigateApp.page
        .locator(".monaco-editor, [data-keybinding-context]")
        .first(),
    ).toBeVisible({ timeout: 15_000 });
  });

  test("admin /logs renders frigate tab", async ({ frigateApp }) => {
    await frigateApp.goto("/logs");
    await expect(frigateApp.page.getByLabel("Select frigate")).toBeVisible({
      timeout: 5_000,
    });
  });
});

test.describe("Auth — viewer restrictions @high", () => {
  for (const path of ["/system", "/config", "/logs"]) {
    test(`viewer on ${path} sees AccessDenied`, async ({ frigateApp }) => {
      await frigateApp.installDefaults({ profile: viewerProfile() });
      await frigateApp.page.goto(path);
      await frigateApp.page.waitForSelector("#pageRoot", { timeout: 10_000 });
      await expect(
        frigateApp.page.getByRole("heading", {
          level: 2,
          name: /access denied/i,
        }),
      ).toBeVisible({ timeout: 10_000 });
    });
  }

  test("viewer sees cameras on /", async ({ frigateApp }) => {
    await frigateApp.installDefaults({ profile: viewerProfile() });
    await frigateApp.page.goto("/");
    await expect(
      frigateApp.page.locator("[data-camera='front_door']"),
    ).toBeVisible({ timeout: 10_000 });
  });

  test("viewer sees severity tabs on /review", async ({ frigateApp }) => {
    await frigateApp.installDefaults({ profile: viewerProfile() });
    await frigateApp.page.goto("/review");
    await expect(frigateApp.page.getByLabel("Alerts")).toBeVisible({
      timeout: 10_000,
    });
  });

  test("viewer can access all non-admin routes without AccessDenied", async ({
    frigateApp,
  }) => {
    await frigateApp.installDefaults({ profile: viewerProfile() });
    const routes = ["/", "/review", "/explore", "/export", "/settings"];
    for (const route of routes) {
      await frigateApp.page.goto(route);
      await frigateApp.page.waitForSelector("#pageRoot", { timeout: 10_000 });
      await expect(
        frigateApp.page.getByRole("heading", {
          level: 2,
          name: /access denied/i,
        }),
      ).toHaveCount(0);
    }
  });
});

test.describe("Auth — viewer nav restrictions (desktop) @high", () => {
  test.skip(({ frigateApp }) => frigateApp.isMobile, "Sidebar only on desktop");

  test("viewer sidebar hides admin routes", async ({ frigateApp }) => {
    await frigateApp.installDefaults({ profile: viewerProfile() });
    await frigateApp.page.goto("/");
    await frigateApp.page.waitForSelector("#pageRoot", { timeout: 10_000 });
    for (const href of ["/system", "/config", "/logs"]) {
      await expect(
        frigateApp.page.locator(`aside a[href='${href}']`),
      ).toHaveCount(0);
    }
  });
});

test.describe("Auth — all routes smoke @high @mobile", () => {
  test("every common route renders #pageRoot", async ({ frigateApp }) => {
    for (const route of ["/", "/review", "/explore", "/export", "/settings"]) {
      await frigateApp.goto(route);
      await expect(frigateApp.page.locator("#pageRoot")).toBeVisible({
        timeout: 10_000,
      });
    }
  });
});
