import { render } from "@testing-library/react";
import { createMemoryRouter, RouterProvider } from "react-router-dom";
import { routes } from "../App";
import { WorkspaceProvider } from "../hooks/useWorkspace";

/** Render the whole application at an address. */
export function renderApp(address = "/") {
  const router = createMemoryRouter(routes, { initialEntries: [address] });
  render(
    <WorkspaceProvider>
      <RouterProvider router={router} />
    </WorkspaceProvider>,
  );
  return router;
}
