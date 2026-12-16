import SearchThumbnail from "@/components/card/SearchThumbnail";
import SearchFilterGroup from "@/components/filter/SearchFilterGroup";
import TimeAgo from "@/components/dynamic/TimeAgo";
import FilterSwitch from "@/components/filter/FilterSwitch";
import SearchResultActions from "@/components/menu/SearchResultActions";
import {
  Popover,
  PopoverContent,
  PopoverTrigger,
} from "@/components/ui/popover";
import { useIsAdmin } from "@/hooks/use-is-admin";
import axios from "axios";
import { toast } from "sonner";
import ActivityIndicator from "@/components/indicators/activity-indicator";
import type { ClassicEventTab } from "@/components/overlay/detail/ClassicEventDetails";
import { useUserPersistence } from "@/hooks/use-user-persistence";
import type { SearchTab } from "@/components/overlay/detail/SearchDetailDialog";
import { Toaster } from "@/components/ui/sonner";
import { cn } from "@/lib/utils";
import { demoBuild } from "@/env";
import { FrigateConfig } from "@/types/frigateConfig";
import { SearchFilter, SearchResult, SearchSource } from "@/types/search";
import {
  Fragment,
  lazy,
  Suspense,
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { isDesktop, isMobileOnly } from "react-device-detect";
import {
  LuImage,
  LuPlay,
  LuSearchX,
  LuSettings,
  LuStar,
  LuText,
  LuX,
} from "react-icons/lu";
import useSWR from "swr";
import ExploreView from "../explore/ExploreView";
import useKeyboardListener, {
  KeyModifiers,
} from "@/hooks/use-keyboard-listener";
import scrollIntoView from "scroll-into-view-if-needed";
import InputWithTags from "@/components/input/InputWithTags";
import { ScrollArea, ScrollBar } from "@/components/ui/scroll-area";
import {
  formatDateToLocaleString,
  formatSecondsToDuration,
  formatUnixTimestampToDateTime,
} from "@/utils/dateUtil";
import SearchThumbnailFooter from "@/components/card/SearchThumbnailFooter";
import ExploreSettings from "@/components/settings/SearchSettings";
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import Chip from "@/components/indicators/Chip";
import { TooltipPortal } from "@radix-ui/react-tooltip";
import SearchActionGroup from "@/components/filter/SearchActionGroup";
import { Trans, useTranslation } from "react-i18next";
import { use24HourTime } from "@/hooks/use-date-utils";
import { useLocation, useNavigate } from "react-router-dom";
import { Button } from "@/components/ui/button";
import { IoMdArrowRoundBack } from "react-icons/io";
import { useAllowedCameras } from "@/hooks/use-allowed-cameras";

const SearchDetailDialog = lazy(
  () => import("@/components/overlay/detail/SearchDetailDialog"),
);
const ClassicEventDetails = lazy(
  () => import("@/components/overlay/detail/ClassicEventDetails"),
);

type SearchViewProps = {
  classic?: boolean;
  search: string;
  searchTerm: string;
  searchFilter?: SearchFilter;
  searchResults?: SearchResult[];
  isLoading: boolean;
  isValidating: boolean;
  hasMore: boolean;
  columns: number;
  defaultView?: string;
  setSearch: (search: string) => void;
  setSimilaritySearch: (search: SearchResult) => void;
  setSearchFilter: (filter: SearchFilter) => void;
  onUpdateFilter: (filter: SearchFilter) => void;
  loadMore: () => void;
  refresh: () => Promise<unknown>;
  setColumns: (columns: number) => void;
  setDefaultView: (name: string) => void;
};
export default function SearchView({
  classic = false,
  search,
  searchTerm,
  searchFilter,
  searchResults,
  isLoading,
  isValidating,
  hasMore,
  columns,
  defaultView = "summary",
  setSearch,
  setSimilaritySearch,
  setSearchFilter,
  onUpdateFilter,
  loadMore,
  refresh,
  setColumns,
  setDefaultView,
}: SearchViewProps) {
  const { t } = useTranslation(["views/explore"]);
  const contentRef = useRef<HTMLDivElement | null>(null);
  const { data: config } = useSWR<FrigateConfig>("config", {
    revalidateOnFocus: false,
  });
  const is24Hour = use24HourTime(config);
  const navigate = useNavigate();
  const isAdmin = useIsAdmin();
  const [showFavoriteButton, setShowFavoriteButton, favoriteSettingLoaded] =
    useUserPersistence("showEventFavoriteButton", true);
  const location = useLocation();

  // set by in-app links, since an iOS home screen app has no back gesture
  const canGoBack = location.state?.canGoBack === true;

  const { data: exploreEvents } = useSWR<SearchResult[]>(
    (!searchFilter || Object.keys(searchFilter).length === 0) &&
      !searchTerm &&
      defaultView === "summary"
      ? ["events/explore", { limit: isMobileOnly ? 5 : 10 }]
      : null,
    { revalidateOnFocus: true },
  );

  // grid

  const gridClassName = cn(
    "grid w-full gap-2 px-1 gap-2 lg:gap-4 md:mx-2",
    isMobileOnly && "grid-cols-2",
    {
      "sm:grid-cols-2": columns <= 2,
      "sm:grid-cols-3": columns === 3,
      "sm:grid-cols-4": columns === 4,
      "sm:grid-cols-5": columns === 5,
      "sm:grid-cols-6": columns === 6,
      "sm:grid-cols-7": columns === 7,
      "sm:grid-cols-8": columns === 8,
    },
  );

  // suggestions values
  const allowedCameras = useAllowedCameras();

  const allLabels = useMemo<string[]>(() => {
    if (!config) {
      return [];
    }

    const labels = new Set<string>();
    const cameras = (searchFilter?.cameras || allowedCameras).filter((camera) =>
      allowedCameras.includes(camera),
    );

    cameras.forEach((camera) => {
      if (camera == "birdseye") {
        return;
      }

      const cameraConfig = config.cameras[camera];

      if (!cameraConfig) {
        return;
      }

      cameraConfig.objects.track.forEach((label) => {
        labels.add(label);
      });

      if (cameraConfig.audio.enabled_in_config) {
        cameraConfig.audio.listen.forEach((label) => {
          labels.add(label);
        });
      }
    });

    return [...labels].sort();
  }, [config, searchFilter, allowedCameras]);

  const { data: allSubLabels } = useSWR("sub_labels");
  const hasCustomClassificationModels = useMemo(
    () => Object.keys(config?.classification?.custom ?? {}).length > 0,
    [config],
  );
  const { data: allAttributes } = useSWR(
    hasCustomClassificationModels ? "classification/attributes" : null,
  );
  const { data: allRecognizedLicensePlates } = useSWR(
    "recognized_license_plates",
  );

  const allZones = useMemo<string[]>(() => {
    if (!config) {
      return [];
    }

    const zones = new Set<string>();
    const cameras = (searchFilter?.cameras || allowedCameras).filter((camera) =>
      allowedCameras.includes(camera),
    );

    cameras.forEach((camera) => {
      if (camera == "birdseye") {
        return;
      }

      const cameraConfig = config.cameras[camera];

      if (!cameraConfig) {
        return;
      }

      Object.entries(cameraConfig.zones).map(([name, _]) => {
        zones.add(name);
      });
    });

    return [...zones].sort();
  }, [config, searchFilter, allowedCameras]);

  const suggestionsValues = useMemo(
    () => ({
      cameras: allowedCameras,
      labels: Object.values(allLabels || {}),
      zones: Object.values(allZones || {}),
      sub_labels: allSubLabels,
      ...(hasCustomClassificationModels && { attributes: allAttributes }),
      search_type: ["thumbnail", "description"] as SearchSource[],
      time_range: is24Hour ? ["00:00-23:59"] : ["12:00AM-11:59PM"],
      before: [formatDateToLocaleString()],
      after: [formatDateToLocaleString(-5)],
      min_score: ["50"],
      max_score: ["100"],
      min_speed: ["1"],
      max_speed: ["150"],
      recognized_license_plate: allRecognizedLicensePlates,
      has_clip: ["yes", "no"],
      has_snapshot: ["yes", "no"],
      ...(classic && !demoBuild && { favorites: ["yes"] }),
    }),
    [
      is24Hour,
      allLabels,
      allZones,
      allSubLabels,
      allAttributes,
      allRecognizedLicensePlates,
      allowedCameras,
      hasCustomClassificationModels,
      classic,
    ],
  );

  // detail

  const [selectedId, setSelectedId] = useState<string>();
  const linkedDemoEvent =
    demoBuild && classic
      ? (new URLSearchParams(location.search).get("event") ?? undefined)
      : undefined;
  const [expandedId, setExpandedId] = useState<string>();
  const [classicTab, setClassicTab, classicTabLoaded] =
    useUserPersistence<ClassicEventTab>("classicEventTab", "clip");
  const revealEvent = useCallback((panel: HTMLDivElement | null) => {
    panel?.scrollIntoView({ block: "nearest" });
  }, []);
  const [page, setPage] = useState<SearchTab>("snapshot");

  // remove duplicate event ids

  const uniqueResults = useMemo(() => {
    if (!searchResults) return [];

    const seen = new Set<string>();
    return searchResults.filter(({ id }) => {
      if (seen.has(id)) return false;
      seen.add(id);
      return true;
    });
  }, [searchResults]);

  const searchDetail = useMemo(() => {
    if (!selectedId) return undefined;
    // summary view
    if (defaultView === "summary" && exploreEvents) {
      return exploreEvents.find((r) => r.id === selectedId);
    }
    // grid view
    return uniqueResults.find((r) => r.id === selectedId);
  }, [selectedId, uniqueResults, exploreEvents, defaultView]);

  // search interaction

  const [selectedObjects, setSelectedObjects] = useState<string[]>([]);
  const itemRefs = useRef<(HTMLDivElement | null)[]>([]);

  const onSelectSearch = useCallback(
    (item: SearchResult, ctrl: boolean, page: SearchTab = "snapshot") => {
      if (selectedObjects.length > 1 || ctrl) {
        const index = selectedObjects.indexOf(item.id);

        if (index != -1) {
          if (selectedObjects.length == 1) {
            setSelectedObjects([]);
          } else {
            const copy = [
              ...selectedObjects.slice(0, index),
              ...selectedObjects.slice(index + 1),
            ];
            setSelectedObjects(copy);
          }
        } else {
          const copy = [...selectedObjects];
          copy.push(item.id);
          setSelectedObjects(copy);
        }
      } else if (classic) {
        setClassicTab(page);
        setExpandedId(item.id);
      } else {
        setPage(page);
        setSelectedId(item.id);
      }
    },
    [classic, selectedObjects, setClassicTab],
  );

  const onSelectAllObjects = useCallback(() => {
    if (!uniqueResults || uniqueResults.length == 0) {
      return;
    }

    if (selectedObjects.length < uniqueResults.length) {
      setSelectedObjects(uniqueResults.map((value) => value.id));
    } else {
      setSelectedObjects([]);
    }
  }, [uniqueResults, selectedObjects]);

  useEffect(() => {
    setSelectedObjects([]);
    setExpandedId(linkedDemoEvent);
    if (linkedDemoEvent) setClassicTab("clip");
    // unselect items when search term or filter changes
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [searchTerm, searchFilter, linkedDemoEvent]);

  // confidence score

  const zScoreToConfidence = (score: number) => {
    // Normalizing is not needed for similarity searches
    // Sigmoid function for normalized: 1 / (1 + e^x)
    // Cosine for similarity
    if (searchFilter) {
      const notNormalized = searchFilter?.search_type?.includes("similarity");

      const confidence = notNormalized ? 1 - score : 1 / (1 + Math.exp(score));

      return Math.round(confidence * 100);
    }
  };

  // clear selected item when search results clear
  useEffect(() => {
    if (!searchResults && !exploreEvents) {
      setSelectedId(undefined);
    }
  }, [searchResults, exploreEvents]);

  const hasExistingSearch = useMemo(
    () => searchResults != undefined || searchFilter != undefined,
    [searchResults, searchFilter],
  );

  // keyboard listener

  const [inputFocused, setInputFocused] = useState(false);

  const goToPrevious = useCallback(() => {
    const results =
      exploreEvents && defaultView === "summary"
        ? exploreEvents.filter((event) => event.label === searchDetail?.label)
        : uniqueResults;
    if (results && results.length > 0) {
      const currentIndex = searchDetail
        ? results.findIndex((result) => result.id === searchDetail.id)
        : -1;

      const newIndex =
        currentIndex === -1
          ? results.length - 1
          : (currentIndex - 1 + results.length) % results.length;

      setSelectedId(results[newIndex].id);
    }
  }, [uniqueResults, exploreEvents, searchDetail, defaultView]);

  const goToNext = useCallback(() => {
    const results =
      exploreEvents && defaultView === "summary"
        ? exploreEvents.filter((event) => event.label === searchDetail?.label)
        : uniqueResults;
    if (results && results.length > 0) {
      const currentIndex = searchDetail
        ? results.findIndex((result) => result.id === searchDetail.id)
        : -1;

      const newIndex =
        currentIndex === -1 ? 0 : (currentIndex + 1) % results.length;

      setSelectedId(results[newIndex].id);
    }
  }, [uniqueResults, exploreEvents, searchDetail, defaultView]);

  const onKeyboardShortcut = useCallback(
    (key: string | null, modifiers: KeyModifiers) => {
      if (inputFocused) {
        return false;
      }

      if (!modifiers.down || (!uniqueResults && !exploreEvents)) {
        return true;
      }

      switch (key) {
        case "a":
          if (modifiers.ctrl && !modifiers.repeat) {
            onSelectAllObjects();
            return true;
          }
          break;
        case "Escape":
          setSelectedObjects([]);
          return true;
        case "ArrowLeft":
          goToPrevious();
          return true;
        case "ArrowRight":
          goToNext();
          return true;
      }

      return false;
    },
    [
      uniqueResults,
      exploreEvents,
      inputFocused,
      onSelectAllObjects,
      goToPrevious,
      goToNext,
    ],
  );

  useKeyboardListener(
    ["a", "Escape", "ArrowLeft", "ArrowRight"],
    onKeyboardShortcut,
    contentRef,
  );

  // scroll into view

  const [prevSearchDetail, setPrevSearchDetail] = useState<
    SearchResult | undefined
  >();

  // keep track of previous ref to outline thumbnail when dialog closes
  const prevSearchDetailRef = useRef<SearchResult | undefined>(undefined);

  useEffect(() => {
    if (searchDetail === undefined && prevSearchDetailRef.current) {
      setPrevSearchDetail(prevSearchDetailRef.current);
    }
    prevSearchDetailRef.current = searchDetail;
  }, [searchDetail]);

  useEffect(() => {
    if (uniqueResults && itemRefs.current && prevSearchDetail) {
      const selectedIndex = uniqueResults.findIndex(
        (result) => result.id === prevSearchDetail.id,
      );

      const parent = itemRefs.current[selectedIndex];

      if (selectedIndex !== -1 && parent) {
        const target = parent.querySelector(".review-item-ring");
        if (target) {
          scrollIntoView(target, {
            block: "center",
            behavior: "smooth",
            scrollMode: "if-needed",
          });
          target.classList.add(`outline-selected`);
          target.classList.remove("outline-transparent");

          setTimeout(() => {
            target.classList.remove(`outline-selected`);
            target.classList.add("outline-transparent");
          }, 3000);
        }
      }
    }
    // we only want to scroll when the dialog closes
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [prevSearchDetail]);

  useEffect(() => {
    if (uniqueResults && itemRefs.current && searchDetail) {
      const selectedIndex = uniqueResults.findIndex(
        (result) => result.id === searchDetail.id,
      );

      const parent = itemRefs.current[selectedIndex];

      if (selectedIndex !== -1 && parent) {
        scrollIntoView(parent, {
          block: "center",
          behavior: "smooth",
          scrollMode: "if-needed",
        });
      }
    }
    // we only want to scroll when changing the detail pane
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [searchDetail]);

  // observer for loading more

  const observerTarget = useRef<HTMLDivElement>(null);
  const observerRef = useRef<IntersectionObserver | null>(null);

  useEffect(() => {
    const observer = new IntersectionObserver(
      (entries) => {
        if (entries[0].isIntersecting && hasMore && !isLoading) {
          loadMore();
        }
      },
      { threshold: 1.0 },
    );

    if (observerTarget.current) {
      observer.observe(observerTarget.current);
    }

    observerRef.current = observer;

    return () => {
      if (observerRef.current) {
        observerRef.current.disconnect();
      }
    };
  }, [hasMore, isLoading, loadMore]);

  return (
    <div className="flex size-full flex-col pt-2 md:py-2">
      <Toaster closeButton={true} />
      <div className="relative">
        {searchDetail && (
          <Suspense fallback={<ActivityIndicator />}>
            <SearchDetailDialog
              search={searchDetail}
              page={page}
              setSearch={(item) => setSelectedId(item?.id)}
              setSearchPage={setPage}
              setSimilarity={
                searchDetail && (() => setSimilaritySearch(searchDetail))
              }
              setInputFocused={setInputFocused}
              onPrevious={goToPrevious}
              onNext={goToNext}
            />
          </Suspense>
        )}
      </div>

      <div
        className={cn(
          "flex flex-col items-start space-y-2 pl-2 pr-2 md:mb-2 md:pl-3 lg:relative lg:h-10 lg:flex-row lg:items-center lg:space-y-0",
          config?.semantic_search?.enabled
            ? "justify-between"
            : "justify-center",
          isMobileOnly && "mb-2 h-auto flex-wrap gap-2 space-y-0",
        )}
      >
        {(canGoBack || config?.semantic_search?.enabled) && (
          <div
            className={cn(
              "z-[41] flex w-full flex-row items-start gap-2 lg:absolute lg:top-0 lg:w-1/3",
            )}
          >
            {canGoBack && (
              <Button
                className="flex shrink-0 items-center gap-2.5 rounded-lg"
                aria-label={t("label.back", { ns: "common" })}
                onClick={() => navigate(-1)}
              >
                <IoMdArrowRoundBack className="size-5 text-secondary-foreground" />
                {isDesktop && (
                  <div className="text-primary">
                    {t("button.back", { ns: "common" })}
                  </div>
                )}
              </Button>
            )}
            {config?.semantic_search?.enabled && (
              <div className="min-w-0 flex-1">
                <InputWithTags
                  inputFocused={inputFocused}
                  setInputFocused={setInputFocused}
                  filters={searchFilter ?? {}}
                  setFilters={setSearchFilter}
                  search={search}
                  setSearch={setSearch}
                  allSuggestions={suggestionsValues}
                />
              </div>
            )}
          </div>
        )}

        {hasExistingSearch && (
          <ScrollArea className="w-full whitespace-nowrap lg:ml-[35%]">
            <div className="flex flex-row gap-2">
              {selectedObjects.length == 0 ? (
                <>
                  <SearchFilterGroup
                    className={cn(
                      "w-full justify-between md:justify-start lg:justify-end",
                    )}
                    filter={searchFilter}
                    onUpdateFilter={onUpdateFilter}
                  />
                  {!classic && (
                    <ExploreSettings
                      columns={columns}
                      setColumns={setColumns}
                      defaultView={defaultView}
                      setDefaultView={setDefaultView}
                      filter={searchFilter}
                      onUpdateFilter={onUpdateFilter}
                    />
                  )}
                  <ScrollBar orientation="horizontal" className="h-0" />
                </>
              ) : (
                <div
                  className={cn(
                    "scrollbar-container flex justify-center gap-2 overflow-x-auto",
                    "h-10 w-full justify-between md:justify-start lg:justify-end",
                  )}
                >
                  <SearchActionGroup
                    selectedObjects={selectedObjects}
                    setSelectedObjects={setSelectedObjects}
                    pullLatestData={refresh}
                    onSelectAllObjects={onSelectAllObjects}
                    totalItems={uniqueResults.length}
                  />
                </div>
              )}
            </div>
          </ScrollArea>
        )}
      </div>

      {classic && !demoBuild && (
        <div className="mb-2 flex items-center justify-end gap-2 px-2 sm:px-3">
          <Button
            size="sm"
            variant={searchFilter?.favorites === 1 ? "select" : "default"}
            className="gap-2"
            aria-pressed={searchFilter?.favorites === 1}
            onClick={() =>
              onUpdateFilter({
                ...searchFilter,
                favorites: searchFilter?.favorites === 1 ? undefined : 1,
              })
            }
          >
            <LuStar className="size-4" />
            {t("classic.favorites.filter")}
          </Button>
          {isAdmin && (
            <Popover>
              <PopoverTrigger asChild>
                <Button
                  size="icon"
                  className="size-9"
                  aria-label={t("menu.settings", { ns: "common" })}
                >
                  <LuSettings className="size-4" />
                </Button>
              </PopoverTrigger>
              <PopoverContent align="end">
                <FilterSwitch
                  label={t("classic.favorites.showButton")}
                  disabled={!favoriteSettingLoaded}
                  isChecked={showFavoriteButton ?? true}
                  onCheckedChange={setShowFavoriteButton}
                />
              </PopoverContent>
            </Popover>
          )}
        </div>
      )}

      <div
        ref={contentRef}
        className="no-scrollbar flex flex-1 flex-wrap content-start gap-2 overflow-y-auto"
      >
        {uniqueResults?.length == 0 && !isLoading && (
          <div className="absolute left-1/2 top-1/2 flex -translate-x-1/2 -translate-y-1/2 flex-col items-center justify-center text-center">
            <LuSearchX className="size-16" />
            {t("noTrackedObjects")}
          </div>
        )}

        {((isLoading && uniqueResults?.length == 0) || // show on initial load
          (isValidating && !isLoading)) && // or revalidation
          (searchTerm || // or change of filter/search term
            (searchFilter && Object.keys(searchFilter).length !== 0)) && (
            <ActivityIndicator className="absolute left-1/2 top-1/2 z-50 -translate-x-1/2 -translate-y-1/2 rounded-2xl bg-background/80 p-3 dark:bg-background/50" />
          )}

        {uniqueResults && (
          <div
            className={
              classic
                ? "grid w-full min-w-0 grid-cols-1 gap-2 px-2 sm:px-3"
                : gridClassName
            }
          >
            {uniqueResults &&
              uniqueResults.map((value, index) => {
                const selected = selectedObjects.includes(value.id);
                const expanded = expandedId === value.id;
                const openClassicEvent = () => {
                  setExpandedId(expanded ? undefined : value.id);
                };

                const score =
                  value.data.score ?? value.data.top_score ?? value.top_score;
                const objectDetail =
                  value.sub_label ?? value.data.recognized_license_plate;
                const actionProps = {
                  searchResult: value,
                  findSimilar: () => {
                    if (config?.semantic_search.enabled) {
                      setSimilaritySearch(value);
                    }
                  },
                  refreshResults: refresh,
                  showTrackingDetails: () =>
                    onSelectSearch(value, false, "tracking_details"),
                  addTrigger: () => {
                    if (
                      config?.semantic_search.enabled &&
                      value.data.type === "object"
                    ) {
                      navigate(
                        `/settings?page=triggers&camera=${value.camera}&event_id=${value.id}`,
                      );
                    }
                  },
                };

                return (
                  <Fragment key={value.id}>
                    <div
                      ref={(item) => {
                        itemRefs.current[index] = item;
                      }}
                      data-start={value.start_time}
                      className={cn(
                        "relative flex flex-col rounded-lg",
                        classic &&
                          "flex-row items-center gap-2 border border-secondary-highlight bg-background_alt p-2 shadow-sm sm:gap-4",
                      )}
                    >
                      <div
                        className={cn(
                          "relative aspect-square w-full overflow-hidden rounded-lg",
                          classic && "aspect-video w-1/2 shrink-0 sm:w-56",
                        )}
                      >
                        <SearchThumbnail
                          searchResult={value}
                          showObjectBadge={!classic}
                          onClick={(
                            value: SearchResult,
                            ctrl: boolean,
                            detail: boolean,
                          ) => {
                            if (detail && selectedObjects.length == 0) {
                              if (classic) {
                                openClassicEvent();
                              } else {
                                setSelectedId(value.id);
                              }
                            } else {
                              onSelectSearch(
                                value,
                                ctrl || selectedObjects.length > 0,
                              );
                            }
                          }}
                        />
                        {(searchTerm ||
                          searchFilter?.search_type?.includes(
                            "similarity",
                          )) && (
                          <div
                            className={cn(
                              "absolute right-2 top-2 z-40",
                              classic && "bottom-2 top-auto",
                            )}
                          >
                            <Tooltip>
                              <TooltipTrigger>
                                <Chip
                                  className={`flex select-none items-center justify-between space-x-1 bg-gray-500 bg-gradient-to-br from-gray-400 to-gray-500 text-xs text-white smart-capitalize`}
                                >
                                  {value.search_source == "thumbnail" ? (
                                    <LuImage className="size-3" />
                                  ) : (
                                    <LuText className="size-3" />
                                  )}
                                </Chip>
                              </TooltipTrigger>
                              <TooltipPortal>
                                <TooltipContent>
                                  <Trans
                                    ns="views/explore"
                                    values={{
                                      type: t(
                                        "filter.searchType." +
                                          value.search_source,
                                        { ns: "views/search" },
                                      ),
                                      confidence: zScoreToConfidence(
                                        value.search_distance,
                                      ),
                                    }}
                                  >
                                    searchResult.tooltip
                                  </Trans>
                                </TooltipContent>
                              </TooltipPortal>
                            </Tooltip>
                          </div>
                        )}
                        {classic &&
                          isAdmin &&
                          !demoBuild &&
                          showFavoriteButton && (
                            <EventFavoriteButton
                              event={value}
                              disabled={!favoriteSettingLoaded}
                              refresh={refresh}
                            />
                          )}
                        {!classic && (
                          <div className="absolute bottom-0 left-0 right-0 z-30 bg-gradient-to-t from-black/70 to-transparent p-2">
                            <SearchThumbnailFooter
                              {...actionProps}
                              columns={columns}
                            />
                          </div>
                        )}
                      </div>
                      {classic && (
                        <div className="flex min-w-0 flex-1 flex-col items-start gap-1 sm:flex-row sm:items-center sm:gap-2">
                          <button
                            type="button"
                            data-testid="classic-event-details"
                            className="w-full min-w-0 rounded text-left focus-visible:outline focus-visible:outline-2 focus-visible:outline-ring sm:flex-1"
                            aria-expanded={expanded}
                            onClick={openClassicEvent}
                          >
                            <span className="flex items-center gap-2">
                              <span className="truncate font-semibold smart-capitalize">
                                {t(value.label, {
                                  ns: "objects",
                                  defaultValue: value.label,
                                })}
                              </span>
                              {Number.isFinite(score) && (
                                <span className="shrink-0 text-xs text-muted-foreground">
                                  {Math.floor(score * 100)}%
                                </span>
                              )}
                            </span>
                            <span className="block truncate text-sm">
                              {value.camera.replaceAll("_", " ")}
                            </span>
                            {objectDetail && (
                              <span className="block truncate text-xs text-muted-foreground sm:text-sm">
                                {objectDetail}
                              </span>
                            )}
                            <time
                              className="block text-xs text-muted-foreground sm:text-sm"
                              dateTime={new Date(
                                value.start_time * 1000,
                              ).toISOString()}
                            >
                              {formatUnixTimestampToDateTime(
                                value.start_time,
                                config?.ui,
                              )}
                            </time>
                            <TimeAgo
                              className="block text-xs text-muted-foreground sm:text-sm"
                              time={value.start_time * 1000}
                              dense
                            />
                            {!!value.zones?.length && (
                              <span className="block truncate text-sm">
                                {value.zones.join(", ").replaceAll("_", " ")}
                              </span>
                            )}
                            <span className="block text-xs text-muted-foreground sm:text-sm">
                              {value.end_time == null
                                ? t("classic.inProgress")
                                : formatSecondsToDuration(
                                    Math.max(
                                      1,
                                      Math.round(
                                        value.end_time - value.start_time,
                                      ),
                                    ),
                                  )}
                            </span>
                          </button>
                          <div className="flex items-center gap-2 self-end sm:self-auto">
                            {value.has_clip && (
                              <Button
                                type="button"
                                size="icon"
                                className="shrink-0 rounded-full"
                                disabled={!classicTabLoaded}
                                aria-expanded={expanded}
                                aria-label={t(
                                  expanded && classicTab === "clip"
                                    ? "button.close"
                                    : "button.play",
                                  { ns: "common" },
                                )}
                                onClick={() => {
                                  if (expanded && classicTab === "clip") {
                                    setExpandedId(undefined);
                                  } else {
                                    setClassicTab("clip");
                                    setExpandedId(value.id);
                                  }
                                }}
                              >
                                {expanded && classicTab === "clip" ? (
                                  <LuX className="size-4" />
                                ) : (
                                  <LuPlay className="size-4" />
                                )}
                              </Button>
                            )}
                            <SearchResultActions
                              {...actionProps}
                              onThumbnail={false}
                            />
                          </div>
                        </div>
                      )}
                      <div
                        className={`review-item-ring pointer-events-none absolute inset-0 z-30 size-full rounded-lg outline outline-[3px] -outline-offset-[2.8px] ${selected ? `shadow-selected outline-selected` : "outline-transparent duration-500"}`}
                      />
                    </div>
                    {classic && expanded && (
                      <div ref={revealEvent}>
                        <Suspense fallback={<ActivityIndicator />}>
                          {classicTabLoaded ? (
                            <ClassicEventDetails
                              event={value}
                              preferredTab={classicTab ?? "clip"}
                              onTabChange={setClassicTab}
                            />
                          ) : (
                            <ActivityIndicator />
                          )}
                        </Suspense>
                      </div>
                    )}
                  </Fragment>
                );
              })}
          </div>
        )}
        {uniqueResults && uniqueResults.length > 0 && (
          <>
            <div ref={observerTarget} className="h-10 w-full" />
            <div className="flex h-12 w-full justify-center">
              {hasMore && isLoading && <ActivityIndicator />}
            </div>
          </>
        )}
      </div>
      {searchFilter &&
        Object.keys(searchFilter).length === 0 &&
        !searchTerm &&
        defaultView == "summary" && (
          <div className="scrollbar-container flex size-full flex-col overflow-y-auto">
            <ExploreView
              setSearchDetail={(item) => setSelectedId(item?.id)}
              setSimilaritySearch={setSimilaritySearch}
              onSelectSearch={onSelectSearch}
            />
          </div>
        )}
    </div>
  );
}

function EventFavoriteButton({
  event,
  disabled,
  refresh,
}: {
  event: SearchResult;
  disabled: boolean;
  refresh: () => Promise<unknown>;
}) {
  const { t } = useTranslation("views/explore");
  const [saving, setSaving] = useState(false);
  const favorite = event.retain_indefinitely ?? false;

  async function toggleFavorite() {
    setSaving(true);
    try {
      await axios.request({
        method: favorite ? "delete" : "post",
        url: `events/${event.id}/retain`,
      });
      await refresh();
    } catch {
      toast.error(t("classic.favorites.updateFailed"));
    } finally {
      setSaving(false);
    }
  }

  return (
    <Button
      type="button"
      size="icon"
      variant="ghost"
      className="absolute right-1 top-1 z-40 rounded-full bg-black/65 text-white hover:bg-black/80 hover:text-white"
      disabled={disabled || saving}
      aria-label={t(
        favorite ? "classic.favorites.remove" : "classic.favorites.add",
      )}
      aria-pressed={favorite}
      onClick={toggleFavorite}
    >
      <LuStar
        className={cn("size-5", favorite && "fill-yellow-300 text-yellow-300")}
      />
    </Button>
  );
}
