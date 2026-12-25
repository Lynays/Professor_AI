import { useAppearanceStore } from "../../store/appearanceStore";

export default function ThemeSwitcher({ compact = false }: { compact?: boolean }) {
  const theme = useAppearanceStore((state) => state.theme);
  const setTheme = useAppearanceStore((state) => state.setTheme);
  return (
    <div
      className={`themeSwitcher${compact ? " isCompact" : ""}`}
      role="group"
      aria-label="界面风格"
    >
      <button
        type="button"
        aria-pressed={theme === "cashmere"}
        title="辰砂 · 羊绒暖纸与深褐墨色"
        onClick={() => setTheme("cashmere")}
      >
        <span className="themeSwatch" aria-hidden="true">
          <i className="swatchBase swatchCashmere" />
          <i className="swatchAccent swatchTerracotta" />
        </span>
        <span>辰砂</span>
      </button>
      <button
        type="button"
        aria-pressed={theme === "obsidian"}
        title="夜读 · 深黑曜石与香槟鎏金"
        onClick={() => setTheme("obsidian")}
      >
        <span className="themeSwatch" aria-hidden="true">
          <i className="swatchBase swatchObsidian" />
          <i className="swatchAccent swatchGold" />
        </span>
        <span>夜读</span>
      </button>
    </div>
  );
}
