import { baseUrl } from "@/api/baseUrl";
import useSWR from "swr";

export type GuestLiveCamera = {
  name: string;
  width: number;
  height: number;
};

async function fetchGuestLiveCameras(url: string): Promise<GuestLiveCamera[]> {
  const response = await fetch(url);
  if (!response.ok) {
    throw new Error(String(response.status));
  }
  return response.json();
}

export function useGuestLiveCameras() {
  return useSWR(`${baseUrl}api/guest/cameras`, fetchGuestLiveCameras, {
    shouldRetryOnError: false,
  });
}
