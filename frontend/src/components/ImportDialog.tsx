import { useCallback, useEffect, useId, useRef, useState } from "react";
import { useAction } from "../hooks/useRequest";
import { useWorkspace } from "../hooks/useWorkspace";
import { api } from "../services/api";
import type { Parameters, Recording } from "../types/api";
import { ParameterForm } from "./ParameterForm";
import { Button, Dialog, ErrorNotice, Field, Notice, Select, Tabs, TextField, Warnings } from "./ui";

type Source = "synthetic" | "csv" | "wfdb" | "folder";

function FileInput({ label, accept, multiple, help, onChange }: { label: string; accept?: string; multiple?: boolean; help?: string; onChange: (files: File[]) => void }) {
  return (
    <Field label={label} help={help}>
      {(ids) => (
        <input
          {...ids}
          type="file"
          accept={accept}
          multiple={multiple}
          onChange={(event) => onChange([...(event.target.files ?? [])])}
          className="field cursor-pointer file:mr-3 file:cursor-pointer file:rounded-sm file:border-0 file:bg-accent-soft file:px-2 file:py-0.5 file:text-accent"
        />
      )}
    </Field>
  );
}

/** All ways to add a recording. Files stay on this computer. */
export function ImportDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { catalogue, refreshRecordings, selectRecording } = useWorkspace();
  const [source, setSource] = useState<Source>("synthetic");
  const { busy, error, run, clear } = useAction();
  const [notice, setNotice] = useState<string | null>(null);
  const [warnings, setWarnings] = useState<string[]>([]);

  const [synthetic, setSynthetic] = useState<Parameters>({});
  const [name, setName] = useState("");
  const [csv, setCsv] = useState<File | null>(null);
  const [fs, setFs] = useState("");
  const [timeUnit, setTimeUnit] = useState("");
  const [units, setUnits] = useState("");
  const [files, setFiles] = useState<File[]>([]);
  const [directory, setDirectory] = useState("");
  const [folder, setFolder] = useState<{ directory: string; records: string[] } | null>(null);
  const [dataset, setDataset] = useState("");
  const [imported, setImported] = useState<string[]>([]);
  const listId = useId();
  // The dialog can be longer than the window; a message below its edge would go unnoticed.
  const messages = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (error || notice) messages.current?.scrollIntoView?.({ block: "nearest" });
  }, [error, notice, warnings]);

  const reset = useCallback(() => {
    setNotice(null);
    setWarnings([]);
    clear();
  }, [clear]);
  // Messages belong to the visit in which they appeared.
  useEffect(() => {
    if (open) reset();
  }, [open, reset]);

  const finish = async (recordings: Recording[], close: boolean) => {
    await refreshRecordings();
    const first = recordings[0];
    if (first) selectRecording(first);
    const known = recordings.filter((item) => item.already_existed).length;
    const remarks = recordings.flatMap((item) => item.warnings.map((text) => (recordings.length > 1 ? `${item.name}: ${text}` : text)));
    setWarnings(remarks);
    if (close && remarks.length === 0 && known === 0) onClose();
    else if (recordings.length > 1) {
      const added = recordings.length - known;
      const parts = [added > 0 && `${added} ${added === 1 ? "recording was" : "recordings were"} added.`, known > 0 && `${known} ${known === 1 ? "was" : "were"} imported before and ${known === 1 ? "is" : "are"} kept as ${known === 1 ? "it is" : "they are"}.`, remarks.length > 0 && "Please check:"];
      setNotice(parts.filter(Boolean).join(" "));
    } else if (known > 0) setNotice(`${first?.name} was imported before. The existing recording is now active.`);
    else if (remarks.length > 0) setNotice(`${first?.name} was added. Please check:`);
  };
  const submit = (action: () => Promise<Recording | Recording[]>, close = true) => {
    setNotice(null);
    setWarnings([]);
    return run(async () => {
      const result = await action();
      await finish(Array.isArray(result) ? result : [result], close);
      return true;
    });
  };

  return (
    <Dialog title="Add a recording" open={open} onClose={onClose}>
      <div className="space-y-4">
        <Tabs
          label="Source"
          value={source}
          options={[
            { value: "synthetic", label: "Synthetic ECG" },
            { value: "csv", label: "CSV file" },
            { value: "wfdb", label: "WFDB files" },
            { value: "folder", label: "WFDB folder" },
          ]}
          onChange={(next) => {
            setSource(next);
            // The file inputs of the other tab start empty, so nothing may stay chosen.
            setCsv(null);
            setFiles([]);
            reset();
          }}
        />

        {source === "synthetic" && catalogue && (
          <>
            <p className="text-[13px] text-ink-2">
              A mathematical model with a known noise-free waveform and known beat times. It suits method development. It does not represent a person, and results on it do not transfer to real ECG by themselves.
            </p>
            <TextField label="Name (optional)" value={name} onChange={setName} />
            <ParameterForm specs={catalogue.synthetic_parameters} values={synthetic} onChange={setSynthetic} />
            <Button variant="primary" busy={busy} onClick={() => void submit(() => api.createSynthetic(synthetic, name.trim() || null))}>
              Generate recording
            </Button>
          </>
        )}

        {source === "csv" && (
          <>
            <p className="text-[13px] text-ink-2">
              One column per channel, with an optional first time column. The sampling frequency comes from the time column or from you. It is never assumed. Leave a cell empty for a missing sample.
            </p>
            <FileInput label="CSV file" accept=".csv,.txt,.tsv,text/csv" onChange={(list) => setCsv(list[0] ?? null)} />
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
              <Field label="Sampling frequency" unit="Hz" help="Leave empty to read it from the time column.">
                {(ids) => <input {...ids} className="field num" inputMode="decimal" value={fs} onChange={(event) => setFs(event.target.value)} />}
              </Field>
              <Select
                label="Time column unit"
                value={timeUnit}
                options={[
                  { value: "", label: "From the header" },
                  { value: "s", label: "Seconds" },
                  { value: "ms", label: "Milliseconds" },
                  { value: "us", label: "Microseconds" },
                ]}
                onChange={setTimeUnit}
              />
              <TextField label="Amplitude unit" value={units} placeholder="From the header" onChange={setUnits} help="For example mV." />
            </div>
            <Button variant="primary" busy={busy} disabled={!csv} onClick={() => void submit(() => api.importCsv(csv!, { fs, time_unit: timeUnit, units }))}>
              Import file
            </Button>
          </>
        )}

        {source === "wfdb" && (
          <>
            <p className="text-[13px] text-ink-2">
              Select the header (.hea) together with its signal file (.dat) and, if available, the annotation file (.atr). Several records can be chosen at once.
            </p>
            <FileInput label="Record files" multiple onChange={setFiles} help={files.length > 0 ? `${files.length} files selected` : undefined} />
            <Button variant="primary" busy={busy} disabled={files.length === 0} onClick={() => void submit(() => api.importWfdb(files))}>
              Import records
            </Button>
          </>
        )}

        {source === "folder" && (
          <>
            <p className="text-[13px] text-ink-2">
              Read records from a folder on this computer, such as a downloaded copy of a PhysioNet database. The samples are copied into the project; the original files are not changed. CardioSignal does not download databases itself.
            </p>
            <div className="flex items-end gap-2">
              <div className="flex-1">
                <TextField label="Folder" value={directory} onChange={setDirectory} placeholder="/Users/you/data/nstdb/1.0.0" />
              </div>
              <Button
                busy={busy && !folder}
                disabled={!directory.trim()}
                onClick={() => {
                  setFolder(null);
                  setImported([]);
                  void run(async () => setFolder(await api.browseFolder(directory.trim())));
                }}
              >
                List records
              </Button>
            </div>
            {folder && (
              <>
                <Select
                  label="Dataset"
                  value={dataset}
                  options={[{ value: "", label: "Other or unknown" }, ...(catalogue?.datasets ?? []).map((item) => ({ value: item.id, label: `${item.name} ${item.version}` }))]}
                  onChange={setDataset}
                  help="Stored with the recording as its provenance."
                />
                <div>
                  <h3 id={listId} className="mb-1 text-xs text-ink-2">
                    {folder.records.length} {folder.records.length === 1 ? "record" : "records"}
                  </h3>
                  <ul aria-labelledby={listId} className="max-h-64 divide-y divide-line overflow-y-auto rounded border border-line">
                    {folder.records.map((record) => (
                      <li key={record} className="flex items-center justify-between py-1 pr-1 pl-3">
                        <span className="num text-[13px]">{record}</span>
                        <Button
                          variant="quiet"
                          disabled={busy || imported.includes(record)}
                          onClick={() =>
                            void submit(() => api.importFromFolder(folder.directory, record, dataset || null), false).then((done) => done && setImported((list) => [...list, record]))
                          }
                        >
                          {imported.includes(record) ? "Imported" : "Import"}
                        </Button>
                      </li>
                    ))}
                  </ul>
                </div>
              </>
            )}
          </>
        )}
        <div ref={messages} className="space-y-4 empty:hidden">
          <ErrorNotice error={error} />
          {notice && <Notice>{notice}</Notice>}
          <Warnings items={warnings} />
        </div>
      </div>
    </Dialog>
  );
}
