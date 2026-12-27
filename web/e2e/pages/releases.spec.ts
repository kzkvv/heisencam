import { expect, test } from "@playwright/test";
import { readFileSync } from "node:fs";

const [latest] = JSON.parse(
  readFileSync(new URL("../../../docs/versions.json", import.meta.url), "utf8"),
) as string[];
const image = `ghcr.io/kzkvv/heisencam:${latest}`;
const profiles = [
  ["Standard x86_64", ""],
  ["Intel Device", ""],
  ["NVIDIA GPU", "-tensorrt"],
  ["NVIDIA Jetson", "-tensorrt-jp6"],
  ["AMD GPU", "-rocm"],
  ["Apple Silicon", "-standard-arm64"],
  ["Raspberry Pi", ""],
  ["Rockchip", "-rk"],
  ["Synaptics", "-synaptics"],
] as const;

test("search finds the release and the version switch keeps the chapter", async ({
  page,
}) => {
  await page.goto("./");
  await page.getByLabel("Search", { exact: true }).click();
  await page.getByRole("combobox", { name: "Search" }).fill(latest);
  await page
    .getByRole("option", { name: /Try HeisenCam/ })
    .first()
    .click();
  await expect(page).toHaveURL(/\/guides\/heisencam-demo\b/);
  const commands = page.locator("article pre").first();
  await expect(commands).toContainText(`--branch v${latest}`);
  await expect(commands).toContainText(`HEISENCAM_IMAGE=${image}`);
  await page
    .getByRole("button", { name: `${latest} · Latest release` })
    .click();
  await page.getByRole("link", { name: "0.18.3 · Previous version" }).click();
  await expect(page).toHaveURL(/\/0\.18\.3\/guides\/heisencam-demo\b/);
  await expect(commands).toContainText("heisencam:candidate-0.18.3");
  await page.getByRole("link", { name: "Open the latest guide" }).click();
  await expect(commands).toContainText(`--branch v${latest}`);
});

test("each hardware profile resolves to the corresponding release image", async ({
  page,
}) => {
  await page.goto("frigate/installation/#docker");
  const yaml = page.getByRole("tabpanel").locator("pre");
  for (const [name, suffix] of profiles) {
    await page.getByRole("button", { name: new RegExp(name) }).click();
    await expect(yaml).toContainText(`image: ${image}${suffix}`);
    const line = (await yaml.innerText())
      .split("\n")
      .find((s) => s.trim().startsWith("image:"));
    expect(line?.trim()).toBe(`image: ${image}${suffix}`);
  }
});

test("the archive warns before copying an upstream profile and offers the same device", async ({
  page,
}) => {
  await page.goto("0.18.3/frigate/installation/#docker");
  const upgrade = page.getByRole("link", { name: "Use the HeisenCam image" });
  for (const [name] of profiles) {
    await page.getByRole("button", { name: new RegExp(name) }).click();
    if (name === "Standard x86_64" || name === "Intel Device") {
      await expect(upgrade).toHaveCount(0);
    } else {
      await expect(upgrade).toBeVisible();
    }
  }
  await page.getByRole("button", { name: /NVIDIA GPU/ }).click();
  await upgrade.click();
  await expect(page.getByRole("tabpanel").locator("pre")).toContainText(
    `image: ${image}-tensorrt`,
  );
  await expect(upgrade).toHaveCount(0);
});
