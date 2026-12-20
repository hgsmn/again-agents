import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { SafeMarkdown } from "./SafeMarkdown";

describe("SafeMarkdown", () => {
    it("renders headings as bold paragraphs, not as page headings", () => {
        render(<SafeMarkdown>{"# Titre\n\n## Sous-titre\n\nTexte"}</SafeMarkdown>);
        expect(screen.queryByRole("heading")).toBeNull();
        expect(screen.getByText("Titre").tagName).toBe("STRONG");
        expect(screen.getByText("Sous-titre").tagName).toBe("STRONG");
    });

    it("escapes raw HTML and drops javascript: links", () => {
        const { container } = render(
            <SafeMarkdown>{'<img src=x onerror="alert(1)"> [clic](javascript:alert(1))'}</SafeMarkdown>
        );
        expect(container.querySelector("img")).toBeNull();
        expect(screen.getByText("clic").closest("a")?.getAttribute("href") ?? "").not.toMatch(
            /javascript/
        );
    });
});
