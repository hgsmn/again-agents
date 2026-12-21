import Axios, { type AxiosRequestConfig } from "axios";
import { getOidc } from "@/oidc";
import { authMode, devIdentity } from "@/authMode";
import { authHeaders, type AuthContext } from "./authHeaders";
import { serializeParams } from "./params";

/** Without a limit (axios' default), one lost request would stop the 3 s polling for good. */
const TIMEOUT_MS = 30_000;

export const axiosInstance = Axios.create({
    timeout: TIMEOUT_MS,
    baseURL: import.meta.env.VITE_API_URL || undefined,
    paramsSerializer: { serialize: serializeParams }
});

const authContext: AuthContext =
    authMode === "dev"
        ? { mode: "dev", identity: devIdentity }
        : {
              mode: "oidc",
              getAccessToken: async () => {
                  const oidc = await getOidc();
                  return oidc.isUserLoggedIn ? oidc.getAccessToken() : undefined;
              }
          };

axiosInstance.interceptors.request.use(async config => {
    for (const [name, value] of Object.entries(await authHeaders(authContext))) {
        config.headers.set(name, value);
    }
    return config;
});

// NOTE: Meant to be used by the Orval generated client
export const fetch = <T>(config: AxiosRequestConfig, options?: AxiosRequestConfig): Promise<T> =>
    axiosInstance({ ...config, ...options }).then(({ data }) => data);
