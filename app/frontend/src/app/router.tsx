import { lazy, Suspense, useEffect, type ComponentType } from "react";
import { createBrowserRouter, Link, Navigate, useRouteError } from "react-router-dom";
import { AppShell } from "./AppShell";
import { NotFoundPage } from "./NotFoundPage";
import { Button } from "../components/ui/Button";
import { ErrorNotice } from "../components/ui/ErrorNotice";
import { isStaleChunkError, reloadForStaleBuild } from "../lib/staleBuild";

function RouteLoading() {
  return (
    <p className="py-6 text-sm text-ink-2" role="status">
      正在加载页面…
    </p>
  );
}

function lazyPage(load: () => Promise<{ default: ComponentType }>) {
  const Page = lazy(() =>
    load().catch((error: unknown) => {
      // After a rebuild the tab still points at the previous chunk names.
      // Reload once to pick up the new dist instead of showing a dead page.
      if (isStaleChunkError(error) && reloadForStaleBuild()) {
        return new Promise<never>(() => {});
      }
      throw error;
    }),
  );
  return (
    <Suspense fallback={<RouteLoading />}>
      <Page />
    </Suspense>
  );
}

function RouteError() {
  const error = useRouteError();
  // Fallback for lazy imports outside lazyPage and for paths where Vite does
  // not emit vite:preloadError; the guard keeps this from looping.
  useEffect(() => {
    if (isStaleChunkError(error)) reloadForStaleBuild();
  }, [error]);

  return (
    <main className="mx-auto max-w-xl space-y-4 px-4 py-6">
      <ErrorNotice
        title="页面无法打开"
        message="请重新加载，或返回任务工作台继续操作。"
        onRetry={() => window.location.reload()}
      />
      <Button asChild>
        <Link to="/workbench">返回任务工作台</Link>
      </Button>
    </main>
  );
}

export const router = createBrowserRouter([
  {
    path: "/login",
    element: lazyPage(() =>
      import("../features/auth/LoginPage").then(({ LoginPage }) => ({
        default: LoginPage,
      })),
    ),
    ErrorBoundary: RouteError,
  },
  {
    path: "/",
    element: <AppShell />,
    ErrorBoundary: RouteError,
    children: [
      { index: true, element: <Navigate to="/workbench" replace /> },
      {
        path: "workbench",
        element: lazyPage(() =>
          import("../features/workbench/WorkbenchPage").then(({ WorkbenchPage }) => ({
            default: WorkbenchPage,
          })),
        ),
      },
      {
        path: "workbench/tasks/:nodeId",
        element: lazyPage(() =>
          import("../features/workbench/WorkbenchTaskDetailPage").then(
            ({ WorkbenchTaskDetailPage }) => ({
              default: WorkbenchTaskDetailPage,
            }),
          ),
        ),
      },
      {
        path: "tasks/:nodeId/manual/:draftId",
        element: lazyPage(() =>
          import("../features/manual/ManualEditorPage").then(
            ({ ManualEditorPage }) => ({
              default: ManualEditorPage,
            }),
          ),
        ),
      },
      {
        path: "tasks",
        element: lazyPage(() =>
          import("../features/tasks/TasksPage").then(({ TasksPage }) => ({
            default: TasksPage,
          })),
        ),
      },
      {
        path: "tasks/:taskId",
        element: lazyPage(() =>
          import("../features/tasks/TaskDetailPage").then(({ TaskDetailPage }) => ({
            default: TaskDetailPage,
          })),
        ),
      },
      {
        path: "builds",
        element: lazyPage(() =>
          import("../features/builds/BuildsPage").then(({ BuildsPage }) => ({
            default: BuildsPage,
          })),
        ),
      },
      {
        path: "builds/:buildId",
        element: lazyPage(() =>
          import("../features/builds/BuildDetailPage").then(({ BuildDetailPage }) => ({
            default: BuildDetailPage,
          })),
        ),
      },
      {
        path: "models",
        element: lazyPage(() =>
          import("../features/builds/ModelSettingsPage").then(
            ({ ModelSettingsPage }) => ({
              default: ModelSettingsPage,
            }),
          ),
        ),
      },
      {
        path: "models/subscriptions",
        element: lazyPage(() =>
          import("../features/builds/SubscriptionUsagePage").then(
            ({ SubscriptionUsagePage }) => ({
              default: SubscriptionUsagePage,
            }),
          ),
        ),
      },
      {
        path: "proxies",
        element: lazyPage(() =>
          import("../features/proxies/ProxiesPage").then(({ ProxiesPage }) => ({
            default: ProxiesPage,
          })),
        ),
      },
      {
        path: "tools/codec",
        element: lazyPage(() =>
          import("../features/codec/CodecBenchPage").then(({ CodecBenchPage }) => ({
            default: CodecBenchPage,
          })),
        ),
      },
      {
        path: "monitor",
        element: lazyPage(() =>
          import("../features/monitor/MonitorPage").then(({ MonitorPage }) => ({
            default: MonitorPage,
          })),
        ),
      },
      {
        path: "settings",
        element: lazyPage(() =>
          import("../features/settings/SettingsLayout").then(({ SettingsLayout }) => ({
            default: SettingsLayout,
          })),
        ),
        children: [
          {
            index: true,
            element: lazyPage(() =>
              import("../features/settings/SettingsOverviewPage").then(
                ({ SettingsOverviewPage }) => ({
                  default: SettingsOverviewPage,
                }),
              ),
            ),
          },
          {
            path: "access",
            element: lazyPage(() =>
              import("../features/settings/AccessSettingsPage").then(
                ({ AccessSettingsPage }) => ({
                  default: AccessSettingsPage,
                }),
              ),
            ),
          },
          {
            path: "runtime",
            element: lazyPage(() =>
              import("../features/settings/RuntimeSettingsPage").then(
                ({ RuntimeSettingsPage }) => ({
                  default: RuntimeSettingsPage,
                }),
              ),
            ),
          },
          {
            path: "collection",
            element: lazyPage(() =>
              import("../features/settings/CollectionSettingsPage").then(
                ({ CollectionSettingsPage }) => ({
                  default: CollectionSettingsPage,
                }),
              ),
            ),
          },
          {
            path: "display",
            element: lazyPage(() =>
              import("../features/settings/DisplaySettingsPage").then(
                ({ DisplaySettingsPage }) => ({
                  default: DisplaySettingsPage,
                }),
              ),
            ),
          },
          {
            path: "data",
            element: lazyPage(() =>
              import("../features/settings/DataSettingsPage").then(
                ({ DataSettingsPage }) => ({
                  default: DataSettingsPage,
                }),
              ),
            ),
          },
          { path: "*", element: <Navigate to="/settings" replace /> },
        ],
      },
      {
        path: "settings/trash",
        element: lazyPage(() =>
          import("../features/settings/TrashPage").then(({ TrashPage }) => ({
            default: TrashPage,
          })),
        ),
      },
      { path: "*", element: <NotFoundPage /> },
    ],
  },
]);
