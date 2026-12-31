import { Copy, Trash2, Upload } from "lucide-react";
import { useRef, useState } from "react";
import type { RequestState } from "../hooks/useRequest";
import { toApiError, useAction } from "../hooks/useRequest";
import { useWorkspace } from "../hooks/useWorkspace";
import { api, ApiError } from "../services/api";
import type { ExperimentConfig, SavedDesign } from "../types/api";
import { uniqueLabel } from "../utils/defaults";
import { dateTime } from "../utils/format";
import { Button, DownloadLink, Empty, ErrorNotice, Notice, Panel, Tag } from "./ui";

function DesignRow({ design, designs, active, onLoad, onChanged }: { design: SavedDesign; designs: SavedDesign[]; active: boolean; onLoad: (config: ExperimentConfig, id: string) => void; onChanged: () => void }) {
  const { busy, error, run } = useAction();
  const [confirm, setConfirm] = useState(false);
  const { config } = design;
  return (
    <li className="px-4 py-3">
      <p className="flex flex-wrap items-center gap-2 text-[13px] font-medium">
        {design.name}
        {active && <Tag tone="accent">Loaded</Tag>}
      </p>
      <p className="mt-0.5 text-xs text-ink-3">
        {config.recordings.length} {config.recordings.length === 1 ? "recording" : "recordings"}, {config.noise_conditions.length} noise {config.noise_conditions.length === 1 ? "condition" : "conditions"}, {config.methods.length} {config.methods.length === 1 ? "method" : "methods"}. Changed {dateTime(design.updated_at)}
      </p>
      <div className="mt-1.5 -ml-3 flex flex-wrap">
        <Button variant="quiet" onClick={() => onLoad(config, design.id)}>Load</Button>
        <Button variant="quiet" busy={busy} onClick={() => void run(async () => (await api.saveDesign({ ...config, name: uniqueLabel(config.name, designs.map((item) => item.name), 200) }), onChanged()))}>
          <Copy size={13} aria-hidden />
          Duplicate
        </Button>
        <DownloadLink variant="quiet" href={api.designUrl(design.id)}>File</DownloadLink>
        <Button variant="quiet" onClick={() => setConfirm(true)} aria-label={`Delete ${design.name}`}>
          <Trash2 size={13} aria-hidden />
          Delete
        </Button>
      </div>
      {confirm && (
        <Notice kind="warning">
          <p className="mb-2">Delete the design {design.name}? Experiments that used it are kept.</p>
          <div className="flex gap-2">
            <Button variant="danger" busy={busy} onClick={() => void run(async () => (await api.deleteDesign(design.id), onChanged()))}>Delete design</Button>
            <Button variant="quiet" onClick={() => setConfirm(false)}>Keep it</Button>
          </div>
        </Notice>
      )}
      <ErrorNotice error={error} />
    </li>
  );
}

/** Saved designs, and designs from files. */
export function DesignLibrary({ designs, active, opened, onLoad }: {
  designs: RequestState<SavedDesign[]>;
  active: string | null;
  /** Name of the file that the form was loaded from. */
  opened: string | null;
  onLoad: (config: ExperimentConfig, id: string | null, file?: string) => void;
}) {
  const { refreshRecordings } = useWorkspace();
  const input = useRef<HTMLInputElement>(null);
  const { busy, error, run } = useAction();
  const items = designs.data ?? [];
  const read = (file: File) =>
    run(async () => {
      let document: unknown;
      try {
        document = JSON.parse(await file.text());
      } catch {
        throw toApiError(new ApiError(`${file.name} is not a JSON file.`, "bad_file", 0));
      }
      const config = await api.readDesign(document);
      // Synthetic recordings of the file may have been created.
      await refreshRecordings();
      onLoad(config, null, file.name);
    });
  return (
    <Panel
      title="Saved designs"
      flush
      aside={
        <Button variant="quiet" busy={busy} onClick={() => input.current?.click()}>
          <Upload size={13} aria-hidden />
          Open file
        </Button>
      }
    >
      <input
        ref={input}
        type="file"
        accept=".json,application/json"
        aria-label="Design file"
        className="hidden"
        onChange={(event) => {
          const file = event.target.files?.[0];
          event.target.value = "";
          if (file) void read(file);
        }}
      />
      {(error || designs.error || opened) && (
        <div className="space-y-2 px-4 pt-3">
          <ErrorNotice error={error ?? designs.error} />
          {opened && <Notice>The design from {opened} is in the form. Save it to keep it here.</Notice>}
        </div>
      )}
      {items.length === 0 ? (
        <div className="px-4">
          <Empty title="No saved designs">Save the form as a design to load, copy or change it later. A design file works in other projects too.</Empty>
        </div>
      ) : (
        <ul className="divide-y divide-line">
          {items.map((design) => (
            <DesignRow key={design.id} design={design} designs={items} active={design.id === active} onLoad={onLoad} onChanged={designs.reload} />
          ))}
        </ul>
      )}
    </Panel>
  );
}
