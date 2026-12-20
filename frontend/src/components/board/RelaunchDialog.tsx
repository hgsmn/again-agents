import { useState } from "react";
import Dialog from "@mui/material/Dialog";
import DialogActions from "@mui/material/DialogActions";
import DialogContent from "@mui/material/DialogContent";
import DialogTitle from "@mui/material/DialogTitle";
import { Button } from "@codegouvfr/react-dsfr/Button";
import { Input } from "@codegouvfr/react-dsfr/Input";
import { Alert } from "@codegouvfr/react-dsfr/Alert";
import { useQueryClient } from "@tanstack/react-query";
import { useTransitionTask, type TaskOut } from "@/api";
import { apiErrorMessage } from "@/api/errors";
import { invalidateTask } from "@/api/invalidate";
import { declareComponentKeys, useTranslation } from "@/i18n";
import { requiresFeedback } from "./boardRules";

type Props = {
    /** The task to relaunch; the dialog is open while it is set. */
    task: Pick<TaskOut, "id" | "number" | "title" | "status" | "project_id"> | undefined;
    onClose: () => void;
};

/** Relaunch (→ todo, SPEC §4.2): feedback is required from `review`, optional from `needs_decision`. */
export function RelaunchDialog(props: Props) {
    const { task, onClose } = props;
    return (
        <Dialog open={task !== undefined} onClose={onClose} fullWidth maxWidth="sm">
            {/* Remounted per task so the form starts empty. */}
            {task && <RelaunchForm key={task.id} task={task} onClose={onClose} />}
        </Dialog>
    );
}

function RelaunchForm(props: { task: NonNullable<Props["task"]>; onClose: () => void }) {
    const { task, onClose } = props;
    const { t } = useTranslation("RelaunchDialog");
    const queryClient = useQueryClient();
    const transition = useTransitionTask();
    const [feedback, setFeedback] = useState("");
    const [submitted, setSubmitted] = useState(false);

    const feedbackRequired = requiresFeedback(task.status, "todo");
    const missingFeedback = feedbackRequired && feedback.trim() === "";

    return (
        <form
            noValidate
            onSubmit={event => {
                event.preventDefault();
                setSubmitted(true);
                if (missingFeedback) return;
                transition.mutate(
                    { taskId: task.id, data: { to: "todo", feedback: feedback.trim() || null } },
                    {
                        onSuccess: () => {
                            void invalidateTask(queryClient, {
                                projectId: task.project_id,
                                taskId: task.id
                            });
                            onClose();
                        }
                    }
                );
            }}
        >
            <DialogTitle>{t("title", { number: task.number })}</DialogTitle>
            <DialogContent>
                <p>{task.title}</p>
                <Input
                    textArea
                    label={feedbackRequired ? t("feedback required") : t("feedback optional")}
                    hintText={t("feedback hint")}
                    state={submitted && missingFeedback ? "error" : "default"}
                    stateRelatedMessage={t("feedback missing")}
                    nativeTextAreaProps={{
                        value: feedback,
                        onChange: event => setFeedback(event.target.value),
                        required: feedbackRequired,
                        rows: 6,
                        maxLength: 20000
                    }}
                />
                {transition.isError && (
                    <Alert
                        severity="error"
                        small
                        description={apiErrorMessage(transition.error) ?? t("error")}
                    />
                )}
            </DialogContent>
            <DialogActions>
                <Button type="button" priority="secondary" onClick={onClose}>
                    {t("cancel")}
                </Button>
                <Button type="submit" disabled={transition.isPending}>
                    {t("submit")}
                </Button>
            </DialogActions>
        </form>
    );
}

const { i18n } = declareComponentKeys<
    | { K: "title"; P: { number: number } }
    | "feedback required"
    | "feedback optional"
    | "feedback hint"
    | "feedback missing"
    | "error"
    | "cancel"
    | "submit"
>()("RelaunchDialog");

export type I18n = typeof i18n;
