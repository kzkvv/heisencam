import { describe, expect, it } from "vitest";
import { getDefaultFormState, type RJSFSchema } from "@rjsf/utils";
import validator from "@rjsf/validator-ajv8";
import { transformSchema } from "@/lib/config-schema";
import {
  buildOverrides,
  getEffectiveHiddenFields,
  prepareSectionSavePayload,
  sanitizeSectionData,
} from "@/utils/configUtil";
import { configFactory } from "../../../../e2e/fixtures/mock-data/config";
import { synthesizeMissingFilters } from "./section-special-cases";
import {
  buildTranslationPath,
  getFilterObjectLabel,
} from "../theme/utils/i18n";

const schema = {
  type: "object",
  properties: {
    filters: {
      additionalProperties: {
        properties: { threshold: { type: "number", default: 0.7 } },
      },
    },
    fresh_confirmation: {
      type: "object",
      additionalProperties: {
        type: "object",
        properties: {
          mode: {
            type: "string",
            enum: ["off", "shadow", "enabled"],
            default: "off",
          },
          min_hits: { type: "integer", default: 2 },
          motion: {
            default: null,
            anyOf: [
              {
                type: "object",
                properties: {
                  min_score: { type: "number" },
                  min_span_seconds: { type: "number", default: 0.39 },
                },
                required: ["min_score"],
              },
              { type: "null" },
            ],
          },
        },
      },
    },
  },
} satisfies RJSFSchema;

describe("per-label confirmation settings", () => {
  it("uses schema defaults without activating rules or saving unrelated overrides", () => {
    const saved = {
      track: ["person", "car"],
      filters: { car: { threshold: 0.65 } },
      fresh_confirmation: { person: { mode: "shadow", min_hits: 3 } },
    };
    const baseline = synthesizeMissingFilters("objects", saved, schema);
    const form = {
      track: saved.track,
      filters: { ...saved.filters, person: { threshold: 0.7 } },
      fresh_confirmation: {
        ...saved.fresh_confirmation,
        car: { mode: "off", min_hits: 2, motion: null },
      },
    };
    const rendered = getDefaultFormState(
      validator,
      transformSchema(schema).schema,
      baseline,
    );
    expect(rendered).toMatchObject({
      fresh_confirmation: { car: { motion: null } },
    });
    expect(baseline).toEqual(form);
    expect(buildOverrides(form, baseline, {})).toBeUndefined();
    form.fresh_confirmation.car.mode = "enabled";
    expect(buildOverrides(form, baseline, {})).toEqual({
      fresh_confirmation: { car: { mode: "enabled" } },
    });
    expect(saved.fresh_confirmation).not.toHaveProperty("car");
  });

  it.each(["objects", "front_door::objects"])(
    "keeps generated defaults out of Save All for %s",
    (pendingDataKey) => {
      const fixture = configFactory();
      const objects = {
        track: ["person", "car"],
        filters: { person: { threshold: 0.7 }, car: { threshold: 0.65 } },
        fresh_confirmation: { person: { mode: "shadow", min_hits: 3 } },
      };
      const config = {
        ...fixture,
        objects,
        cameras: {
          front_door: { ...fixture.cameras.front_door, objects },
        },
      };
      const section = { properties: { objects: schema } };
      const fullSchema = { ...section, definitions: { CameraConfig: section } };
      const pendingData = {
        ...objects,
        fresh_confirmation: {
          ...objects.fresh_confirmation,
          car: { mode: "off", min_hits: 2, motion: null },
        },
      };
      const save = () =>
        prepareSectionSavePayload({
          config,
          pendingDataKey,
          pendingData,
          fullSchema,
        });
      expect(save()).toBeNull();
      pendingData.fresh_confirmation.car.mode = "shadow";
      expect(save()?.sanitizedOverrides).toEqual({
        fresh_confirmation: { car: { mode: "shadow" } },
      });
    },
  );

  it.each(["global", "camera"] as const)(
    "keeps confirmation bounds off attribute filters at %s scope",
    (level) => {
      const config = configFactory();
      const hidden = getEffectiveHiddenFields("objects", level, {
        level,
        fullConfig: {
          ...config,
          model: { ...config.model, all_attributes: ["face"] },
        },
        formData: { track: ["person", "face"] },
      });
      const filter = {
        min_score: 0.6,
        min_confirmation_area: 800,
        max_confirmation_area: 0.3,
      };
      const data = { filters: { person: filter, face: { ...filter } } };
      expect(sanitizeSectionData(data, hidden)).toEqual({
        filters: { person: filter, face: { min_score: 0.6 } },
      });
    },
  );

  it("preserves audio and object schemas without the option", () => {
    const old = { properties: { filters: schema.properties.filters } };
    expect(
      synthesizeMissingFilters("objects", { track: ["car"] }, old),
    ).toEqual({ track: ["car"], filters: { car: { threshold: 0.7 } } });
    expect(
      synthesizeMissingFilters("audio", { listen: ["bark"] }, schema),
    ).toEqual({ listen: ["bark"], filters: { bark: { threshold: 0.7 } } });
  });

  it("uses the object name for the group and the shared nested keys for its fields", () => {
    const path = ["fresh_confirmation", "person"];
    expect(getFilterObjectLabel(path)).toBe("person");
    expect(buildTranslationPath([...path, "mode"])).toBe(
      "fresh_confirmation.mode",
    );
    expect(
      buildTranslationPath(["objects", ...path, "motion", "min_strong_hits"]),
    ).toBe("objects.fresh_confirmation.motion.min_strong_hits");
    expect(buildTranslationPath(["filters", "person", "threshold"])).toBe(
      "filters.threshold",
    );
    expect(getFilterObjectLabel(["motion", "threshold"])).toBeUndefined();
  });
});
