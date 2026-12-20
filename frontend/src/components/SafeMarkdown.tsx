import type { ReactNode } from "react";
import Markdown from "react-markdown";

const Heading = ({ children }: { children?: ReactNode }) => (
    <p>
        <strong>{children}</strong>
    </p>
);

/**
 * Text from humans, GitHub issues and agents: raw HTML is escaped (react-markdown default),
 * unsafe URLs are dropped, links open in a new tab, and remote images are shown as links (no tracking pixel).
 * Headings become bold paragraphs: the text sits under the screen's own headings and must not break their outline.
 */
export function SafeMarkdown(props: { children: string }) {
    return (
        <Markdown
            components={{
                h1: Heading,
                h2: Heading,
                h3: Heading,
                h4: Heading,
                h5: Heading,
                h6: Heading,
                a: ({ href, children }) => (
                    <a href={href} target="_blank" rel="noreferrer">
                        {children}
                    </a>
                ),
                img: ({ src, alt }) =>
                    typeof src === "string" && src ? (
                        <a href={src} target="_blank" rel="noreferrer">
                            {alt || src}
                        </a>
                    ) : null
            }}
        >
            {props.children}
        </Markdown>
    );
}
