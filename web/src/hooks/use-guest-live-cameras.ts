import { baseUrl } from "@/api/baseUrl";
import useSWR from "swr";
import { z } from "zod";

const guestCameras = z.array(
  z.object({
    name: z.string().regex(/^[a-zA-Z0-9_-]+$/),
    width: z.number().int().positive(),
    height: z.number().int().positive(),
  }),
);

export type GuestLiveCamera = z.infer<typeof guestCameras>[number];

async function fetchGuestLiveCameras(url: string): Promise<GuestLiveCamera[]> {
  const response = await fetch(url);
  if (!response.ok) {
    throw new Error(String(response.status));
  }
  return guestCameras.parse(await response.json());
}

export function useGuestLiveCameras() {
  return useSWR(`${baseUrl}api/guest/cameras`, fetchGuestLiveCameras, {
    shouldRetryOnError: false,
  });
}
