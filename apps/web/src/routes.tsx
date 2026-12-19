import { lazy, Suspense } from "react";
import type { RouteObject } from "react-router";

import { AppShell } from "./components/AppShell";
import { FEATURES } from "./lib/nav";
import Ask from "./pages/Ask";
import { Crashed, NotFound } from "./pages/Problem";
import SignIn from "./pages/SignIn";
import { Upcoming } from "./pages/Upcoming";

// Loaded only when visited, so signing in stays light.
const Landing = lazy(() => import("./pages/Landing"));
const Documents = lazy(() => import("./pages/Documents"));
const Audit = lazy(() => import("./pages/Audit"));
const Admin = lazy(() => import("./pages/Admin"));
const Lens = lazy(() => import("./pages/Lens"));
const Evals = lazy(() => import("./pages/Evals"));
const Account = lazy(() => import("./pages/Account"));

export const routes: RouteObject[] = [
  {
    errorElement: <Crashed />,
    children: [
      {
        path: "/",
        element: (
          <Suspense fallback={<div className="min-h-svh bg-ink" />}>
            <Landing />
          </Suspense>
        ),
      },
      { path: "/signin", element: <SignIn /> },
      {
        element: <AppShell />,
        children: [
          { path: "/ask", element: <Ask /> },
          { path: "/documents", element: <Documents /> },
          { path: "/documents/:docId", element: <Documents /> },
          { path: "/audit", element: <Audit /> },
          { path: "/admin", element: <Admin /> },
          { path: "/role-lens", element: <Lens /> },
          { path: "/evals", element: <Evals /> },
          { path: "/account", element: <Account /> },
          ...FEATURES.filter((f) => f.phase).map((feature) => ({
            path: feature.path,
            element: <Upcoming feature={feature} />,
          })),
          { path: "*", element: <NotFound /> },
        ],
      },
    ],
  },
];
