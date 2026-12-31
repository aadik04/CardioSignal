import ReactMarkdown from "react-markdown";
import { isValidElement, type ReactNode } from "react";
import { Link } from "react-router-dom";
import rehypeKatex from "rehype-katex";
import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";

function plainText(node: ReactNode): string {
  if (typeof node === "string" || typeof node === "number") return String(node);
  if (Array.isArray(node)) return node.map(plainText).join("");
  return isValidElement<{ children?: ReactNode }>(node) ? plainText(node.props.children) : "";
}

/** Anchor of a heading, by the rule that code hosts and editors use for Markdown. */
export function headingId(content: ReactNode): string {
  return plainText(content)
    .trim()
    .toLowerCase()
    .replace(/[^\p{L}\p{N}\s_-]/gu, "")
    .replace(/\s/g, "-");
}

/** Local documentation. Raw HTML in the source is not rendered. */
export function Markdown({ children }: { children: string }) {
  return (
    <div className="prose">
      <ReactMarkdown
        remarkPlugins={[remarkGfm, remarkMath]}
        rehypePlugins={[rehypeKatex]}
        components={{
          h2: ({ children: text }) => <h2 id={headingId(text)}>{text}</h2>,
          h3: ({ children: text }) => <h3 id={headingId(text)}>{text}</h3>,
          h4: ({ children: text }) => <h4 id={headingId(text)}>{text}</h4>,
          a: ({ href = "", children: text }) => {
            // Links between documents work both here and in a text editor.
            const page = /^(?:\.\/)?([a-z_]+)\.md(#.*)?$/.exec(href);
            if (page) return <Link to={`/documentation/${page[1]}${page[2] ?? ""}`}>{text}</Link>;
            if (href.startsWith("#")) return <Link to={href}>{text}</Link>;
            return /^https?:/.test(href) ? (
              <a href={href} target="_blank" rel="noreferrer">
                {text}
              </a>
            ) : (
              <span>{text}</span>
            );
          },
        }}
      >
        {children}
      </ReactMarkdown>
    </div>
  );
}
