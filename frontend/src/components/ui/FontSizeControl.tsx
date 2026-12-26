import { useAppearanceStore, type ReadingSize } from "../../store/appearanceStore";

const options: { value: ReadingSize; label: string; title: string }[] = [
  { value: "sm", label: "小", title: "紧凑字号 (15px)" },
  { value: "md", label: "中", title: "标准字号 (16.5px)" },
  { value: "lg", label: "大", title: "舒适字号 (18px)" },
];

export default function FontSizeControl() {
  const readingSize = useAppearanceStore((state) => state.readingSize);
  const setReadingSize = useAppearanceStore((state) => state.setReadingSize);

  return (
    <div className="fontSizeControl" role="group" aria-label="正文字号">
      <span className="fontSizeGlyph" aria-hidden="true">Aa</span>
      {options.map((opt) => (
        <button
          key={opt.value}
          type="button"
          aria-pressed={readingSize === opt.value}
          title={opt.title}
          onClick={() => setReadingSize(opt.value)}
        >
          {opt.label}
        </button>
      ))}
    </div>
  );
}
