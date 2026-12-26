import { create } from "zustand";

export type Appearance = "cashmere" | "obsidian";
export type ReadingSize = "sm" | "md" | "lg";

export const APPEARANCE_KEY = "professorai-appearance-v1";
export const READING_SIZE_KEY = "professorai-reading-size-v1";

function normalizeTheme(value: string | null): Appearance {
  return value === "obsidian" ? "obsidian" : "cashmere";
}

function normalizeReadingSize(value: string | null): ReadingSize {
  if (value === "sm" || value === "lg") return value;
  return "md";
}

export function readAppearance(): Appearance {
  try {
    return normalizeTheme(window.localStorage.getItem(APPEARANCE_KEY));
  } catch {
    return "cashmere";
  }
}

export function readReadingSize(): ReadingSize {
  try {
    return normalizeReadingSize(window.localStorage.getItem(READING_SIZE_KEY));
  } catch {
    return "md";
  }
}

function applyAppearance(theme: Appearance) {
  document.documentElement.dataset.theme = theme;
}

function applyReadingSize(size: ReadingSize) {
  document.documentElement.dataset.readingSize = size;
}

interface AppearanceStore {
  theme: Appearance;
  readingSize: ReadingSize;
  setTheme: (theme: Appearance) => void;
  setReadingSize: (size: ReadingSize) => void;
}

export const useAppearanceStore = create<AppearanceStore>((set) => ({
  theme: readAppearance(),
  readingSize: readReadingSize(),
  setTheme: (theme) => {
    const next = normalizeTheme(theme);
    applyAppearance(next);
    set({ theme: next });
    try {
      window.localStorage.setItem(APPEARANCE_KEY, next);
    } catch {
      // Storage can be unavailable in private/restricted contexts; switching still works.
    }
  },
  setReadingSize: (size) => {
    const next = normalizeReadingSize(size);
    applyReadingSize(next);
    set({ readingSize: next });
    try {
      window.localStorage.setItem(READING_SIZE_KEY, next);
    } catch {
      // Storage can be unavailable in private/restricted contexts; switching still works.
    }
  },
}));

applyAppearance(useAppearanceStore.getState().theme);
applyReadingSize(useAppearanceStore.getState().readingSize);

window.addEventListener("storage", (event) => {
  if (event.key === APPEARANCE_KEY || event.key === null) {
    const theme = normalizeTheme(event.newValue);
    applyAppearance(theme);
    useAppearanceStore.setState({ theme });
  }
  if (event.key === READING_SIZE_KEY || event.key === null) {
    const readingSize = normalizeReadingSize(event.newValue);
    applyReadingSize(readingSize);
    useAppearanceStore.setState({ readingSize });
  }
});
