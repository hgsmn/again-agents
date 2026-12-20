import { useState } from "react";
import Dialog from "@mui/material/Dialog";
import DialogActions from "@mui/material/DialogActions";
import DialogContent from "@mui/material/DialogContent";
import DialogTitle from "@mui/material/DialogTitle";
import { Button } from "@codegouvfr/react-dsfr/Button";
import { Input } from "@codegouvfr/react-dsfr/Input";
import { Select } from "@codegouvfr/react-dsfr/Select";
import { Alert } from "@codegouvfr/react-dsfr/Alert";
import { useQueryClient } from "@tanstack/react-query";
import { useCreateTask, type RepositoryOut } from "@/api";
import { apiErrorMessage } from "@/api/errors";
import { invalidateTask } from "@/api/invalidate";
import { declareComponentKeys, useTranslation } from "@/i18n";

export const DEFAULT_ROLE = "worker";
const ROLE_PATTERN = /^[a-z0-9-]{1,40}$/;
const TITLE_MAX = 200;

type Props = {
    open: boolean;
    onClose: () => void;
    projectId: string;
    repositories: RepositoryOut[];
};

/** "New task" form (SPEC §8.2): title, markdown description, repository, role. */
export function NewTaskDialog(props: Props) {
    const { open, onClose } = props;
    return (
        <Dialog open={open} onClose={onClose} fullWidth maxWidth="md">
            {open && <NewTaskForm {...props} />}
        </Dialog>
    );
}

function NewTaskForm(props: Props) {
    const { onClose, projectId, repositories } = props;
    const { t } = useTranslation("NewTaskDialog");
    const queryClient = useQueryClient();
    const createTask = useCreateTask();
    const [title, setTitle] = useState("");
    const [description, setDescription] = useState("");
    const [repositoryId, setRepositoryId] = useState(repositories[0]?.id ?? "");
    const [role, setRole] = useState(DEFAULT_ROLE);
    const [submitted, setSubmitted] = useState(false);

    const errors = {
        title: title.trim() === "" ? t("title missing") : undefined,
        repository: repositoryId === "" ? t("repository missing") : undefined,
        role: ROLE_PATTERN.test(role) ? undefined : t("role invalid")
    };
    const invalid = Object.values(errors).some(Boolean);
    const show = (message: string | undefined) => (submitted && message ? message : undefined);

    return (
        <form
            noValidate
            onSubmit={event => {
                event.preventDefault();
                setSubmitted(true);
                if (invalid) return;
                createTask.mutate(
                    {
                        projectId,
                        data: { title: title.trim(), description, repository_id: repositoryId, role }
                    },
                    {
                        onSuccess: () => {
                            void invalidateTask(queryClient, { projectId });
                            onClose();
                        }
                    }
                );
            }}
        >
            <DialogTitle>{t("dialog title")}</DialogTitle>
            <DialogContent>
                {repositories.length === 0 && (
                    <Alert severity="warning" small description={t("no repository")} />
                )}
                <Input
                    label={t("title")}
                    state={show(errors.title) ? "error" : "default"}
                    stateRelatedMessage={show(errors.title)}
                    nativeInputProps={{
                        value: title,
                        onChange: event => setTitle(event.target.value),
                        required: true,
                        maxLength: TITLE_MAX
                    }}
                />
                <Input
                    textArea
                    label={t("description")}
                    hintText={t("description hint")}
                    nativeTextAreaProps={{
                        value: description,
                        onChange: event => setDescription(event.target.value),
                        rows: 8,
                        maxLength: 20000
                    }}
                />
                <Select
                    label={t("repository")}
                    state={show(errors.repository) ? "error" : "default"}
                    stateRelatedMessage={show(errors.repository)}
                    nativeSelectProps={{
                        value: repositoryId,
                        onChange: event => setRepositoryId(event.target.value),
                        required: true
                    }}
                >
                    {repositories.map(repository => (
                        <option key={repository.id} value={repository.id}>
                            {repository.full_name}
                        </option>
                    ))}
                </Select>
                <Input
                    label={t("role")}
                    hintText={t("role hint")}
                    state={show(errors.role) ? "error" : "default"}
                    stateRelatedMessage={show(errors.role)}
                    nativeInputProps={{
                        value: role,
                        onChange: event => setRole(event.target.value),
                        list: "task-roles"
                    }}
                />
                <datalist id="task-roles">
                    <option value="worker" />
                    <option value="reviewer" />
                </datalist>
                {createTask.isError && (
                    <Alert
                        severity="error"
                        small
                        description={apiErrorMessage(createTask.error) ?? t("error")}
                    />
                )}
            </DialogContent>
            <DialogActions>
                <Button type="button" priority="secondary" onClick={onClose}>
                    {t("cancel")}
                </Button>
                <Button type="submit" disabled={createTask.isPending || repositories.length === 0}>
                    {t("submit")}
                </Button>
            </DialogActions>
        </form>
    );
}

const { i18n } = declareComponentKeys<
    | "dialog title"
    | "title"
    | "title missing"
    | "description"
    | "description hint"
    | "repository"
    | "repository missing"
    | "no repository"
    | "role"
    | "role hint"
    | "role invalid"
    | "error"
    | "cancel"
    | "submit"
>()("NewTaskDialog");

export type I18n = typeof i18n;
