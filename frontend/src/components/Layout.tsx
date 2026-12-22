import { useEffect, useRef, useState } from "react";
import { NavLink, Outlet, useLocation } from "react-router-dom";
import { api } from "@/api/client";
import { usePolling } from "@/hooks/usePolling";
import { cn } from "@/lib/format";

interface NavItem {
  to: string;
  label: string;
  end?: boolean;
}

const NAV_ITEMS: NavItem[] = [
  { to: "/", label: "Overview", end: true },
  { to: "/twin", label: "Twin" },
  { to: "/analysis", label: "Analysis" },
  { to: "/explainability", label: "Explain AI" },
  { to: "/operations", label: "Operations" },
];

const UTILITY_LINKS: NavItem[] = [
  { to: "/simulation", label: "Simulation" },
  { to: "/twin", label: "3D twin" },
  { to: "/analysis", label: "Signal path" },
];

function UtcClock() {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const timer = window.setInterval(() => setNow(new Date()), 1000);
    return () => window.clearInterval(timer);
  }, []);
  const formatted = new Intl.DateTimeFormat("en-GB", {
    timeZone: "UTC",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  }).format(now);
  return (
    <div className="flex items-center gap-2 text-[10px] tracking-[0.08em] text-slate-500">
      <span className="h-1 w-1 bg-emerald-400" />
      <span aria-label="Current UTC time">[{formatted} UTC]</span>
    </div>
  );
}

function Brand() {
  return (
    <div className="leading-none">
      <div className="text-[16px] font-bold tracking-[0.18em] text-slate-100">TWINOPS</div>
      <div className="mt-1 text-[8px] uppercase tracking-[0.2em] text-slate-500">
        [ myCobot signal path ]
      </div>
    </div>
  );
}

export default function Layout() {
  const location = useLocation();
  const mobileNavRef = useRef<HTMLElement>(null);
  const { data: robots } = usePolling(() => api.robots(), 15000);
  const hasExternalData = robots?.items.some(
    (robot) => robot.data_source === "external" && !robot.simulated,
  );

  useEffect(() => {
    const activeItem = mobileNavRef.current?.querySelector<HTMLElement>('[aria-current="page"]');
    activeItem?.scrollIntoView({ block: "nearest", inline: "nearest" });
  }, [location.pathname]);

  return (
    <div className="min-h-screen bg-surface-950">
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-50 focus:border focus:border-slate-100 focus:bg-surface-950 focus:px-3 focus:py-2 focus:text-[12px] focus:text-slate-100"
      >
        Skip to content
      </a>

      <header className="sticky top-0 z-40 border-b border-slate-700 bg-surface-950/95 backdrop-blur-sm">
        <div className="mx-auto flex h-14 max-w-[1180px] items-center gap-6 px-5 sm:px-8 lg:px-10">
          <NavLink to="/" aria-label="TwinOps home" className="shrink-0">
            <Brand />
          </NavLink>

          <nav className="hidden flex-1 items-center gap-1 lg:flex" aria-label="Primary navigation">
            {NAV_ITEMS.map((item) => (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.end}
                className={({ isActive }) =>
                  cn(
                    "-mb-px border-b-2 px-3 py-5 text-[10px] font-medium uppercase tracking-[0.14em] transition-colors",
                    isActive
                      ? "border-slate-100 text-slate-100"
                      : "border-transparent text-slate-500 hover:text-slate-200",
                  )
                }
              >
                {item.label}
              </NavLink>
            ))}
          </nav>

          <div className="ml-auto flex shrink-0 items-center gap-3">
            <span className="hidden items-center gap-1.5 border border-slate-700 px-2 py-1 text-[9px] uppercase tracking-[0.12em] text-slate-500 sm:inline-flex">
              <span
                className={cn(
                  "h-1 w-1",
                  hasExternalData ? "bg-emerald-400" : "bg-cyan-400",
                )}
              />
              {hasExternalData ? "External data" : "Mock data"}
            </span>
            <UtcClock />
          </div>
        </div>

        <nav
          ref={mobileNavRef}
          className="nav-scroll flex gap-1 overflow-x-auto border-t border-slate-800 px-4 lg:hidden"
          aria-label="Primary navigation"
        >
          {NAV_ITEMS.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.end}
              className={({ isActive }) =>
                cn(
                  "shrink-0 border-b-2 px-3 py-2.5 text-[10px] font-medium uppercase tracking-[0.12em] transition-colors",
                  isActive
                    ? "border-slate-100 text-slate-100"
                    : "border-transparent text-slate-500 hover:text-slate-200",
                )
              }
            >
              {item.label}
            </NavLink>
          ))}
        </nav>
      </header>

      <main
        id="main-content"
        className="mx-auto w-full max-w-[1180px] px-5 py-8 sm:px-8 lg:px-10 lg:py-10"
      >
        <Outlet />
      </main>

      <footer className="border-t border-slate-700">
        <div className="mx-auto flex w-full max-w-[1180px] flex-col gap-3 px-5 py-6 text-[10px] text-slate-500 sm:flex-row sm:items-center sm:justify-between sm:px-8 lg:px-10">
          <span>TwinOps · myCobot 280 Pi prototype · all times UTC</span>
          <nav className="flex flex-wrap gap-x-4 gap-y-1" aria-label="Utility navigation">
            {UTILITY_LINKS.map((item) => (
              <NavLink key={`${item.to}-${item.label}`} to={item.to} className="hover:text-slate-200">
                [{item.label}]
              </NavLink>
            ))}
          </nav>
          <span>Prototype · not safety-certified</span>
        </div>
      </footer>
    </div>
  );
}
