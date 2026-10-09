import { create } from "zustand";

export type Appearance = "classic" | "scholar";
export const APPEARANCE_KEY = "professorai-appearance-v1";

function normalize(value: string | null): Appearance {
  return value === "scholar" ? "scholar" : "classic";
}

export function readAppearance(): Appearance {
  try {
    return normalize(window.localStorage.getItem(APPEARANCE_KEY));
  } catch {
    return "classic";
  }
}

function applyAppearance(theme: Appearance) {
  document.documentElement.dataset.theme = theme;
}

interface AppearanceStore {
  theme: Appearance;
  setTheme: (theme: Appearance) => void;
}

export const useAppearanceStore = create<AppearanceStore>((set) => ({
  theme: readAppearance(),
  setTheme: (theme) => {
    applyAppearance(theme);
    set({ theme });
    try {
      window.localStorage.setItem(APPEARANCE_KEY, theme);
    } catch {
      // Storage can be unavailable in private/restricted contexts; switching still works.
    }
  },
}));

applyAppearance(useAppearanceStore.getState().theme);
window.addEventListener("storage", (event) => {
  if (event.key !== APPEARANCE_KEY && event.key !== null) return;
  const theme = normalize(event.newValue);
  applyAppearance(theme);
  useAppearanceStore.setState({ theme });
});
