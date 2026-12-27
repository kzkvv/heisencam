import { useMemo } from "react";
import { baseUrl } from "@/api/baseUrl";
import { GenericVideoPlayer } from "@/components/player/GenericVideoPlayer";
import { REVIEW_PADDING } from "@/types/review";
import type { SearchResult } from "@/types/search";
import { demoBuild } from "@/env";
import DemoVideo from "@/demo/DemoVideo";
import { demoEventOffset } from "@/demo/source";

type VideoTabProps = {
  search: SearchResult;
  padding?: number;
  customControls?: boolean;
};

export default function EventClip({
  search,
  padding = REVIEW_PADDING,
  customControls,
}: VideoTabProps) {
  const { start_time, end_time } = search;
  const clipTimeRange = useMemo(() => {
    const startTime = start_time - padding;
    const endTime = (end_time ?? Date.now() / 1000) + padding;
    return `start/${startTime}/end/${endTime}`;
  }, [start_time, end_time, padding]);

  if (demoBuild) {
    return (
      <DemoVideo camera={search.camera} startAt={demoEventOffset(search.id)} />
    );
  }

  const source = `${baseUrl}vod/${search.camera}/${clipTimeRange}/index.m3u8`;

  return (
    <>
      <span tabIndex={0} className="sr-only" />
      <GenericVideoPlayer
        source={source}
        customControls={customControls}
        clickToPlayPause={false}
      />
    </>
  );
}
