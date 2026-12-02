import type { Components } from "react-markdown";
import InteractiveFence from "./InteractiveFence";

export function createInteractiveMarkdownComponents(extra?: Components): Components {
  return {...extra, pre: InteractiveFence};
}
