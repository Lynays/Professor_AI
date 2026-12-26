import { useCallback, useMemo, useState } from "react";
import { Outlet } from "react-router-dom";
import Sidebar from "../components/sidebar/Sidebar";
import { AppShellContext } from "./appShellContext";

export default function MainLayout() {
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const [zen, setZen] = useState(false);

  const openMobileNav = useCallback(() => setMobileNavOpen(true), []);
  const closeMobileNav = useCallback(() => setMobileNavOpen(false), []);

  const value = useMemo(
    () => ({
      insideShell: true,
      mobileNavOpen,
      openMobileNav,
      closeMobileNav,
      zen,
      setZen,
    }),
    [mobileNavOpen, openMobileNav, closeMobileNav, zen],
  );

  return (
    <AppShellContext.Provider value={value}>
      <div className={`appShell${zen ? " isZen" : ""}`}>
        <div
          className={`mobileDrawerScrim${mobileNavOpen ? " isOpen" : ""}`}
          onClick={closeMobileNav}
          aria-hidden="true"
        />
        <Sidebar mobileOpen={mobileNavOpen} onMobileClose={closeMobileNav} />
        <div className="appShellContent">
          <Outlet />
        </div>
      </div>
    </AppShellContext.Provider>
  );
}
