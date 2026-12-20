import { defineConfig } from "orval";

// `make api-client` exports the backend OpenAPI to openapi.json, then runs Orval.
export default defineConfig({
    agents: {
        input: {
            target: "./openapi.json"
        },
        output: {
            target: "src/api/client.gen.ts",
            client: "react-query",
            httpClient: "axios",
            override: {
                mutator: {
                    path: "src/api/axiosInstance.ts",
                    name: "fetch"
                }
            }
        },
        hooks: {
            afterAllFilesWrite: "prettier --write"
        }
    }
});
