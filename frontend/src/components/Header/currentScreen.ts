const PROJECT_SCREENS = ["board", "cave", "memory"] as const;

export type ProjectScreen = (typeof PROJECT_SCREENS)[number];

/** The project screen shown at `pathname`, kept when switching project (board by default). */
export function currentScreen(pathname: string): ProjectScreen {
    const screen = /^\/projects\/[^/]+\/([^/]+)/.exec(pathname)?.[1];
    return PROJECT_SCREENS.find(candidate => candidate === screen) ?? "board";
}
