import { QueryClient, type QueryClientConfig } from "@tanstack/react-query";
import { apiErrorStatus } from "./errors";

const MAX_RETRIES = 3;

/** Retry network and server errors only: a 4xx (404 for an invisible resource, 409, 422) will not change. */
export function shouldRetry(failureCount: number, error: unknown): boolean {
    const status = apiErrorStatus(error);
    if (status !== undefined && status < 500) {
        return false;
    }
    return failureCount < MAX_RETRIES;
}

export function createQueryClient(overrides: { retryDelay?: number } = {}): QueryClient {
    const config: QueryClientConfig = {
        defaultOptions: {
            queries: { retry: shouldRetry, ...overrides },
            mutations: { retry: false }
        }
    };
    return new QueryClient(config);
}
