import type { Experiment } from "../types/api";
import { Tag } from "./ui";

const STATUS: Record<Experiment["status"], { label: string; tone: "neutral" | "accent" | "warning" | "bad" }> = {
  queued: { label: "Queued", tone: "neutral" },
  running: { label: "Running", tone: "warning" },
  completed: { label: "Completed", tone: "accent" },
  completed_with_failures: { label: "Completed, some runs failed", tone: "warning" },
  failed: { label: "Failed", tone: "bad" },
  cancelled: { label: "Cancelled", tone: "neutral" },
  interrupted: { label: "Interrupted", tone: "warning" },
};

/** The state in words, for places without room for a tag. Nothing for the usual one. */
export const unusualStatus = ({ status }: Experiment) => (status === "completed" ? null : STATUS[status].label.toLowerCase());

export function ExperimentStatus({ experiment }: { experiment: Experiment }) {
  const { label, tone } = STATUS[experiment.status];
  return (
    <Tag tone={tone} title={experiment.error ?? undefined}>
      {label}
    </Tag>
  );
}

export const isActive = (experiment: Experiment) => experiment.status === "running" || experiment.status === "queued";
