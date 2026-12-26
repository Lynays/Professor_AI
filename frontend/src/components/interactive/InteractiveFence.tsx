import { useContext } from "react";
import { VisualManifest } from "./visualContext";
import type { Components } from "react-markdown";
import type { Element, RootContent } from "hast";
import InteractiveBlock from "./InteractiveBlock";
import InteractiveVisual from "./InteractiveVisual";
import CodeBlock from "../markdown/CodeBlock";

function extractText(node: Element | RootContent): string {
  if (node.type === "text") return node.value;
  if ("children" in node && Array.isArray(node.children)) {
    return node.children.map(extractText).join("");
  }
  return "";
}

function inspectCodeFence(node?: Element): { lang: string; code: string } | null {
  if (!node || !Array.isArray(node.children)) return null;
  const codeNode = node.children.find(
    (child): child is Element =>
      child.type === "element" && child.tagName === "code",
  );
  if (!codeNode) return null;
  const rawClassName: unknown = codeNode.properties?.className;
  const classes: string[] = Array.isArray(rawClassName)
    ? rawClassName.map(String)
    : typeof rawClassName === "string"
      ? rawClassName.split(/\s+/)
      : [];
  const langClass = classes.find((cls) => cls.startsWith("language-"));
  const lang = langClass ? langClass.slice("language-".length).toLowerCase() : "";
  return {
    lang,
    code: extractText(codeNode).replace(/\n$/, ""),
  };
}

const InteractiveFence: NonNullable<Components["pre"]> = ({ node, children, ...props }) => {
  const blocks = useContext(VisualManifest);
  const fence = inspectCodeFence(node);
  if (!fence) return <pre {...props}>{children}</pre>;

  if (
    fence.lang !== "interactive-block" &&
    fence.lang !== "interactive-visual" &&
    fence.lang !== "interactive"
  ) {
    return <CodeBlock language={fence.lang} code={fence.code} />;
  }

  const native =
    fence.lang === "interactive-block" ||
    (fence.lang === "interactive" && fence.code.trimStart().startsWith("{"));
  // mdast end positions are exclusive. An unclosed fence may end at column 1 of the next line.
  const end = node?.position?.end;
  const endLine = end && end.line - (end.column === 1 ? 1 : 0);
  const block = blocks.find(
    (item) =>
      item.start_line === node?.position?.start.line &&
      item.end_line === endLine &&
      item.kind === (native ? "block" : "visual"),
  );
  const key = block?.source.block_id ?? fence.code;
  return native ? (
    <InteractiveBlock key={key} code={fence.code} block={block} />
  ) : (
    <InteractiveVisual key={key} code={fence.code} block={block} />
  );
};

export default InteractiveFence;
