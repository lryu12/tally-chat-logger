/** A pill of mutually exclusive choices, as in the mock. */
export function Segmented<T extends string>({
  label,
  options,
  value,
  onChange,
}: {
  label: string;
  options: readonly { value: T; text: string }[];
  value: T;
  onChange: (value: T) => void;
}) {
  return (
    <div role="group" aria-label={label} className="inline-flex gap-1 rounded-full border border-line bg-white/[0.04] p-[5px]">
      {options.map((o) => (
        <button
          key={o.value}
          type="button"
          aria-pressed={o.value === value}
          onClick={() => onChange(o.value)}
          className={`cursor-pointer rounded-full px-4 py-2 text-[13px] ${
            o.value === value ? "bg-ink font-medium text-[#121826]" : "font-normal text-muted hover:text-ink"
          }`}
        >
          {o.text}
        </button>
      ))}
    </div>
  );
}
