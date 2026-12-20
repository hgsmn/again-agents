import { createFileRoute } from "@tanstack/react-router";
import { enforceLogin } from "@/oidc";
import { ComingSoon } from "@/components/ComingSoon";

export const Route = createFileRoute("/cave")({
    beforeLoad: enforceLogin,
    component: ComingSoon
});
