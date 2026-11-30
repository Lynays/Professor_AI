import type { Components } from "react-markdown";
import type { Element, RootContent } from "hast";
import InteractiveBlock from "./InteractiveBlock";
import InteractiveVisual from "./InteractiveVisual";

function extractText(node: Element | RootContent): string {
  if (node.type === "text") return node.value;
  if ("children" in node && Array.isArray(node.children)) {
    return node.children.map(extractText).join("");
  }
  return "";
}

function getInteractiveFence(
  node?: Element,
): { lang: "interactive-block" | "interactive-visual" | "interactive"; code: string } | null {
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
  if (!langClass) return null;
  const lang = langClass.slice("language-".length).toLowerCase();
  if (
    lang !== "interactive-block" &&
    lang !== "interactive-visual" &&
    lang !== "interactive"
  ) {
    return null;
  }
  return {
    lang,
    code: extractText(codeNode).replace(/\n$/, ""),
  };
}

export function createInteractiveMarkdownComponents(
  extra?: Components,
): Components {
  return {
    ...extra,
    pre({ node, children, ...props }) {
      const fence = getInteractiveFence(node as Element | undefined);
      if (!fence) {
        return <pre {...props}>{children}</pre>;
      }
      if (fence.lang === "interactive-block") {
        return <InteractiveBlock code={fence.code} />;
      }
      if (fence.lang === "interactive-visual") {
        return <InteractiveVisual code={fence.code} />;
      }
      // Catch-all alias `interactive`: JSON object -> native block, HTML/SVG -> visual sandbox.
      if (fence.code.trimStart().startsWith("{")) {
        return <InteractiveBlock code={fence.code} />;
      }
      return <InteractiveVisual code={fence.code} />;
    },
  };
}
