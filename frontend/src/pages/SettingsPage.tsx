import { EvaluationEditor } from "../components/EvaluationEditor";
import { Facts, PageHeader, Panel, Tabs } from "../components/ui";
import { setTheme, useTheme } from "../hooks/useTheme";
import { useWorkspace } from "../hooks/useWorkspace";

export function SettingsPage() {
  const { health } = useWorkspace();
  const theme = useTheme();
  return (
    <>
      <PageHeader title="Settings" lead="Display and evaluation settings are kept in this browser. Recordings and experiments are kept in the project folder." />
      <div className="grid items-start gap-4 lg:grid-cols-2">
        <Panel title="Appearance">
          <Tabs label="Theme" value={theme} options={[{ value: "dark", label: "Dark" }, { value: "light", label: "Light" }]} onChange={setTheme} />
        </Panel>
        <Panel title="Evaluation conventions">
          <div className="space-y-3">
            <p className="text-[13px] text-ink-2">Used by the laboratories and by new experiments. Finished experiments keep the conventions they were run with.</p>
            <EvaluationEditor />
          </div>
        </Panel>
        <Panel title="Software">
          {health && (
            <Facts
              items={[
                ["CardioSignal", health.version],
                ["Data folder", <span className="num text-xs">{health.data_folder}</span>],
                ["Extensions", health.plugins.length > 0 ? health.plugins.join(", ") : "None installed"],
                ...Object.entries(health.environment).map(([name, value]): [string, React.ReactNode] => [name.replaceAll("_", " "), <span className="num text-xs">{value}</span>]),
              ]}
            />
          )}
        </Panel>
        <Panel title="Privacy">
          <p className="text-[13px] text-ink-2">
            All processing runs on this computer. The backend answers only to this application, and no recording is sent anywhere. Remove names and other identifiers from files before you import them.
          </p>
        </Panel>
      </div>
    </>
  );
}
