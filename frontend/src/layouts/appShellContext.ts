import { createContext, useContext } from "react";

export interface AppShellContextValue {
  insideShell: boolean;
  mobileNavOpen: boolean;
  openMobileNav: () => void;
  closeMobileNav: () => void;
  zen: boolean;
  setZen: (value: boolean) => void;
}

export const AppShellContext = createContext<AppShellContextValue>({
  insideShell: false,
  mobileNavOpen: false,
  openMobileNav: () => {},
  closeMobileNav: () => {},
  zen: false,
  setZen: () => {},
});

export function useAppShell() {
  return useContext(AppShellContext);
}
