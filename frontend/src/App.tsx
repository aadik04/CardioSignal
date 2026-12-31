import { lazy } from "react";
import { createBrowserRouter, RouterProvider } from "react-router-dom";
import { Empty, Panel } from "./components/ui";
import { WorkspaceProvider } from "./hooks/useWorkspace";
import { AppShell } from "./layouts/AppShell";
import { AdaptiveProcessing } from "./pages/AdaptiveProcessing";
import { ExperimentCenter } from "./pages/ExperimentCenter";
import { FilteringLab } from "./pages/FilteringLab";
import { NoiseLab } from "./pages/NoiseLab";
import { Overview } from "./pages/Overview";
import { Results } from "./pages/Results";
import { SettingsPage } from "./pages/SettingsPage";
import { SignalExplorer } from "./pages/SignalExplorer";
import { SignalQuality } from "./pages/SignalQuality";

const Documentation = lazy(() => import("./pages/Documentation"));

function NotFound() {
  return (
    <Panel>
      <Empty title="Page not found">Choose a page from the navigation.</Empty>
    </Panel>
  );
}

export const routes = [
  {
    element: <AppShell />,
    children: [
      { path: "/", element: <Overview /> },
      { path: "/signals", element: <SignalExplorer /> },
      { path: "/noise", element: <NoiseLab /> },
      { path: "/filtering", element: <FilteringLab /> },
      { path: "/adaptive", element: <AdaptiveProcessing /> },
      { path: "/quality", element: <SignalQuality /> },
      { path: "/experiments", element: <ExperimentCenter /> },
      { path: "/results/:id?", element: <Results /> },
      { path: "/documentation/:slug?", element: <Documentation /> },
      { path: "/settings", element: <SettingsPage /> },
      { path: "*", element: <NotFound /> },
    ],
  },
];

export function App() {
  return (
    <WorkspaceProvider>
      <RouterProvider router={createBrowserRouter(routes)} />
    </WorkspaceProvider>
  );
}
