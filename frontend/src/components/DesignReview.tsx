import type { RequestState } from "../hooks/useRequest";
import type { DesignReview as Review } from "../types/api";
import { fileSize } from "../utils/format";
import { ErrorNotice, Notice } from "./ui";

const GROUPS: { kind: Review["remarks"][number]["kind"]; title: string; notice: "error" | "warning" | "info" }[] = [
  { kind: "problem", title: "These parts cannot give a result", notice: "error" },
  { kind: "caution", title: "Consider before running", notice: "warning" },
  { kind: "note", title: "Good to know", notice: "info" },
];

/** What the engine says about a design before it runs. */
export function DesignReview({ review }: { review: RequestState<Review> }) {
  if (review.error) return <ErrorNotice error={review.error} />;
  if (!review.data) return null;
  const { remarks, sources, stored_bytes } = review.data;
  return (
    <div className={`space-y-2 transition-opacity ${review.loading ? "opacity-50" : ""}`}>
      <p className="text-[13px] text-ink-2">
        <span className="num font-medium text-ink">{sources}</span> independent {sources === 1 ? "recording" : "recordings"}
        {stored_bytes > 0 && (
          <>
            , signals take about <span className="num">{fileSize(stored_bytes)}</span>
          </>
        )}
      </p>
      {GROUPS.map(({ kind, title, notice }) => {
        const items = remarks.filter((remark) => remark.kind === kind);
        return (
          items.length > 0 && (
            <Notice key={kind} kind={notice}>
              <p className="font-medium">{title}</p>
              <ul className="mt-1 list-disc space-y-1 pl-4">
                {items.map(({ text }) => (
                  <li key={text}>{text}</li>
                ))}
              </ul>
            </Notice>
          )
        );
      })}
    </div>
  );
}
