import { createContext, useContext, useEffect, useState } from "react";

const themes = ["light", "dark", "system"] as const;
type Theme = (typeof themes)[number];
type ActiveTheme = Exclude<Theme, "system">;

// eslint-disable-next-line react-refresh/only-export-components
export const colorSchemes = [
  "theme-default",
  "theme-blue",
  "theme-green",
  "theme-nord",
  "theme-red",
  "theme-high-contrast",
] as const;

type ColorScheme = (typeof colorSchemes)[number];

// Helper function to generate friendly color scheme names
// eslint-disable-next-line react-refresh/only-export-components
export const friendlyColorSchemeName = (className: string): string => {
  const words = className.split("-").slice(1); // Exclude the first word (e.g., 'theme')
  return "menu.theme." + words.join("");
};

type ThemeProviderProps = {
  children: React.ReactNode;
  defaultTheme?: Theme;
  defaultColorScheme?: ColorScheme;
  storageKey?: string;
};

type ThemePreferences = {
  theme: Theme;
  colorScheme: ColorScheme;
  darkColorScheme: ColorScheme;
};

type ThemeProviderState = ThemePreferences & {
  systemTheme?: ActiveTheme;
  setTheme: (theme: Theme) => void;
  setColorScheme: (colorScheme: ColorScheme) => void;
  setDarkColorScheme: (colorScheme: ColorScheme) => void;
};

const initialState: ThemeProviderState = {
  theme: "system",
  systemTheme: undefined,
  colorScheme: "theme-default",
  darkColorScheme: "theme-default",
  setTheme: () => null,
  setColorScheme: () => null,
  setDarkColorScheme: () => null,
};

const ThemeProviderContext = createContext<ThemeProviderState>(initialState);

function updateThemeMetaTags(theme: ActiveTheme): void {
  const isDark = theme === "dark";
  const metaDefinitions = [
    { name: "theme-color", content: isDark ? "#000000" : "#ffffff" },
    {
      name: "apple-mobile-web-app-status-bar-style",
      content: isDark ? "black" : "default",
    },
  ];

  for (const { name, content } of metaDefinitions) {
    const tags = document.head.querySelectorAll<HTMLMetaElement>(
      `meta[name="${name}"]`,
    );
    const matchingTags =
      tags.length > 0
        ? Array.from(tags)
        : [document.head.appendChild(document.createElement("meta"))];

    for (const tag of matchingTags) {
      tag.name = name;
      tag.content = content;
    }
  }
}

export function ThemeProvider({
  children,
  defaultTheme = "system",
  defaultColorScheme = "theme-default",
  storageKey = "frigate-ui-theme",
  ...props
}: ThemeProviderProps) {
  const [preferences, setPreferences] = useState<ThemePreferences>(() => {
    const defaults = {
      theme: defaultTheme,
      colorScheme: defaultColorScheme,
      darkColorScheme: defaultColorScheme,
    };

    try {
      const stored = JSON.parse(localStorage.getItem(storageKey) || "{}");
      const colorScheme =
        colorSchemes.find((scheme) => scheme === stored?.colorScheme) ??
        defaults.colorScheme;

      return {
        theme:
          themes.find((theme) => theme === stored?.theme) ?? defaults.theme,
        colorScheme,
        // Older preferences used the same palette in both modes.
        darkColorScheme:
          colorSchemes.find((scheme) => scheme === stored?.darkColorScheme) ??
          colorScheme,
      };
    } catch (error) {
      // eslint-disable-next-line no-console
      console.error("Error parsing theme data from storage:", error);
      return defaults;
    }
  });
  const { theme, colorScheme, darkColorScheme } = preferences;

  const [systemPrefersDark, setSystemPrefersDark] = useState(
    () => window.matchMedia("(prefers-color-scheme: dark)").matches,
  );

  useEffect(() => {
    const mediaQuery = window.matchMedia("(prefers-color-scheme: dark)");
    const handleChange = () => setSystemPrefersDark(mediaQuery.matches);
    mediaQuery.addEventListener("change", handleChange);
    return () => mediaQuery.removeEventListener("change", handleChange);
  }, []);

  const activeTheme =
    theme === "system" ? (systemPrefersDark ? "dark" : "light") : theme;
  const activeColorScheme =
    activeTheme === "dark" ? darkColorScheme : colorScheme;

  useEffect(() => {
    const root = document.documentElement;
    root.classList.remove("light", "dark", "system", ...colorSchemes);
    root.classList.add(activeTheme, activeColorScheme);
    if (theme === "system") root.classList.add("system");
    updateThemeMetaTags(activeTheme);
  }, [activeTheme, activeColorScheme, theme]);

  useEffect(() => {
    try {
      localStorage.setItem(storageKey, JSON.stringify(preferences));
    } catch (error) {
      // eslint-disable-next-line no-console
      console.error("Error saving theme data to storage:", error);
    }
  }, [preferences, storageKey]);

  const value: ThemeProviderState = {
    ...preferences,
    systemTheme: theme === "system" ? activeTheme : undefined,
    setTheme: (theme) => setPreferences((current) => ({ ...current, theme })),
    setColorScheme: (colorScheme) =>
      setPreferences((current) => ({ ...current, colorScheme })),
    setDarkColorScheme: (darkColorScheme) =>
      setPreferences((current) => ({ ...current, darkColorScheme })),
  };

  return (
    <ThemeProviderContext {...props} value={value}>
      {children}
    </ThemeProviderContext>
  );
}

// eslint-disable-next-line react-refresh/only-export-components
export const useTheme = () => {
  const context = useContext(ThemeProviderContext);

  if (context === undefined)
    throw new Error("useTheme must be used within a ThemeProvider");

  return context;
};
