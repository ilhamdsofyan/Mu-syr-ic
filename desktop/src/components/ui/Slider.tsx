import type { CSSProperties } from "react";

type SliderProps = {
  label: string;
  value: number;
  min?: number;
  max: number;
  step?: number;
  disabled?: boolean;
  /** Spoken value, e.g. "1:23 of 4:05" for a seek bar. */
  valueText?: string;
  onChange: (value: number) => void;
};

// Native range input: keyboard (arrows, Page Up/Down, Home/End) and screen-reader support come free.
// The filled part is painted with a CSS variable so it follows the theme.
export function Slider({ label, value, min = 0, max, step = 1, disabled = false, valueText, onChange }: SliderProps) {
  const span = max - min;
  const percent = span > 0 ? ((Math.min(Math.max(value, min), max) - min) / span) * 100 : 0;
  const style: CSSProperties & Record<"--fill", string> = { "--fill": `${percent}%` };
  return (
    <input type="range" className="ui-slider" aria-label={label} aria-valuetext={valueText}
      min={min} max={max} step={step} value={value} disabled={disabled} style={style}
      onChange={(e) => onChange(Number(e.currentTarget.value))} />
  );
}
