import katex from "katex";
import { useMemo } from "react";
import type { TechnicalDoc } from "../types/api";

export function Formula({ tex, block = false }: { tex: string; block?: boolean }) {
  const html = useMemo(
    () => katex.renderToString(tex, { displayMode: block, throwOnError: false, strict: "ignore" }),
    [tex, block],
  );
  // KaTeX escapes its input, and formulas come from the local engine source.
  return <span className={block ? "block" : ""} dangerouslySetInnerHTML={{ __html: html }} />;
}

function List({ title, items }: { title: string; items: string[] }) {
  if (items.length === 0) return null;
  return (
    <div>
      <h4 className="mb-1 text-xs font-medium text-ink-3">{title}</h4>
      <ul className="list-disc space-y-1 pl-4">
        {items.map((item) => (
          <li key={item}>{item}</li>
        ))}
      </ul>
    </div>
  );
}

/** The documentation every algorithm and noise model carries. */
export function TechnicalNotes({ doc, version }: { doc: TechnicalDoc; version?: string }) {
  return (
    <div className="space-y-3 text-[13px] text-ink-2">
      <p>{doc.principle}</p>
      <div className="overflow-x-auto text-ink">
        <Formula tex={doc.formula} block />
      </div>
      {doc.properties.map((item) => (
        <div key={item.label}>
          <h4 className="mb-1 text-xs font-medium text-ink-3">{item.label}</h4>
          <p>{item.text}</p>
        </div>
      ))}
      <List title="Assumptions" items={doc.assumptions} />
      <List title="Known limitations" items={doc.limitations} />
      <div>
        <h4 className="mb-1 text-xs font-medium text-ink-3">Input</h4>
        <p>{doc.inputs}</p>
      </div>
      <div>
        <h4 className="mb-1 text-xs font-medium text-ink-3">Implementation{version ? `, version ${version}` : ""}</h4>
        <p>{doc.implementation}</p>
      </div>
      <List title="References" items={doc.references} />
    </div>
  );
}
