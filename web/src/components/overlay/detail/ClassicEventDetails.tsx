import { lazy, Suspense, useState } from "react";
import { useTranslation } from "react-i18next";
import { useApiHost } from "@/api";
import ActivityIndicator from "@/components/indicators/activity-indicator";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import type { Event } from "@/types/event";
import type { SearchResult } from "@/types/search";
import { demoBuild } from "@/env";

const EventClip = lazy(() => import("./EventClip"));
const InlineTrackingDetails = lazy(() =>
  import("./TrackingDetails").then((module) => ({
    default: module.InlineTrackingDetails,
  })),
);

const EVENT_TABS = ["clip", "snapshot", "tracking_details"] as const;

export type ClassicEventTab = (typeof EVENT_TABS)[number];

type ClassicEventDetailsProps = {
  event: SearchResult;
  preferredTab: ClassicEventTab;
  onTabChange: (value: ClassicEventTab) => void;
};

export default function ClassicEventDetails({
  event,
  preferredTab,
  onTabChange,
}: ClassicEventDetailsProps) {
  const { t } = useTranslation("views/explore");
  const apiHost = useApiHost();
  const tab = !event.has_clip
    ? "snapshot"
    : demoBuild && preferredTab === "tracking_details"
      ? "clip"
      : preferredTab;
  const tabs = demoBuild
    ? EVENT_TABS.filter((name) => name !== "tracking_details")
    : EVENT_TABS;
  const [failedSnapshot, setFailedSnapshot] = useState<string>();
  const snapshotVersion = `${event.id}:${event.has_snapshot}:${event.end_time}`;
  const snapshot = demoBuild
    ? "thumbnail.webp"
    : "snapshot.jpg?crop=0&bbox=1&height=0";
  const snapshotAvailable =
    failedSnapshot !== snapshotVersion &&
    (demoBuild || event.has_snapshot || event.end_time == null);

  return (
    <Tabs
      value={tab}
      activationMode="manual"
      onValueChange={(value) => {
        if (value === "snapshot") setFailedSnapshot(undefined);
        onTabChange(value as ClassicEventTab);
      }}
      className="mx-auto mb-3 w-full max-w-6xl"
    >
      <TabsList
        aria-label={t("classic.eventTabs")}
        className="mx-auto flex h-auto w-fit flex-wrap gap-2 bg-transparent p-0"
      >
        {tabs.map((name) => (
          <TabsTrigger
            key={name}
            value={name}
            disabled={name !== "snapshot" && !event.has_clip}
            className="rounded-full px-2.5 py-2 text-foreground data-[state=active]:bg-blue-600 data-[state=active]:text-white sm:px-3"
          >
            {t(`classic.tabs.${name}`)}
          </TabsTrigger>
        ))}
      </TabsList>

      <TabsContent value="clip" className="aspect-video max-h-[70dvh] w-full">
        <Suspense fallback={<ActivityIndicator />}>
          <EventClip search={event} padding={0} customControls />
        </Suspense>
      </TabsContent>

      <TabsContent value="snapshot">
        {snapshotAvailable ? (
          <img
            className="mx-auto max-h-[75dvh] w-full rounded object-contain"
            src={`${apiHost}api/events/${event.id}/${snapshot}`}
            alt={t("classic.tabs.snapshot")}
            onError={() => setFailedSnapshot(snapshotVersion)}
          />
        ) : (
          <p className="py-6 text-center text-muted-foreground">
            {t("trackingDetails.noImageFound")}
          </p>
        )}
      </TabsContent>

      {!demoBuild && (
        <TabsContent value="tracking_details">
          <Suspense fallback={<ActivityIndicator />}>
            <InlineTrackingDetails event={event as unknown as Event} />
          </Suspense>
        </TabsContent>
      )}
    </Tabs>
  );
}
