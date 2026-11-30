/**
 * Detectors and model settings page tests -- HIGH tier.
 *
 * Tests rendering of the detector and local model settings.
 */

import { test, expect } from "../../fixtures/frigate-test";
import { readFileSync } from "node:fs";

const baseSchema = JSON.parse(
  readFileSync(
    new URL("../../fixtures/mock-data/config-schema.json", import.meta.url),
    "utf8",
  ),
);
const detectorSchema = baseSchema.$defs.BaseDetectorConfig;
const configSchema = {
  ...baseSchema,
  properties: {
    ...baseSchema.properties,
    detectors: {
      ...baseSchema.properties.detectors,
      additionalProperties: {
        oneOf: ["cpu", "openvino"].map((type) => ({
          ...detectorSchema,
          properties: { ...detectorSchema.properties, type: { const: type } },
        })),
      },
    },
  },
};

test.describe("Detectors and model Settings @high", () => {
  test("page renders with detector and model cards", async ({ frigateApp }) => {
    await frigateApp.goto("/settings?page=systemDetectorsAndModel");
    await frigateApp.page.waitForTimeout(2000);
    await expect(frigateApp.page.locator("#pageRoot")).toBeVisible();

    const text = await frigateApp.page.textContent("#pageRoot");
    expect(text).toContain("Detectors and model");
    expect(text?.toLowerCase()).toContain("detector hardware");
    expect(text?.toLowerCase()).toContain("detection model");
  });

  test("old systemDetectionModel deep-link no longer routes here", async ({
    frigateApp,
  }) => {
    await frigateApp.goto("/settings?page=systemDetectionModel");
    await frigateApp.page.waitForTimeout(2000);
    // The old page key is no longer in allSettingsViews; the router
    // falls back to its default settings page (uiSettings).
    const text = await frigateApp.page.textContent("#pageRoot");
    expect(text).not.toContain("Detection model");
  });

  test("changing detector type clears its previous model path", async ({
    frigateApp,
  }) => {
    const { page } = frigateApp;
    await frigateApp.installDefaults({
      config: { detectors: { cpu: { model_path: "/models/custom.tflite" } } },
      configSchema,
    });
    await frigateApp.goto("/settings?page=systemDetectorsAndModel");

    await page.getByRole("combobox").filter({ hasText: /^CPU$/ }).click();
    await page.getByRole("option", { name: "OpenVINO", exact: true }).click();

    const request = page.waitForRequest(
      (candidate) =>
        candidate.method() === "PUT" &&
        new URL(candidate.url()).pathname === "/api/config/set",
    );
    await page.getByRole("button", { name: "Save", exact: true }).click();
    expect((await request).postDataJSON()).toMatchObject({
      config_data: {
        detectors: { cpu: { type: "openvino", model_path: null } },
      },
    });
  });

  test("renaming detectors keeps each detector's model path", async ({
    frigateApp,
  }) => {
    const { page } = frigateApp;
    await frigateApp.installDefaults({
      config: {
        detectors: {
          cpu: { model_path: "/models/custom.tflite" },
          backup: { type: "cpu", model_path: null },
        },
      },
      configSchema,
    });
    await frigateApp.goto("/settings?page=systemDetectorsAndModel");

    await page.locator('input[value="cpu"]').fill("renamed");
    await page.keyboard.press("Tab");
    await page.locator('input[value="backup"]').fill("cpu");
    await page.keyboard.press("Tab");
    const request = page.waitForRequest(
      (candidate) =>
        candidate.method() === "PUT" &&
        new URL(candidate.url()).pathname === "/api/config/set",
    );
    await page.getByRole("button", { name: "Save", exact: true }).click();
    expect((await request).postDataJSON()).toMatchObject({
      config_data: {
        detectors: {
          backup: null,
          cpu: { model_path: null },
          renamed: { model_path: "/models/custom.tflite" },
        },
      },
    });
  });

  test("the last OpenVINO detector cannot be removed", async ({
    frigateApp,
  }) => {
    const { page } = frigateApp;
    await frigateApp.installDefaults({
      config: {
        detectors: { cpu: { type: "openvino", device: "CPU" } },
        model: { path: "/openvino-model/ssdlite_mobilenet_v2.xml" },
      },
      configSchema,
    });
    await frigateApp.goto("/settings?page=systemDetectorsAndModel");

    await expect(
      page.getByRole("button", { name: "Remove detector", exact: true }),
    ).toBeDisabled();
    await expect(
      page.getByRole("textbox", { name: "Custom object detector model path" }),
    ).toHaveValue("/openvino-model/ssdlite_mobilenet_v2.xml");
  });
});
