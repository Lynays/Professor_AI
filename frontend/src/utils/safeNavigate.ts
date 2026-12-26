import { useCallback, useContext } from "react";
import { UNSAFE_LocationContext, UNSAFE_NavigationContext } from "react-router-dom";

/**
 * Safely navigate when rendered inside a Router, and degrade to a no-op
 * when components like Sidebar / LectureItem are rendered standalone in tests.
 */
export function useOptionalNavigate(): (to: string) => void {
  const navContext = useContext(UNSAFE_NavigationContext);
  return useCallback(
    (to: string) => {
      if (navContext?.navigator) {
        navContext.navigator.push(to);
      }
    },
    [navContext],
  );
}

/**
 * Safely read current pathname when inside a Router; returns "" standalone.
 */
export function useOptionalPathname(): string {
  const locationContext = useContext(UNSAFE_LocationContext);
  return locationContext?.location?.pathname ?? "";
}
