import ReactMarkdown from "react-markdown";
import { Link } from "react-router-dom";
import rehypeKatex from "rehype-katex";
import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";

/** Local documentation. Raw HTML in the source is not rendered. */
export function Markdown({ children }: { children: string }) {
  return (
    <div className="prose">
      <ReactMarkdown
        remarkPlugins={[remarkGfm, remarkMath]}
        rehypePlugins={[rehypeKatex]}
        components={{
          a: ({ href = "", children: text }) => {
            // Links between documents work both here and in a text editor.
            const page = /^(?:\.\/)?([a-z_]+)\.md(#.*)?$/.exec(href);
            if (page) return <Link to={`/documentation/${page[1]}`}>{text}</Link>;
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
