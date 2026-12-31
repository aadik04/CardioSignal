import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { afterEach, beforeEach, vi } from "vitest";

// Plotly needs a real canvas. Tests check the data that charts receive, not the drawing.
vi.mock("plotly.js-dist-min", () => ({
  default: {
    react: vi.fn(async (node: HTMLElement & { on?: unknown }) => {
      node.on = vi.fn();
    }),
    purge: vi.fn(),
    Plots: { resize: vi.fn() },
  },
}));

class NoResizeObserver {
  observe() {}
  unobserve() {}
  disconnect() {}
}
vi.stubGlobal("ResizeObserver", NoResizeObserver);
window.scrollTo = () => undefined;

// jsdom has the dialog element but not its methods.
HTMLDialogElement.prototype.showModal = function showModal() {
  this.setAttribute("open", "");
};
HTMLDialogElement.prototype.close = function close() {
  this.removeAttribute("open");
};

beforeEach(() => localStorage.clear());
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.stubGlobal("ResizeObserver", NoResizeObserver);
});
