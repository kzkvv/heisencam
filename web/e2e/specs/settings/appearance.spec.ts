import { test, expect } from "../../fixtures/frigate-test";
import { viewerProfile } from "../../fixtures/mock-data/profile";

test("dark profile recolors navigation and persists @high @mobile", async ({
  frigateApp,
}) => {
  const { page, isMobile } = frigateApp;
  await frigateApp.installDefaults({ profile: viewerProfile() });
  await page.emulateMedia({ colorScheme: "dark" });
  await frigateApp.goto("/");

  const shell = page.locator(isMobile ? "header" : "aside").first();
  const body = page.locator("body");
  await expect(body).toHaveCSS("background-color", "rgb(0, 0, 0)");
  await expect(shell).toHaveCSS("background-color", "rgb(0, 0, 0)");

  if (isMobile) {
    await shell.getByRole("button", { name: "Navigation" }).click();
    const drawer = page.getByRole("dialog", { name: "Navigation" });
    await expect(drawer).toHaveCSS("background-color", "rgb(0, 0, 0)");
    await drawer.getByRole("link", { name: "Settings", exact: true }).click();
  } else {
    await shell.getByRole("link", { name: "Settings", exact: true }).click();
  }
  await page
    .locator("#pageRoot")
    .getByText("Appearance", { exact: true })
    .click();

  const darkProfiles = page.getByRole("group", {
    name: "Dark mode profile",
  });
  const blackProfile = darkProfiles.getByRole("radio", { name: "Black" });
  await expect(blackProfile).toBeChecked();
  await blackProfile.press("ArrowRight");
  await expect(
    darkProfiles.getByRole("radio", { name: "Blue (Classic)", exact: true }),
  ).toBeChecked();
  await expect(shell).toHaveCSS("background-color", "rgb(4, 15, 42)");

  await page.reload();
  await expect(shell).toHaveCSS("background-color", "rgb(4, 15, 42)");
  await page.emulateMedia({ colorScheme: "light" });
  await expect(shell).toHaveCSS("background-color", "rgb(255, 255, 255)");
  await page.emulateMedia({ colorScheme: "dark" });
  await expect(shell).toHaveCSS("background-color", "rgb(4, 15, 42)");
});

test("legacy palette is kept and light and dark profiles can diverge @high", async ({
  frigateApp,
}) => {
  const { page, isMobile } = frigateApp;
  await page.addInitScript(() => {
    localStorage.setItem(
      "frigate-ui-theme",
      JSON.stringify({ theme: "light", colorScheme: "theme-green" }),
    );
  });
  await frigateApp.goto("/");
  const shell = page.locator(isMobile ? "header" : "aside").first();
  await shell.getByRole("button", { name: "Settings", exact: true }).click();
  await page.getByText("Design profiles", { exact: true }).click();

  const root = page.locator("html");
  const body = page.locator("body");
  const darkProfiles = page.getByRole("group", {
    name: "Dark mode profile",
  });
  const mode = page.getByRole("group", { name: "Theme mode" });
  await expect(root).toHaveClass(/theme-green/);
  await expect(
    darkProfiles.getByRole("radio", { name: "Green" }),
  ).toBeChecked();

  await darkProfiles.getByText("Black", { exact: true }).click();
  await expect(root).toHaveClass(/theme-green/);
  await mode.getByRole("radio", { name: "Dark" }).click();
  await expect(body).toHaveCSS("background-color", "rgb(0, 0, 0)");

  const lightProfile = page.getByRole("combobox", {
    name: "Light mode profile",
  });
  await lightProfile.click();
  await page.getByRole("option", { name: "Nord" }).click();
  await expect(body).toHaveCSS("background-color", "rgb(0, 0, 0)");
  await mode.getByRole("radio", { name: "Light" }).click();
  await expect(root).toHaveClass(/theme-nord/);
});
