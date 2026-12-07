import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { RouterProvider } from "react-router-dom";
import { router } from "./app/router";
import { clearStaleBuildGuardAfterBoot, reloadForStaleBuild } from "./lib/staleBuild";
import "./styles/index.css";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 15_000,
      retry: 1,
      refetchOnWindowFocus: false,
    },
  },
});

// Vite fires this when a dynamic import or modulepreload cannot load a chunk,
// which is how a tab notices that a newer build replaced the hashed files.
// Reloading is safe to do once; the guard in reloadForStaleBuild stops loops.
window.addEventListener("vite:preloadError", (event) => {
  if (reloadForStaleBuild()) event.preventDefault();
});

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
    </QueryClientProvider>
  </StrictMode>,
);

clearStaleBuildGuardAfterBoot();
