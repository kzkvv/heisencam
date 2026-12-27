import { useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { LuMenu } from "react-icons/lu";
import useSWR from "swr";
import Logo from "../Logo";
import AccountSettings from "../menu/AccountSettings";
import GeneralSettings from "../menu/GeneralSettings";
import { Button } from "../ui/button";
import { Sheet, SheetContent, SheetTitle, SheetTrigger } from "../ui/sheet";
import useNavigation, { ID_LIVE } from "@/hooks/use-navigation";
import { useHasFullCameraAccess } from "@/hooks/use-has-full-camera-access";
import { useIsAdmin } from "@/hooks/use-is-admin";
import { cn } from "@/lib/utils";
import { FrigateConfig } from "@/types/frigateConfig";
import { demoBuild } from "@/env";
import { baseUrl } from "@/api/baseUrl";

function Wordmark({ onNavigate }: { onNavigate?: () => void }) {
  return (
    <Link
      to="/"
      onClick={onNavigate}
      className="flex items-center gap-4 px-2 text-xl font-semibold hover:text-primary-variant"
    >
      <Logo className="size-10" />
      HeisenCam
    </Link>
  );
}

function ClassicNavigation({ onNavigate }: { onNavigate?: () => void }) {
  const { t } = useTranslation("common");
  const { data: config } = useSWR<FrigateConfig>("config");
  const isAdmin = useIsAdmin();
  const hasFullCameraAccess = useHasFullCameraAccess();
  const { pathname: path, hash } = useLocation();
  const pathname = path.replace(/\/$/, "") || "/";
  const modernItems = useNavigation().filter(
    (item) => item.id !== ID_LIVE && item.enabled !== false,
  );

  function item(url: string, title: string, active: boolean) {
    return (
      <Link
        key={url}
        to={url}
        onClick={onNavigate}
        aria-current={active ? "page" : undefined}
        className={cn(
          "block rounded px-2 py-2 text-sm font-semibold hover:bg-accent focus-visible:outline-primary",
          active && "bg-selected/25 hover:bg-selected/30",
        )}
      >
        {t(title)}
      </Link>
    );
  }

  const atLive = pathname === "/";
  const birdseye = atLive && hash === "#birdseye";
  const storage = pathname === "/system" && hash === "#storage";

  return (
    <nav className="flex min-h-0 grow flex-col gap-2 overflow-y-auto p-2">
      {item("/", "menu.classic.cameras", atLive && !birdseye)}
      {hasFullCameraAccess &&
        config?.birdseye.enabled &&
        item("/#birdseye", "menu.classic.birdseye", birdseye)}
      {item("/events", "menu.classic.events", pathname === "/events")}
      {isAdmin && (
        <>
          <hr className="-mx-2 border-secondary-highlight" />
          {item("/system#storage", "menu.classic.storage", storage)}
          {item("/system", "menu.system", pathname === "/system" && !storage)}
          {item("/config", "menu.classic.config", pathname === "/config")}
          {item("/logs", "menu.classic.logs", pathname === "/logs")}
        </>
      )}
      {!demoBuild && (
        <>
          <hr className="-mx-2 border-secondary-highlight" />
          {modernItems.map(({ url, title }) =>
            item(url, title, pathname === url),
          )}
        </>
      )}
      {(!demoBuild || window.__HEISENCAM_DEMO_ROLE__) &&
        item("/settings", "menu.settings", pathname === "/settings")}
      {!demoBuild &&
        isAdmin &&
        item("/replay", "menu.classic.replay", pathname === "/replay")}
    </nav>
  );
}

function NavigationFooter({ mobile = false }: { mobile?: boolean }) {
  const { t } = useTranslation("common");
  if (demoBuild) {
    return (
      <a className="p-2 text-sm underline" href={`${baseUrl}sources/`}>
        {t("demo.sources")}
      </a>
    );
  }
  const controlClass = mobile
    ? "size-9 [&_svg]:size-6 md:[&_svg]:m-0"
    : undefined;
  return (
    <>
      <GeneralSettings className={controlClass} />
      <AccountSettings className={controlClass} />
    </>
  );
}

export default function Sidebar() {
  const { t } = useTranslation("common");
  const [open, setOpen] = useState(false);

  return (
    <>
      <aside className="absolute inset-y-0 left-0 z-10 hidden w-64 flex-col border-r border-border bg-background text-foreground lg:flex">
        <div className="flex h-14 shrink-0 items-center border-b border-secondary-highlight">
          <Wordmark />
        </div>
        <ClassicNavigation />
        <div className="mb-8 flex items-center justify-end gap-3 border-t border-secondary-highlight p-2">
          <NavigationFooter />
        </div>
      </aside>
      <header className="absolute inset-x-0 top-0 z-10 flex h-[calc(3.5rem+env(safe-area-inset-top))] items-center justify-between border-b border-border bg-background px-2 pt-[env(safe-area-inset-top)] text-foreground lg:hidden">
        <div className="flex items-center">
          <Sheet open={open} onOpenChange={setOpen}>
            <SheetTrigger asChild>
              <Button
                variant="ghost"
                size="icon"
                aria-label={t("menu.classic.navigation")}
              >
                <LuMenu className="size-7" />
              </Button>
            </SheetTrigger>
            <SheetContent
              side="left"
              className="flex w-64 flex-col gap-0 p-0 text-foreground"
              aria-describedby={undefined}
            >
              <SheetTitle className="sr-only">
                {t("menu.classic.navigation")}
              </SheetTitle>
              <div className="flex h-14 shrink-0 items-center border-b border-secondary-highlight">
                <Wordmark onNavigate={() => setOpen(false)} />
              </div>
              <ClassicNavigation onNavigate={() => setOpen(false)} />
            </SheetContent>
          </Sheet>
          <Wordmark />
        </div>
        <div className="flex items-center gap-3">
          <NavigationFooter mobile />
        </div>
      </header>
    </>
  );
}
