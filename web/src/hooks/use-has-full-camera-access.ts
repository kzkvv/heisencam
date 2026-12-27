import { useContext } from "react";
import { AuthContext } from "@/context/auth-context";

// The filtered camera list alone cannot establish access to Birdseye.
export function useHasFullCameraAccess() {
  const { auth } = useContext(AuthContext);
  return auth.fullCameraAccess;
}
