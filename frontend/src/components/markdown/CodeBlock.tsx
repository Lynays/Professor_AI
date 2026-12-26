import { useState } from "react";
import { Check, Copy } from "lucide-react";
import PrismLight from "react-syntax-highlighter/dist/esm/prism-light";
import python from "react-syntax-highlighter/dist/esm/languages/prism/python";
import javascript from "react-syntax-highlighter/dist/esm/languages/prism/javascript";
import typescript from "react-syntax-highlighter/dist/esm/languages/prism/typescript";
import tsx from "react-syntax-highlighter/dist/esm/languages/prism/tsx";
import jsx from "react-syntax-highlighter/dist/esm/languages/prism/jsx";
import sql from "react-syntax-highlighter/dist/esm/languages/prism/sql";
import bash from "react-syntax-highlighter/dist/esm/languages/prism/bash";
import json from "react-syntax-highlighter/dist/esm/languages/prism/json";
import css from "react-syntax-highlighter/dist/esm/languages/prism/css";
import markup from "react-syntax-highlighter/dist/esm/languages/prism/markup";
import c from "react-syntax-highlighter/dist/esm/languages/prism/c";
import cpp from "react-syntax-highlighter/dist/esm/languages/prism/cpp";
import java from "react-syntax-highlighter/dist/esm/languages/prism/java";
import go from "react-syntax-highlighter/dist/esm/languages/prism/go";
import rust from "react-syntax-highlighter/dist/esm/languages/prism/rust";
import yaml from "react-syntax-highlighter/dist/esm/languages/prism/yaml";
import latex from "react-syntax-highlighter/dist/esm/languages/prism/latex";
import markdown from "react-syntax-highlighter/dist/esm/languages/prism/markdown";

const registered: Record<string, unknown> = {
  python,
  py: python,
  javascript,
  js: javascript,
  typescript,
  ts: typescript,
  tsx,
  jsx,
  sql,
  bash,
  sh: bash,
  shell: bash,
  json,
  css,
  html: markup,
  xml: markup,
  markup,
  c,
  cpp,
  "c++": cpp,
  java,
  go,
  rust,
  rs: rust,
  yaml,
  yml: yaml,
  latex,
  tex: latex,
  markdown,
  md: markdown,
};

for (const [name, grammar] of Object.entries(registered)) {
  PrismLight.registerLanguage(name, grammar);
}

interface Props {
  language?: string;
  code: string;
}

export default function CodeBlock({ language, code }: Props) {
  const [copied, setCopied] = useState(false);
  const normalized = (language || "").toLowerCase();
  const prismLang = normalized && normalized in registered ? normalized : undefined;

  async function handleCopy() {
    try {
      await navigator.clipboard?.writeText(code);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1800);
    } catch {
      // Clipboard may be unavailable in restricted contexts.
    }
  }

  return (
    <div className="codeBlockFrame">
      <div className="codeBlockHeader">
        <span className="codeBlockLang">{normalized || "code"}</span>
        <button
          type="button"
          className={`codeCopyBtn${copied ? " isCopied" : ""}`}
          aria-label="复制代码"
          onClick={() => void handleCopy()}
        >
          {copied ? <Check size={13} /> : <Copy size={13} />}
          <span>{copied ? "已复制" : "复制代码"}</span>
        </button>
      </div>
      {prismLang ? (
        <PrismLight language={prismLang} useInlineStyles={false}>
          {code}
        </PrismLight>
      ) : (
        <pre>
          <code>{code}</code>
        </pre>
      )}
    </div>
  );
}
