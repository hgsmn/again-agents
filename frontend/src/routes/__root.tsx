import { createRootRouteWithContext, Outlet } from "@tanstack/react-router";
import type { QueryClient } from "@tanstack/react-query";
import { Footer } from "@/components/Footer";
import { Header } from "@/components/Header";
import { fr } from "@codegouvfr/react-dsfr";
import { AutoLogoutWarningOverlay } from "@/components/AutoLogoutWarningOverlay";
import { tss, GlobalStyles } from "@/tss";
import { declareComponentKeys, useTranslation } from "@/i18n";

export const Route = createRootRouteWithContext<{
    queryClient: QueryClient;
}>()({
    component: RootComponent,
    notFoundComponent: () => <RootMessage messageKey="not found" />,
    pendingComponent: () => <RootMessage messageKey="loading" />,
    errorComponent: () => <RootMessage messageKey="error" />
});

function RootMessage(props: { messageKey: "not found" | "loading" | "error" }) {
    const { t } = useTranslation("RootRoute");
    return <p role={props.messageKey === "loading" ? "status" : "alert"}>{t(props.messageKey)}</p>;
}

function RootComponent() {
    const { classes } = useStyles();

    return (
        <div className={classes.root}>
            <GlobalStyles
                styles={{
                    body: {
                        margin: 0,
                        padding: 0
                    },
                    "*": {
                        boxSizing: "border-box"
                    }
                }}
            />
            <Header />
            <main className={classes.main}>
                <Outlet />
            </main>
            <AutoLogoutWarningOverlay />
            <Footer />
        </div>
    );
}

const useStyles = tss.withName({ RootComponent }).create(({ breakpointsValues, windowInnerWidth }) => ({
    root: {
        minHeight: "100vh",
        display: "flex",
        flexDirection: "column"
    },
    main: {
        flex: 1,
        margin: "auto",
        ...fr.spacing("padding", { topBottom: "10v" }),
        width: (() => {
            if (windowInnerWidth < breakpointsValues.sm) {
                return `calc(100vw - ${fr.spacing("3v")})`;
            }

            if (windowInnerWidth < breakpointsValues.md) {
                return `calc(100vw - ${fr.spacing("10v")})`;
            }

            if (windowInnerWidth < breakpointsValues.xl) {
                return "80vw";
            }

            return "60vw";
        })()
    }
}));

const { i18n } = declareComponentKeys<"not found" | "loading" | "error">()("RootRoute");

export type I18n = typeof i18n;
