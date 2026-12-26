declare module "react-syntax-highlighter/dist/esm/prism-light" {
  import type { CSSProperties, FC, ReactNode } from "react";

  interface SyntaxHighlighterProps {
    language?: string;
    children: string | string[];
    useInlineStyles?: boolean;
    customStyle?: CSSProperties;
    codeTagProps?: Record<string, unknown>;
    PreTag?: string | FC<{ children?: ReactNode }>;
    CodeTag?: string | FC<{ children?: ReactNode }>;
  }

  type PrismLightComponent = FC<SyntaxHighlighterProps> & {
    registerLanguage: (name: string, language: unknown) => void;
  };

  const PrismLight: PrismLightComponent;
  export default PrismLight;
}

declare module "react-syntax-highlighter/dist/esm/languages/prism/*" {
  const language: unknown;
  export default language;
}
