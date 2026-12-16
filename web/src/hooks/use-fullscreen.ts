import { RefObject, useCallback, useEffect, useMemo, useState } from "react";
import nosleep from "nosleep.js";

const NoSleep = new nosleep();

function getFullscreenElement(): HTMLElement | null {
  return (
    document.fullscreenElement ||
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    (document as any).webkitFullscreenElement ||
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    (document as any).mozFullScreenElement ||
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    (document as any).msFullscreenElement
  );
}

function exitFullscreen(): Promise<void> | null {
  if (document.exitFullscreen) return document.exitFullscreen();
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  if ((document as any).msExitFullscreen)
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    return (document as any).msExitFullscreen();
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  if ((document as any).webkitExitFullscreen)
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    return (document as any).webkitExitFullscreen();
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  if ((document as any).mozCancelFullScreen)
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    return (document as any).mozCancelFullScreen();
  return null;
}

function enterFullScreen(element: HTMLElement): Promise<void> | null {
  if (element.requestFullscreen) return element.requestFullscreen();
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  if ((element as any).msRequestFullscreen)
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    return (element as any).msRequestFullscreen();
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  if ((element as any).webkitEnterFullscreen)
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    return (element as any).webkitEnterFullscreen();
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  if ((element as any).webkitRequestFullscreen)
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    return (element as any).webkitRequestFullscreen();
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  if ((element as any).mozRequestFullscreen)
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    return (element as any).mozRequestFullscreen();
  return null;
}

const prefixes = ["", "webkit", "moz", "ms"];

export function useFullscreen<T extends HTMLElement = HTMLElement>(
  elementRef: RefObject<T | null>,
  { enabled = true, fallback = false } = {},
) {
  const [fullscreen, setFullscreen] = useState<boolean>(false);
  const [error, setError] = useState<Error | null>(null);

  const handleFullscreenChange = useCallback(() => {
    setFullscreen(
      elementRef.current !== null &&
        elementRef.current === getFullscreenElement(),
    );
  }, [elementRef]);

  const handleFullscreenError = useCallback(
    (event: Event) => {
      if (event.target !== elementRef.current) return;
      setFullscreen(false);
      setError(
        new Error(
          `Error attempting full-screen mode: ${event} (${event.target})`,
        ),
      );
    },
    [elementRef],
  );

  const supportsFullScreen = useMemo(() => {
    const legacyDocument = document as Document & {
      msFullscreenEnabled?: boolean;
      mozFullScreenEnabled?: boolean;
      webkitFullscreenEnabled?: boolean;
    };
    return Boolean(
      document.fullscreenEnabled ||
        legacyDocument.webkitFullscreenEnabled ||
        legacyDocument.mozFullScreenEnabled ||
        legacyDocument.msFullscreenEnabled,
    );
  }, []);

  const toggleFullscreen = useCallback(async () => {
    if (!enabled || !elementRef.current) return;
    if (!supportsFullScreen) {
      if (fallback) setFullscreen((value) => !value);
      return;
    }

    try {
      if (!getFullscreenElement()) {
        NoSleep.enable();
        await enterFullScreen(elementRef.current);
      } else {
        await exitFullscreen();
        NoSleep.disable();
      }
      setError(null);
    } catch (err) {
      setError(err as Error);
    }
  }, [elementRef, enabled, fallback, supportsFullScreen]);

  const clearError = useCallback(() => {
    setError(null);
  }, []);

  useEffect(() => {
    if (!enabled) return;
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.code === "F11") {
        toggleFullscreen();
      }
      if (event.key === "Escape" && fallback && !supportsFullScreen) {
        setFullscreen(false);
      }
    };

    document.addEventListener("keydown", handleKeyDown);

    return () => {
      document.removeEventListener("keydown", handleKeyDown);
    };
  }, [enabled, fallback, supportsFullScreen, toggleFullscreen]);

  useEffect(() => {
    if (!enabled || !supportsFullScreen) return;
    prefixes.forEach((prefix) => {
      document.addEventListener(
        `${prefix}fullscreenchange`,
        handleFullscreenChange,
      );
      document.addEventListener(
        `${prefix}fullscreenerror`,
        handleFullscreenError,
      );
    });
    return () => {
      prefixes.forEach((prefix) => {
        document.removeEventListener(
          `${prefix}fullscreenchange`,
          handleFullscreenChange,
        );
        document.removeEventListener(
          `${prefix}fullscreenerror`,
          handleFullscreenError,
        );
      });
    };
  }, [
    enabled,
    supportsFullScreen,
    handleFullscreenChange,
    handleFullscreenError,
  ]);

  return {
    fullscreen,
    toggleFullscreen,
    supportsFullScreen,
    error,
    clearError,
  };
}
