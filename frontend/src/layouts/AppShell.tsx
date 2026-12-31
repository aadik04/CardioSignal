import { AudioWaveform, BookOpen, ChartColumn, FlaskConical, Gauge, LayoutDashboard, Settings, SlidersHorizontal, Waves, Workflow } from "lucide-react";
import { Suspense, useEffect } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigationType } from "react-router-dom";
import { ErrorBoundary } from "../components/ErrorBoundary";
import { ImportDialog } from "../components/ImportDialog";
import { Loading, Notice } from "../components/ui";
import { useWorkspace } from "../hooks/useWorkspace";
import { seconds } from "../utils/format";

const PAGES = [
  { to: "/", label: "Overview", icon: LayoutDashboard },
  { to: "/signals", label: "Signal Explorer", icon: AudioWaveform },
  { to: "/noise", label: "Noise Laboratory", icon: Waves },
  { to: "/filtering", label: "Filtering Laboratory", icon: SlidersHorizontal },
  { to: "/adaptive", label: "Adaptive Processing", icon: Workflow },
  { to: "/quality", label: "Signal Quality", icon: Gauge },
  { to: "/experiments", label: "Experiment Center", icon: FlaskConical },
  { to: "/results", label: "Results and Comparisons", icon: ChartColumn },
  { to: "/documentation", label: "Documentation", icon: BookOpen },
  { to: "/settings", label: "Settings", icon: Settings },
];

function Sidebar() {
  return (
    <nav aria-label="Main" className="sticky top-0 flex h-screen w-13 shrink-0 flex-col border-r border-line bg-panel xl:w-58">
      <Link to="/" className="flex h-12 items-center gap-2.5 border-b border-line px-3.5 font-semibold tracking-tight xl:px-4">
        <img src="/icon.svg" alt="" className="size-5 shrink-0" />
        <span className="max-xl:sr-only">CardioSignal</span>
      </Link>
      <ul className="flex-1 space-y-0.5 overflow-y-auto p-2">
        {PAGES.map(({ to, label, icon: Icon }) => (
          <li key={to}>
            <NavLink
              to={to}
              end={to === "/"}
              title={label}
              className={({ isActive }) =>
                `flex h-9 items-center gap-2.5 rounded px-2.5 text-[13px] transition-colors ${isActive ? "bg-accent-soft font-medium text-accent" : "text-ink-2 hover:bg-raised hover:text-ink"}`
              }
            >
              <Icon size={16} className="shrink-0" aria-hidden />
              <span className="max-xl:sr-only">{label}</span>
            </NavLink>
          </li>
        ))}
      </ul>
      <p className="border-t border-line px-4 py-3 text-xs text-ink-3 max-xl:sr-only">For research and education. Not clinically validated, not for diagnosis.</p>
    </nav>
  );
}

function Status({ tone, children }: { tone: "good" | "bad" | "warn" | "idle"; children: React.ReactNode }) {
  const colour = { good: "bg-good", bad: "bg-bad", warn: "bg-warn", idle: "bg-ink-3" }[tone];
  return (
    <span className="inline-flex items-center gap-1.5 whitespace-nowrap">
      <span aria-hidden className={`size-2 rounded-full ${colour}`} />
      {children}
    </span>
  );
}

function ExperimentStatusLine() {
  const { experiments } = useWorkspace();
  const active = experiments.find((item) => item.status === "running") ?? experiments.find((item) => item.status === "queued");
  if (active)
    return (
      <Status tone="warn">
        {active.status === "queued" ? "Queued" : `Running ${active.finished_runs}/${active.total_runs}`}
      </Status>
    );
  return <Status tone="idle">{experiments.length === 0 ? "No experiments" : "No experiment running"}</Status>;
}

function TopBar() {
  const { project, recording, recordings, selection, selectRecording, online } = useWorkspace();
  const channel = recording?.channels[selection?.channel ?? 0];
  return (
    <div className="sticky top-0 z-20 flex min-h-12 flex-wrap items-center gap-x-5 gap-y-1 border-b border-line bg-panel px-4 py-1.5 text-[13px]">
      <span className="max-w-56 truncate font-medium max-md:hidden" title={project?.name}>
        {project?.name ?? "CardioSignal"}
      </span>
      {recordings.length > 0 ? (
        <label className="flex min-w-0 items-center gap-2">
          <span className="text-ink-3 max-md:sr-only">Recording</span>
          <select
            className="field max-w-64 truncate"
            style={{ width: "auto" }}
            value={recording?.id ?? ""}
            onChange={(event) => {
              const next = recordings.find((item) => item.id === event.target.value);
              if (next) selectRecording(next);
            }}
          >
            {recordings.map((item) => (
              <option key={item.id} value={item.id}>
                {item.name}
                {item.origin === "synthetic" ? " (synthetic)" : ""}
              </option>
            ))}
          </select>
        </label>
      ) : (
        <span className="text-ink-2">No recording</span>
      )}
      {recording && selection && (
        <span className="text-ink-2 max-lg:hidden">
          {channel?.name}, {seconds(selection.start_s)} to {seconds(selection.end_s ?? recording.duration_s)}
        </span>
      )}
      <span className="flex-1" />
      <Link to="/experiments" className="text-ink-2 hover:text-ink max-sm:hidden">
        <ExperimentStatusLine />
      </Link>
      <span className="text-ink-2" role="status">
        {online === null ? <Status tone="idle">Connecting</Status> : online ? <Status tone="good">Backend connected</Status> : <Status tone="bad">Backend offline</Status>}
      </span>
      <Link to="/settings" aria-label="Settings" title="Settings" className="inline-flex size-8 items-center justify-center rounded text-ink-2 hover:bg-raised hover:text-ink">
        <Settings size={16} aria-hidden />
      </Link>
    </div>
  );
}

export function AppShell() {
  const { online, catalogue, importOpen, setImportOpen } = useWorkspace();
  const { pathname } = useLocation();
  const navigation = useNavigationType();
  // A new page starts at its top. The browser restores the position for Back and Forward.
  useEffect(() => {
    if (navigation !== "POP") window.scrollTo({ top: 0 });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pathname]);
  return (
    <div className="flex min-h-screen">
      <Sidebar />
      <div className="min-w-0 flex-1">
        <TopBar />
        <main className="mx-auto max-w-[1680px] p-4 lg:p-6">
          {online === false && (
            <div className="mb-4">
              <Notice kind="error">
                The backend is not running, so nothing can be computed. Start it in the project folder:
                <code className="num mt-1 block text-xs">.venv/bin/python -m uvicorn backend.app.main:app --port 8765</code>
              </Notice>
            </div>
          )}
          {catalogue ? (
            <ErrorBoundary key={pathname}>
              <Suspense fallback={<Loading />}>
                <Outlet />
              </Suspense>
            </ErrorBoundary>
          ) : (
            online !== false && <Loading>Connecting to the backend</Loading>
          )}
        </main>
      </div>
      <ImportDialog open={importOpen} onClose={() => setImportOpen(false)} />
    </div>
  );
}
