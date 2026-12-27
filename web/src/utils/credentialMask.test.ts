import { describe, expect, it } from "vitest";
import {
  hasCredentials,
  isMaskedPath,
  maskCredentials,
} from "./credentialMask";

describe("camera credentials", () => {
  it.each([
    ["rtsp://first.last:pw@cam.test/live", "rtsp://*:*@cam.test/live"],
    ["rtsp://user%40domain:p@ss@cam.test/s", "rtsp://*:*@cam.test/s"],
    ["tapo://example@cam.test", "tapo://*:*@cam.test"],
    [
      "http://cam.test/snap?password=p&channel=1&user=u",
      "http://cam.test/snap?password=*&channel=1&user=*",
    ],
    [
      "nest:?client_id=1&client_secret=s&refresh_token=t",
      "nest:?client_id=1&client_secret=*&refresh_token=*",
    ],
    [
      "rtsp://cam.test/a,rtsp://user:p@cam.test/b",
      "rtsp://cam.test/a,rtsp://*:*@cam.test/b",
    ],
  ])("masks %s consistently with the API", (raw, expected) => {
    expect(hasCredentials(raw)).toBe(true);
    expect(isMaskedPath(raw)).toBe(false);
    expect(maskCredentials(raw)).toBe(expected);
    expect(isMaskedPath(expected)).toBe(true);
    expect(maskCredentials(expected)).toBe(expected);
  });

  it.each([
    "rtsp://cam.test/live?video=copy&audio=aac",
    "http://cam.test/snap?email=me@example.test&user_agent=client",
    "ffmpeg:front_door#video=copy",
  ])("keeps a regular source intact (%s)", (source) => {
    expect(maskCredentials(source)).toBe(source);
    expect(hasCredentials(source)).toBe(false);
  });
});
