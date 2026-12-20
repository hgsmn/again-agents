/**
 * Test double for `@/api/axiosInstance`: the Orval client calls `fetch(config)`, answered here from a
 * route table keyed by "METHOD /url". Use with
 * `vi.mock("@/api/axiosInstance", () => import("@/test/apiMock"))`.
 */
import { AxiosError, AxiosHeaders, type AxiosRequestConfig, type AxiosResponse } from "axios";

export type ApiHandler = (config: AxiosRequestConfig) => unknown;

let routes = new Map<string, unknown>();

export const apiCalls: AxiosRequestConfig[] = [];

export function mockApi(table: Record<string, unknown>): void {
    routes = new Map(Object.entries(table));
    apiCalls.length = 0;
}

/** An error shaped like the backend's (SPEC: `{"error": {"code", "message"}}`). */
export function apiError(status: number, code: string, message: string): AxiosError {
    const config = { headers: new AxiosHeaders() };
    const response: AxiosResponse = {
        status,
        statusText: code,
        headers: {},
        config,
        data: { error: { code, message } }
    };
    return new AxiosError(message, String(status), config, undefined, response);
}

export async function fetch<T>(config: AxiosRequestConfig): Promise<T> {
    apiCalls.push(config);
    const key = `${(config.method ?? "GET").toUpperCase()} ${config.url}`;
    if (!routes.has(key)) {
        throw apiError(404, "not_found", `no mock for ${key}`);
    }
    const route = routes.get(key);
    const value = typeof route === "function" ? await (route as ApiHandler)(config) : route;
    return structuredClone(value) as T;
}

export const axiosInstance = { request: fetch };
