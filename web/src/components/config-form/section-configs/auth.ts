import type { SectionConfigOverrides } from "./types";
import type { FormContext } from "../theme/widgets/SwitchesWidget";

const auth: SectionConfigOverrides = {
  base: {
    sectionDocs: "/configuration/authentication",
    restartRequired: [
      "enabled",
      "guest_live_enabled",
      "guest_live_cameras",
      "reset_admin_password",
      "failed_login_rate_limit",
    ],
    fieldOrder: [
      "enabled",
      "guest_live_enabled",
      "guest_live_cameras",
      "reset_admin_password",
      "cookie_name",
      "cookie_secure",
      "session_length",
      "refresh_time",
      "native_oauth_url",
      "failed_login_rate_limit",
      "trusted_proxies",
      "hash_iterations",
      "roles",
    ],
    hiddenFields: ["admin_first_time_login", "roles"],
    advancedFields: [
      "cookie_name",
      "cookie_secure",
      "session_length",
      "refresh_time",
      "failed_login_rate_limit",
      "trusted_proxies",
      "hash_iterations",
      "roles",
    ],
    uiSchema: {
      guest_live_cameras: {
        "ui:widget": "switches",
        "ui:options": {
          getEntities: ({ fullConfig }: FormContext) =>
            Object.keys(fullConfig?.cameras ?? {})
              .filter(
                (name) => name !== "birdseye" && !name.startsWith("_replay_"),
              )
              .sort(),
          i18nKey: "guestLiveCameras",
          listClassName:
            "relative max-h-64 overflow-y-auto scrollbar-container",
        },
      },
      reset_admin_password: {
        "ui:widget": "switch",
      },
      native_oauth_url: {
        "ui:options": { size: "lg" },
      },
      failed_login_rate_limit: {
        "ui:options": { size: "md" },
      },
    },
  },
};

export default auth;
