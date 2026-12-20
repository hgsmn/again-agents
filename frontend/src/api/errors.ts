import { isAxiosError } from "axios";

/** Message of an API error in the SPEC format `{"error": {"code", "message"}}`, if any. */
export function apiErrorMessage(error: unknown): string | undefined {
    const body: unknown = isAxiosError(error) ? error.response?.data : error;
    if (typeof body === "object" && body !== null && "error" in body) {
        const inner = (body as { error?: { message?: unknown } }).error;
        if (typeof inner?.message === "string") {
            return inner.message;
        }
    }
    return error instanceof Error ? error.message : undefined;
}

/** HTTP status of an API error, if it came from a response. */
export function apiErrorStatus(error: unknown): number | undefined {
    return isAxiosError(error) ? error.response?.status : undefined;
}
