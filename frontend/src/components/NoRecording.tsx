import { Plus } from "lucide-react";
import { useWorkspace } from "../hooks/useWorkspace";
import { Button, Empty, Panel } from "./ui";

export function AddRecordingButton({ variant = "secondary" }: { variant?: "primary" | "secondary" }) {
  const { setImportOpen } = useWorkspace();
  return (
    <Button variant={variant} onClick={() => setImportOpen(true)}>
      <Plus size={14} aria-hidden />
      Add recording
    </Button>
  );
}

export function NoRecording() {
  return (
    <Panel>
      <Empty title="No recording yet" action={<AddRecordingButton variant="primary" />}>
        Import a CSV or WFDB recording, or generate a synthetic ECG with a known noise-free waveform.
      </Empty>
    </Panel>
  );
}
