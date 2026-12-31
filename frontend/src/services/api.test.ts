import { expect, it, vi } from "vitest";
import { fakeBackend, Problem } from "../test/backend";
import { api, ApiError, query } from "./api";

it("passes on the explanation of the backend", async () => {
  fakeBackend({ "GET /recordings": new Problem(422, "The upper cutoff must be below 180 Hz.") });
  await expect(api.recordings()).rejects.toMatchObject({ message: "The upper cutoff must be below 180 Hz.", status: 422, code: "test" });
});

it("explains an unreachable backend", async () => {
  vi.stubGlobal("fetch", () => Promise.reject(new TypeError("Failed to fetch")));
  await expect(api.recordings()).rejects.toMatchObject({ code: "offline" });
});

it("treats the empty answer of the development proxy as unreachable", async () => {
  vi.stubGlobal("fetch", async () => new Response("", { status: 502 }));
  await expect(api.recordings()).rejects.toMatchObject({ code: "offline", status: 502 });
});

it("does not mistake a failing backend for a missing one", async () => {
  vi.stubGlobal("fetch", async () => new Response("Internal Server Error", { status: 500 }));
  await expect(api.recordings()).rejects.toMatchObject({ code: "bad_response", status: 500 });
});

it("does not turn a cancelled request into an error message", async () => {
  vi.stubGlobal("fetch", () => Promise.reject(new DOMException("aborted", "AbortError")));
  await expect(api.recordings()).rejects.not.toBeInstanceOf(ApiError);
});

it("builds query strings without empty values", () => {
  expect(query({ a: 0, b: null, c: undefined, d: ["x y", "z"], e: false })).toBe("?a=0&d=x+y&d=z&e=false");
  expect(query({ a: null })).toBe("");
  expect(api.segmentUrl("rec", 0, null)).toBe("/api/recordings/rec/export?start_s=0");
});

it("sends only the CSV options that were given", async () => {
  const calls = fakeBackend({ "POST /recordings/csv": {} });
  await api.importCsv(new File(["1"], "a.csv"), { fs: " 250 ", time_unit: "", units: " " });
  const form = calls[0]!.body as FormData;
  expect([...form.keys()]).toEqual(["file", "fs"]);
  expect(form.get("fs")).toBe("250");
});
