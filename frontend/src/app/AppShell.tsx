import { useEffect, useRef, useState } from "react";
import { Link, NavLink, Outlet, useLocation } from "react-router";
import { Brand } from "../components/Brand";
import { Icon } from "../components/Icon";
import { tr } from "../i18n/tr";
import { registerBackHandler } from "../mobile/back-stack";
import { pageRoutes, roleHome, type Role } from "./routes";

export function AppShell({ role }: { role: Role }) {
  const location = useLocation();
  const [menu, setMenu] = useState({ locationKey: location.key, open: false });
  const menuButton = useRef<HTMLButtonElement>(null);

  const panel = useRef<HTMLDivElement>(null);

  // Reset only the disclosure on navigation, including browser history changes.
  if (menu.locationKey !== location.key) {
    setMenu({ locationKey: location.key, open: false });
  }
  const menuOpen = menu.locationKey === location.key && menu.open;

  function setMenuOpen(open: boolean) {
    setMenu({ locationKey: location.key, open });
  }

  useEffect(() => {
    // A same-page link also closes the menu. Do not leave focus in hidden navigation.
    // A page that already moved the focus to its own content keeps it.
    const main = document.querySelector("main");
    const focused = document.activeElement;
    if (focused !== main && main?.contains(focused)) return;
    document.querySelector<HTMLElement>("h1")?.focus({ preventScroll: true });
  }, [location.key]);

  useEffect(() => {
    const phone = window.matchMedia?.("(max-width: 760px)");
    if (!phone) return;
    function handleLayoutChange(event: MediaQueryListEvent) {
      if (!event.matches) return;
      if (panel.current?.contains(document.activeElement)) {
        menuButton.current?.focus();
      }
      setMenu((current) => ({ ...current, open: false }));
    }
    phone.addEventListener("change", handleLayoutChange);
    return () => phone.removeEventListener("change", handleLayoutChange);
  }, []);

  function closeMenu() {
    setMenuOpen(false);
    menuButton.current?.focus();
  }

  useEffect(() => {
    if (!menuOpen) return;
    return registerBackHandler(() => {
      setMenu({ locationKey: location.key, open: false });
      menuButton.current?.focus();
      return true;
    });
  }, [menuOpen, location.key]);

  return (
    <div
      className="app-shell min-h-[calc(100dvh-var(--inset-top))]"
      onKeyDown={(event) => {
        if (event.key === "Escape" && menuOpen) closeMenu();
      }}
    >
      <a className="skip-link" href="#main-content">
        {tr.skip}
      </a>
      <header className="sidebar">
        <div className="sidebar-top">
          <Link className="brand-link" to={roleHome[role]}>
            <Brand />
          </Link>
          <button
            ref={menuButton}
            className="icon-button menu-toggle"
            aria-label={menuOpen ? tr.closeMenu : tr.openMenu}
            aria-expanded={menuOpen}
            aria-controls="workspace-navigation"
            onClick={() => setMenuOpen(!menuOpen)}
          >
            <Icon name={menuOpen ? "close" : "menu"} />
          </button>
        </div>
        <div
          className={`navigation-panel ${menuOpen ? "is-open" : ""}`}
          ref={panel}
          id="workspace-navigation"
        >
          <p className="nav-caption">{tr.roles[role]}</p>
          <nav aria-label={tr.navigation[role]}>
            {pageRoutes
              .filter((route) => route.role === role)
              .map((route) => (
                <NavLink
                  key={route.path}
                  to={route.path}
                  className={({ isActive }) =>
                    `nav-link flex items-center gap-3 ${isActive ? "is-active" : ""}`
                  }
                >
                  <Icon name={route.icon} />
                  <span>{tr.pages[route.page].label}</span>
                </NavLink>
              ))}
            <NavLink
              to="/hesabim"
              className={({ isActive }) =>
                `nav-link flex items-center gap-3 ${isActive ? "is-active" : ""}`
              }
            >
              <Icon name="users" />
              <span>{tr.account.title}</span>
            </NavLink>
          </nav>
        </div>
      </header>
      <div className="workspace-body min-w-0">
        <main id="main-content" tabIndex={-1}>
          <Outlet />
        </main>
      </div>
    </div>
  );
}
