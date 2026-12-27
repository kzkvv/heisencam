import { baseUrl } from "@/api/baseUrl";
import ActivityIndicator from "@/components/indicators/activity-indicator";
import Logo from "@/components/Logo";
import JSMpegPlayer from "@/components/player/JSMpegPlayer";
import { Button } from "@/components/ui/button";
import { LanguageProvider } from "@/context/language-provider";
import { ThemeProvider } from "@/context/theme-provider";
import {
  type GuestLiveCamera,
  useGuestLiveCameras,
} from "@/hooks/use-guest-live-cameras";
import { useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { LuLogIn } from "react-icons/lu";

export default function GuestLive() {
  return (
    <ThemeProvider defaultTheme="system" storageKey="frigate-ui-theme">
      <LanguageProvider>
        <GuestLiveView />
      </LanguageProvider>
    </ThemeProvider>
  );
}

function GuestLiveView() {
  const { t } = useTranslation("components/auth");
  const { data: cameras, error, isLoading, mutate } = useGuestLiveCameras();
  const [selected, setSelected] = useState<string>();
  const camera =
    cameras?.find((camera) => camera.name === selected) ?? cameras?.[0];

  return (
    <div className="flex h-full flex-col overflow-y-auto bg-background text-foreground">
      <header className="flex min-h-14 shrink-0 items-center justify-between gap-2 border-b border-border px-3 pt-[env(safe-area-inset-top)] sm:px-6">
        <div className="flex items-center gap-2 text-lg font-semibold">
          <Logo className="size-8" />
          <h1>{t("guest.title")}</h1>
        </div>
        <Button asChild variant="ghost" className="gap-2">
          <a href={`${baseUrl}login`}>
            <LuLogIn className="size-5" aria-hidden="true" />
            {t("guest.signIn")}
          </a>
        </Button>
      </header>
      <main className="mx-auto w-full max-w-5xl space-y-4 p-4 sm:p-6">
        {isLoading ? (
          <ActivityIndicator />
        ) : error ? (
          <p role="status">{t("guest.unavailable")}</p>
        ) : camera && cameras ? (
          <>
            <label className="flex flex-wrap items-center gap-2 text-sm font-medium">
              {t("guest.camera")}
              <select
                className="max-w-full rounded-md border border-input bg-background py-1.5 pl-2 pr-8"
                value={camera.name}
                onChange={(event) => setSelected(event.target.value)}
              >
                {cameras.map(({ name }) => (
                  <option key={name}>{name}</option>
                ))}
              </select>
            </label>
            <GuestStream
              key={camera.name}
              camera={camera}
              refreshCatalog={() => void mutate()}
            />
          </>
        ) : (
          <p role="status">{t("guest.noCameras")}</p>
        )}
      </main>
    </div>
  );
}

function GuestStream({
  camera,
  refreshCatalog,
}: {
  camera: GuestLiveCamera;
  refreshCatalog: () => void;
}) {
  const { t } = useTranslation("components/auth");
  const containerRef = useRef<HTMLDivElement>(null);
  const [playing, setPlaying] = useState(false);

  return (
    <div
      className="relative max-h-[70dvh] w-full overflow-hidden rounded-lg bg-black text-white"
      style={{ aspectRatio: camera.width / camera.height }}
      ref={containerRef}
    >
      {!playing && (
        <div className="absolute inset-0 grid place-items-center" role="status">
          {t("guest.waitingForVideo")}
        </div>
      )}
      <JSMpegPlayer
        className="size-full"
        camera={camera.name}
        width={camera.width}
        height={camera.height}
        containerRef={containerRef}
        playbackEnabled
        useWebGL
        guest
        onPlaying={() => setPlaying(true)}
        onDisconnect={() => {
          setPlaying(false);
          refreshCatalog();
        }}
      />
    </div>
  );
}
