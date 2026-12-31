import { useEffect, useState } from "react";
import { NavLink, useLocation, useParams } from "react-router-dom";
import { Markdown } from "../components/Markdown";
import { DIRECTION, MetricExplanation } from "../components/MetricTable";
import { Formula, TechnicalNotes } from "../components/Technical";
import { Details, Empty, ErrorNotice, Facts, Loading, PageHeader, Panel, Tabs, Tag } from "../components/ui";
import { useRequest } from "../hooks/useRequest";
import { useWorkspace } from "../hooks/useWorkspace";
import { api } from "../services/api";
import { IndicatorNotes } from "./SignalQuality";

type Section = "algorithms" | "noise" | "metrics" | "quality" | "datasets";

function Item({ name, tags, children }: { name: string; tags?: React.ReactNode; children: React.ReactNode }) {
  return (
    <div className="border-b border-line px-4 py-3 last:border-b-0">
      <Details summary={<span className="inline-flex flex-wrap items-center gap-2 text-ink"><span className="font-medium">{name}</span>{tags}</span>}>{children}</Details>
    </div>
  );
}

/** Reference generated from the installed engine, so that it always matches the code. */
function Reference() {
  const { catalogue } = useWorkspace();
  const [section, setSection] = useState<Section>("algorithms");
  if (!catalogue) return <Loading />;
  return (
    <div className="space-y-4">
      <PageHeader title="Reference" lead="Every algorithm, noise model, metric and indicator of the installed engine, including extensions." />
      <Tabs
        label="Section"
        value={section}
        options={[
          { value: "algorithms", label: "Algorithms" },
          { value: "noise", label: "Noise models" },
          { value: "metrics", label: "Metrics" },
          { value: "quality", label: "Quality indicators" },
          { value: "datasets", label: "Datasets" },
        ]}
        onChange={setSection}
      />
      <Panel flush>
        {section === "algorithms" &&
          catalogue.algorithms.map((item) => (
            <Item key={item.id} name={item.name} tags={<><Tag>{item.category}</Tag>{item.requires_reference && <Tag tone="warning">Needs a reference</Tag>}{item.superseded_by.length > 0 && <Tag tone="warning" title="Kept so that old experiments can be repeated.">Superseded</Tag>}</>}>
              <TechnicalNotes doc={item.documentation} version={item.version} />
              <Parameters items={item.parameters} />
            </Item>
          ))}
        {section === "noise" &&
          catalogue.noise_models.map((item) => (
            <Item key={item.id} name={item.name}>
              <TechnicalNotes doc={item.documentation} version={item.version} />
              <Parameters items={item.parameters} />
            </Item>
          ))}
        {section === "metrics" &&
          catalogue.metrics.map((item) => (
            <Item key={item.id} name={item.name} tags={<Tag>{DIRECTION[item.better]}</Tag>}>
              <MetricExplanation metric={item} />
              <p className="mt-2 text-[13px] text-ink-2">Requires {{ reference: "a clean reference", beats: "beat annotations", "reference+beats": "a clean reference and beat annotations", nothing: "nothing" }[item.requires]}.</p>
            </Item>
          ))}
        {section === "quality" &&
          catalogue.quality_features.map((item) => (
            <Item key={item.id} name={item.name}>
              <div className="max-w-[80ch] space-y-1.5 text-[13px] text-ink-2">
                <div className="overflow-x-auto text-ink"><Formula tex={item.formula} block /></div>
                <IndicatorNotes info={item} />
              </div>
            </Item>
          ))}
        {section === "datasets" &&
          catalogue.datasets.map((item) => (
            <Item key={item.id} name={`${item.name} ${item.version}`}>
              <Facts
                items={[
                  ["Contents", item.contents],
                  ["Size", `${item.size_mb} MB`],
                  ["Access", item.access],
                  ["Licence", item.licence],
                  ["Page", <a href={item.url} target="_blank" rel="noreferrer" className="text-accent underline underline-offset-2">{item.url}</a>],
                  ["DOI", item.doi],
                  ["Cite", item.citation],
                  ["Notes", <ul className="list-disc space-y-1 pl-4">{item.notes.map((note) => <li key={note}>{note}</li>)}</ul>],
                ]}
              />
            </Item>
          ))}
      </Panel>
    </div>
  );
}

function Parameters({ items }: { items: { name: string; label: string; unit: string; default: unknown; description: string }[] }) {
  if (items.length === 0) return null;
  return (
    <div className="mt-3 overflow-x-auto">
      <table className="w-full text-[13px]">
        <thead>
          <tr className="border-b border-line text-left text-xs text-ink-3">
            <th scope="col" className="py-1 pr-3 font-medium">Parameter</th>
            <th scope="col" className="px-3 py-1 font-medium">Default</th>
            <th scope="col" className="py-1 pl-3 font-medium">Meaning</th>
          </tr>
        </thead>
        <tbody>
          {items.map((item) => (
            <tr key={item.name} className="border-b border-line/60 align-top last:border-b-0">
              <td className="py-1.5 pr-3 whitespace-nowrap">{item.label} <span className="num block text-xs text-ink-3">{item.name}</span></td>
              <td className="num px-3 py-1.5 whitespace-nowrap">{item.default === null ? "automatic" : String(item.default)} {item.default !== null && item.unit}</td>
              <td className="py-1.5 pl-3 text-ink-2">{item.description}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Guide({ slug }: { slug: string }) {
  const page = useRequest(slug, () => api.document(slug));
  const { hash, key } = useLocation();
  // The section exists only after the page has been loaded. `key` changes with every click.
  useEffect(() => {
    if (page.data && hash) document.getElementById(decodeURIComponent(hash.slice(1)))?.scrollIntoView?.();
  }, [page.data, hash, key]);
  return (
    <>
      <ErrorNotice error={page.error} />
      {page.data ? <Markdown>{page.data.content}</Markdown> : page.loading && <Loading />}
    </>
  );
}

export default function Documentation() {
  const { slug } = useParams();
  const documents = useRequest("documents", () => api.documents());
  const list = documents.data ?? [];
  const current = slug ?? list[0]?.slug;
  const entries = [...list.map((item) => ({ slug: item.slug, title: item.title })), { slug: "reference", title: "Reference" }];
  const title = entries.find((item) => item.slug === current)?.title ?? "Documentation";
  useEffect(() => {
    document.title = `${title} · CardioSignal`;
  }, [title]);
  return (
    <div className="grid items-start gap-6 lg:grid-cols-[230px_minmax(0,1fr)]">
      <nav aria-label="Documentation" className="lg:sticky lg:top-18">
        <ul className="space-y-0.5">
          {entries.map((item) => (
            <li key={item.slug}>
              <NavLink to={`/documentation/${item.slug}`} className={`block rounded px-2.5 py-1.5 text-[13px] ${item.slug === current ? "bg-accent-soft font-medium text-accent" : "text-ink-2 hover:bg-raised hover:text-ink"}`}>
                {item.title}
              </NavLink>
            </li>
          ))}
        </ul>
      </nav>
      <div className="min-w-0">
        <ErrorNotice error={documents.error} />
        {current === "reference" ? <Reference /> : current ? <Guide key={current} slug={current} /> : documents.loading ? <Loading /> : <Empty title="No documents">The documentation folder is empty.</Empty>}
      </div>
    </div>
  );
}
