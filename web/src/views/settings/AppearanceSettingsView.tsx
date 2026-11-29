import { useEffect } from "react";
import { isMobile } from "react-device-detect";
import { useTranslation } from "react-i18next";
import { SettingsGroupCard } from "@/components/card/SettingsGroupCard";
import Heading from "@/components/ui/heading";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import {
  colorSchemes,
  friendlyColorSchemeName,
  useTheme,
} from "@/context/theme-provider";
import { cn } from "@/lib/utils";

const radioClassName =
  "size-4 shrink-0 accent-primary focus-visible:outline-primary dark:[color-scheme:dark]";

export default function AppearanceSettingsView() {
  const { t } = useTranslation(["views/settings", "common"]);
  const {
    theme,
    colorScheme,
    darkColorScheme,
    setTheme,
    setColorScheme,
    setDarkColorScheme,
  } = useTheme();

  const modes = [
    { value: "light", label: t("menu.darkMode.light", { ns: "common" }) },
    { value: "dark", label: t("menu.darkMode.dark", { ns: "common" }) },
    { value: "system", label: t("menu.withSystem", { ns: "common" }) },
  ] as const;

  useEffect(() => {
    document.title = t("documentTitle.appearance");
  }, [t]);

  return (
    <div className="w-full max-w-5xl space-y-4 pb-4">
      {!isMobile && <Heading as="h4">{t("menu.appearance")}</Heading>}
      <SettingsGroupCard title={t("appearance.themeMode")}>
        <fieldset className="flex flex-wrap gap-x-6 gap-y-3">
          <legend className="sr-only">{t("appearance.themeMode")}</legend>
          {modes.map(({ value, label }) => (
            <Label
              key={value}
              className="flex cursor-pointer items-center gap-2"
            >
              <input
                type="radio"
                name="theme-mode"
                className={radioClassName}
                checked={theme === value}
                onChange={() => setTheme(value)}
              />
              {label}
            </Label>
          ))}
        </fieldset>
      </SettingsGroupCard>
      <SettingsGroupCard title={t("appearance.designProfiles")}>
        <fieldset className="min-w-0">
          <legend className="mb-2 text-sm font-medium">
            {t("appearance.darkProfile")}
          </legend>
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
            {colorSchemes.map((scheme) => (
              <Label
                key={scheme}
                className={cn(
                  "flex cursor-pointer flex-col gap-2 rounded-lg border bg-card p-2.5 hover:border-primary/60",
                  scheme === darkColorScheme && "border-primary",
                )}
              >
                <span
                  aria-hidden="true"
                  className={cn(
                    "dark flex h-14 overflow-hidden rounded-md border border-border bg-background",
                    scheme,
                  )}
                >
                  <span className="w-1/3 border-r border-border p-2">
                    <span className="block h-2 rounded-sm bg-selected" />
                  </span>
                  <span className="m-2 flex-1 rounded-sm border border-border bg-card" />
                </span>
                <span className="flex items-center gap-2 leading-tight">
                  <input
                    type="radio"
                    name="dark-profile"
                    className={radioClassName}
                    checked={scheme === darkColorScheme}
                    onChange={() => setDarkColorScheme(scheme)}
                  />
                  <span className="min-w-0 break-words">
                    {scheme === "theme-default"
                      ? t("appearance.black")
                      : t(friendlyColorSchemeName(scheme), { ns: "common" })}
                    {scheme === "theme-blue" && (
                      <> {t("appearance.classicMark")}</>
                    )}
                  </span>
                </span>
              </Label>
            ))}
          </div>
        </fieldset>
        <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
          <Label htmlFor="light-profile">{t("appearance.lightProfile")}</Label>
          <Select
            value={colorScheme}
            onValueChange={(value) => {
              const scheme = colorSchemes.find((scheme) => scheme === value);
              if (scheme) setColorScheme(scheme);
            }}
          >
            <SelectTrigger
              id="light-profile"
              className="focus:ring-primary sm:w-48"
            >
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {colorSchemes.map((scheme) => (
                <SelectItem key={scheme} value={scheme}>
                  {t(friendlyColorSchemeName(scheme), { ns: "common" })}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
      </SettingsGroupCard>
    </div>
  );
}
