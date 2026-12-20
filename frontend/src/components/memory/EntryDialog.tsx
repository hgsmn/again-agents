import { useState } from "react";
import Dialog from "@mui/material/Dialog";
import DialogActions from "@mui/material/DialogActions";
import DialogContent from "@mui/material/DialogContent";
import DialogTitle from "@mui/material/DialogTitle";
import { Alert } from "@codegouvfr/react-dsfr/Alert";
import { Button } from "@codegouvfr/react-dsfr/Button";
import { Input } from "@codegouvfr/react-dsfr/Input";
import { Select } from "@codegouvfr/react-dsfr/Select";
import type { MemoryEntryOut, MemoryKind } from "@/api";
import { declareComponentKeys, useTranslation } from "@/i18n";
import { useMemoryErrorMessage, useMemoryKindLabel } from "./labels";
import {
    CONTENT_MAX,
    HUMAN_KINDS,
    TITLE_MAX,
    parseTags,
    validateEntry,
    type EntryErrors
} from "./memoryRules";
import { useMemoryMutations } from "./useMemoryMutations";

const ERROR_KEYS: Partial<
    Record<
        string,
        "title missing" | "title too long" | "content too long" | "tags invalid" | "tags too many"
    >
> = {
    "title missing": "title missing",
    "title too long": "title too long",
    "content too long": "content too long",
    "tags invalid": "tags invalid",
    "tags too many": "tags too many"
};

export type EntryDialogMode =
    { kind: "create" } | { kind: "edit"; entry: MemoryEntryOut; approve: boolean };

type Props = {
    projectId: string;
    /** The dialog is open while a mode is set. */
    mode: EntryDialogMode | undefined;
    onClose: () => void;
};

/** Create an entry (approved at once, SPEC §5.7) or edit one, optionally approving it. */
export function EntryDialog(props: Props) {
    const { mode, onClose } = props;
    return (
        <Dialog open={mode !== undefined} onClose={onClose} fullWidth maxWidth="md">
            {mode && (
                <EntryForm
                    key={mode.kind === "edit" ? mode.entry.id : "create"}
                    projectId={props.projectId}
                    mode={mode}
                    onClose={onClose}
                />
            )}
        </Dialog>
    );
}

function EntryForm(props: { projectId: string; mode: EntryDialogMode; onClose: () => void }) {
    const { projectId, mode, onClose } = props;
    const { t } = useTranslation("EntryDialog");
    const kindLabel = useMemoryKindLabel();
    const errorMessage = useMemoryErrorMessage();
    const { create, update } = useMemoryMutations(projectId);
    const entry = mode.kind === "edit" ? mode.entry : undefined;

    const [kind, setKind] = useState<MemoryKind>(entry?.kind ?? "convention");
    const [title, setTitle] = useState(entry?.title ?? "");
    const [content, setContent] = useState(entry?.content ?? "");
    const [tags, setTags] = useState(entry?.tags.join(", ") ?? "");
    const [submitted, setSubmitted] = useState(false);

    const errors = validateEntry({ title, content, tags });
    const shown = (field: keyof EntryErrors) => (submitted ? errors[field] : undefined);
    const message = (field: keyof EntryErrors) => {
        const error = shown(field);
        if (!error) return undefined;
        const key = ERROR_KEYS[`${field} ${error}`];
        return key ? t(key) : undefined;
    };
    const kinds =
        entry && !HUMAN_KINDS.includes(entry.kind) ? [...HUMAN_KINDS, entry.kind] : HUMAN_KINDS;
    const mutation = mode.kind === "create" ? create : update;

    const title_ =
        mode.kind === "create"
            ? t("create title")
            : mode.approve
              ? t("edit and approve title")
              : t("edit title");

    return (
        <form
            noValidate
            onSubmit={event => {
                event.preventDefault();
                setSubmitted(true);
                if (Object.keys(errors).length > 0) return;
                const fields = { kind, title: title.trim(), content, tags: parseTags(tags).tags };
                if (mode.kind === "create") {
                    create.mutate({ projectId, data: fields }, { onSuccess: onClose });
                } else {
                    update.mutate(
                        {
                            entryId: mode.entry.id,
                            data: mode.approve ? { ...fields, status: "approved" } : fields
                        },
                        { onSuccess: onClose }
                    );
                }
            }}
        >
            <DialogTitle>{title_}</DialogTitle>
            <DialogContent>
                <Select
                    label={t("kind")}
                    nativeSelectProps={{
                        value: kind,
                        onChange: event => setKind(event.target.value as MemoryKind)
                    }}
                >
                    {kinds.map(value => (
                        <option key={value} value={value}>
                            {kindLabel(value)}
                        </option>
                    ))}
                </Select>
                <Input
                    label={t("title")}
                    state={message("title") ? "error" : "default"}
                    stateRelatedMessage={message("title")}
                    nativeInputProps={{
                        value: title,
                        onChange: event => setTitle(event.target.value),
                        maxLength: TITLE_MAX
                    }}
                />
                <Input
                    textArea
                    label={t("content")}
                    hintText={t("content hint")}
                    state={message("content") ? "error" : "default"}
                    stateRelatedMessage={message("content")}
                    nativeTextAreaProps={{
                        value: content,
                        onChange: event => setContent(event.target.value),
                        rows: 8,
                        maxLength: CONTENT_MAX
                    }}
                />
                <Input
                    label={t("tags")}
                    hintText={t("tags hint")}
                    state={message("tags") ? "error" : "default"}
                    stateRelatedMessage={message("tags")}
                    nativeInputProps={{ value: tags, onChange: event => setTags(event.target.value) }}
                />
                <div role="alert">
                    {mutation.isError && (
                        <Alert severity="error" small description={errorMessage(mutation.error)} />
                    )}
                </div>
            </DialogContent>
            <DialogActions>
                <Button type="button" priority="secondary" onClick={onClose}>
                    {t("cancel")}
                </Button>
                <Button type="submit" disabled={mutation.isPending}>
                    {mode.kind === "edit" && mode.approve ? t("save and approve") : t("save")}
                </Button>
            </DialogActions>
        </form>
    );
}

const { i18n } = declareComponentKeys<
    | "create title"
    | "edit title"
    | "edit and approve title"
    | "kind"
    | "title"
    | "title missing"
    | "title too long"
    | "content"
    | "content hint"
    | "content too long"
    | "tags"
    | "tags hint"
    | "tags invalid"
    | "tags too many"
    | "cancel"
    | "save"
    | "save and approve"
>()("EntryDialog");

export type I18n = typeof i18n;
