import { BookOpen, Sparkles } from "lucide-react";
import { useAppearanceStore } from "../../store/appearanceStore";

export default function ThemeSwitcher() {
  const theme = useAppearanceStore((state) => state.theme);
  const setTheme = useAppearanceStore((state) => state.setTheme);
  return (
    <div className="themeSwitcher" role="group" aria-label="界面风格">
      <button
        type="button"
        aria-pressed={theme === "classic"}
        title="轻盈 · 原有的柔彩玻璃风格"
        onClick={() => setTheme("classic")}
      >
        <Sparkles size={14} aria-hidden="true" />
        <span>轻盈</span>
      </button>
      <button
        type="button"
        aria-pressed={theme === "scholar"}
        title="书香 · 暖纸与墨色的阅读风格"
        onClick={() => setTheme("scholar")}
      >
        <BookOpen size={14} aria-hidden="true" />
        <span>书香</span>
      </button>
    </div>
  );
}
