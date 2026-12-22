import DOMPurify from "dompurify";
import { marked } from "marked";
import { useMemo } from "react";

marked.setOptions({ gfm: true, breaks: true });

DOMPurify.addHook("afterSanitizeAttributes", (node) => {
  if (node.tagName === "A") {
    node.setAttribute("target", "_blank");
    node.setAttribute("rel", "noopener noreferrer");
  }
});

/** Renders Markdown written by people in the organisation, sanitised. */
export function Markdown({ source, className }: { source: string; className?: string }) {
  const html = useMemo(
    () =>
      DOMPurify.sanitize(marked.parse(source ?? "", { async: false }) as string, {
        FORBID_TAGS: ["style", "iframe", "form", "input", "img"],
        FORBID_ATTR: ["style"],
      }),
    [source],
  );
  return <div className={`md ${className ?? ""}`} dangerouslySetInnerHTML={{ __html: html }} />;
}

/** Plain text with line breaks kept, for replies that came in by email. */
export function PlainText({ text }: { text: string }) {
  return <div className="plain">{text}</div>;
}
