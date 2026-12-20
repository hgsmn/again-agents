import "@testing-library/jest-dom";

import { cleanup } from "@testing-library/react";
import { afterEach } from "vitest";
import { setLink } from "@codegouvfr/react-dsfr/link";
import { Link } from "@tanstack/react-router";

// As startReactDsfr does in main.tsx: DSFR components render router links.
setLink({ Link });

// Component tests assert French labels: i18nifty picks the browser language.
Object.defineProperty(window.navigator, "language", { value: "fr-FR", configurable: true });
Object.defineProperty(window.navigator, "languages", { value: ["fr-FR", "fr"], configurable: true });

afterEach(() => {
    cleanup();
});
