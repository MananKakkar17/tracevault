import { Lock, LogOut, Search } from "lucide-react";
import { Suspense, useEffect, useState } from "react";
import { motion } from "motion/react";
import { Link, Navigate, NavLink, Outlet, useLocation } from "react-router";

import { departmentName } from "../lib/format";
import { allowed, FEATURES } from "../lib/nav";
import { useMe, useSignOut } from "../lib/session";
import { CommandPalette } from "./CommandPalette";
import { ChoosePassword } from "../pages/ChoosePassword";
import { Logo } from "./Logo";
import { Notice } from "./Notice";
import { ServerStatus } from "./ServerStatus";

/** The signed-in frame: menu on the side, work area beside it. */
export function AppShell() {
  const { data: me, isPending, error } = useMe();
  const signOut = useSignOut();
  const location = useLocation();
  const [searching, setSearching] = useState(false);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setSearching(true);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  if (isPending) return <p className="p-10 text-muted">Checking your session</p>;
  if (error) {
    return (
      <div className="mx-auto max-w-md p-10">
        <Notice>{error.message}</Notice>
      </div>
    );
  }
  if (!me) return <Navigate to="/signin" replace state={{ from: location.pathname }} />;

  if (me.must_change_password) return <ChoosePassword name={me.display_name} />;

  return (
    <div className="flex min-h-svh flex-col lg:flex-row">
      {/* One set of controls: a compact header on phones, a side bar on wide screens. */}
      <aside className="on-dark grid shrink-0 grid-cols-[1fr_auto_auto] items-center gap-3 bg-ink p-3 text-paper lg:sticky lg:top-0 lg:flex lg:h-svh lg:w-64 lg:flex-col lg:items-stretch lg:gap-4 lg:p-4">
        <Link to="/" className="px-1 lg:px-3 lg:py-1">
          <Logo />
        </Link>
        <button
          type="button"
          onClick={() => setSearching(true)}
          aria-label="Search"
          className="flex items-center gap-2.5 rounded-lg border border-white/15 p-2 text-sm text-paper/70 hover:border-white/40 lg:px-3"
        >
          <Search aria-hidden className="size-4" />
          <span className="hidden lg:inline">Search</span>
          <kbd className="ml-auto hidden text-xs lg:inline">Ctrl K</kbd>
        </button>

        <nav aria-label="Main" className="col-span-3 row-start-2">
          <ul className="grid grid-cols-2 gap-1 min-[22.5rem]:grid-cols-3 lg:flex lg:flex-col">
            {FEATURES.map((feature) => {
              const locked = !allowed(me.role, feature);
              return (
                <li key={feature.path}>
                  <NavLink
                    to={feature.path}
                    className={({ isActive }) =>
                      `relative isolate flex items-center justify-center gap-1.5 rounded-lg px-2 py-2 text-xs font-medium whitespace-nowrap transition-colors lg:justify-start lg:gap-3 lg:px-3 lg:py-2.5 lg:text-sm ${
                        isActive ? "text-white" : "text-paper/80 hover:bg-ink-soft"
                      }`
                    }
                  >
                    {({ isActive }) => (
                      <>
                        {isActive && (
                          <motion.span
                            layoutId="menu-marker"
                            aria-hidden
                            className="absolute inset-0 -z-10 rounded-lg bg-crimson"
                            transition={{ type: "spring", stiffness: 520, damping: 42 }}
                          />
                        )}
                        <feature.icon aria-hidden className="hidden size-4 min-[30rem]:block lg:size-4.5" />
                        {feature.label}
                        {locked ? (
                          <Lock aria-label="Locked for your role" className="size-3 opacity-70 lg:ml-auto lg:size-3.5" />
                        ) : (
                          feature.phase && <span className="ml-auto hidden text-xs opacity-75 lg:inline">Soon</span>
                        )}
                      </>
                    )}
                  </NavLink>
                </li>
              );
            })}
          </ul>
        </nav>

        <div className="col-start-3 row-start-1 lg:mt-auto lg:space-y-3 lg:border-t lg:border-white/10 lg:pt-4">
          <div className="flex items-center justify-between gap-3 lg:px-3">
            <Link to="/account" title="Your account and password" className="hidden rounded-lg sm:block">
              <p className="text-sm font-semibold">{me.display_name}</p>
              <p className="text-xs text-paper/75 capitalize">
                {me.role}, {departmentName(me.department)}
              </p>
            </Link>
            <button
              type="button"
              onClick={() => signOut.mutate()}
              aria-label="Sign out"
              title="Sign out"
              className="rounded-lg p-2 hover:bg-ink-soft"
            >
              <LogOut aria-hidden className="size-4.5" />
            </button>
          </div>
          <div className="hidden px-3 text-paper/75 lg:block">
            <ServerStatus />
          </div>
        </div>
      </aside>

      <main className="flex min-w-0 flex-1 flex-col">
        <Suspense fallback={<p className="p-10 text-muted">Loading</p>}>
          <Outlet />
        </Suspense>
      </main>

      {searching && <CommandPalette role={me.role} onClose={() => setSearching(false)} />}
    </div>
  );
}
