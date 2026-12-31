import { Save } from "lucide-react";
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { useAction } from "../hooks/useRequest";
import { useWorkspace } from "../hooks/useWorkspace";
import { api } from "../services/api";
import type { MethodConfig, Recording } from "../types/api";
import { Button, DownloadLink, ErrorNotice, Notice, Panel, Select, TextField } from "./ui";

/** Apply one method to the active segment and keep the output as a recording of its own. */
export function SaveResult({ methods, ready }: { methods: MethodConfig[]; ready: boolean }) {
  const { selection, noise, noiseEnabled, seed, evaluation, refreshRecordings, selectRecording } = useWorkspace();
  const navigate = useNavigate();
  const { busy, error, run } = useAction();
  const [label, setLabel] = useState("");
  const [name, setName] = useState("");
  const [saved, setSaved] = useState<Recording | null>(null);
  const method = methods.find((item) => item.label === label) ?? methods[0];
  if (!selection || !method) return null;
  return (
    <Panel title="Save filtered signal">
      <div className="space-y-3">
        {methods.length > 1 && <Select label="Method to save" value={method.label} options={methods.map((item) => ({ value: item.label, label: item.label }))} onChange={setLabel} />}
        <TextField label="Name (optional)" value={name} onChange={setName} />
        <Button
          busy={busy}
          disabled={!ready}
          onClick={() =>
            void run(async () => {
              setSaved(null);
              const recording = await api.createProcessed({ selection, method, noise: noiseEnabled ? noise : null, seed, evaluation, name: name.trim() || null });
              await refreshRecordings();
              setSaved(recording);
            })
          }
        >
          <Save size={14} aria-hidden />
          Apply and save
        </Button>
        <p className="text-xs text-ink-3">Creates a new recording with the filtered signal and its complete history. The original recording is not changed. The result is never used as a clean reference.</p>
        <ErrorNotice error={error} />
        {saved && (
          <Notice>
            <p className="mb-2">Saved as {saved.name}.</p>
            <div className="flex flex-wrap gap-2">
              <Button
                onClick={() => {
                  selectRecording(saved);
                  void navigate("/signals");
                }}
              >
                Open in Signal Explorer
              </Button>
              <DownloadLink href={api.segmentUrl(saved.id, 0, null)}>Signal (CSV)</DownloadLink>
              <DownloadLink href={api.metadataUrl(saved.id)}>Metadata (JSON)</DownloadLink>
            </div>
          </Notice>
        )}
      </div>
    </Panel>
  );
}
