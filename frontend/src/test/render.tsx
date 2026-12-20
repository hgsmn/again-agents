import { Suspense, type ReactNode } from "react";
import { render } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { createQueryClient } from "@/api/queryClient";
import {
    createMemoryHistory,
    createRootRoute,
    createRoute,
    createRouter,
    Outlet,
    RouterProvider
} from "@tanstack/react-router";

const APP_PATHS = [
    "/",
    "/cave",
    "/account",
    "/projects/$projectId/board",
    "/projects/$projectId/cave",
    "/projects/$projectId/memory"
];

/**
 * Renders `ui` inside react-query and a memory router that knows the app's paths, so that links,
 * params and navigation behave as in the app. `ui` is rendered on every path.
 */
export function renderWithProviders(ui: ReactNode, options: { path?: string } = {}) {
    // The app's retry policy, without the delay between attempts.
    const queryClient = createQueryClient({ retryDelay: 0 });
    const rootRoute = createRootRoute({ component: Outlet });
    const routeTree = rootRoute.addChildren(
        APP_PATHS.map(path =>
            createRoute({ getParentRoute: () => rootRoute, path, component: () => ui })
        )
    );
    const router = createRouter({
        routeTree,
        history: createMemoryHistory({ initialEntries: [options.path ?? "/"] })
    });

    const result = render(
        <QueryClientProvider client={queryClient}>
            <Suspense fallback={null}>
                <RouterProvider router={router} />
            </Suspense>
        </QueryClientProvider>
    );

    return { ...result, router, queryClient };
}
