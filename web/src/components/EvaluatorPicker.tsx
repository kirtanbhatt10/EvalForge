import { KindBadge } from "@/components/Badges";
import { useMeta } from "@/hooks/queries";

export const DEFAULT_EVALUATORS = ["not_empty", "contains", "answer_correctness"];

export function EvaluatorPicker({ value, onChange }: { value: string[]; onChange: (v: string[]) => void }) {
  const meta = useMeta();
  const entries = Object.entries(meta.data?.evaluators ?? {});
  return (
    <fieldset>
      <legend className="label">Evaluators</legend>
      <div className="grid max-h-56 gap-1 overflow-y-auto rounded border border-line p-2 sm:grid-cols-2">
        {entries.map(([name, info]) => (
          <label key={name} className="flex cursor-pointer items-start gap-2 rounded px-1.5 py-1 text-sm hover:bg-raised">
            <input type="checkbox" className="mt-1 accent-[rgb(var(--heat))]" checked={value.includes(name)}
              onChange={(e) => onChange(e.target.checked ? [...value, name] : value.filter((v) => v !== name))} />
            <span className="min-w-0"><span className="flex items-center gap-1.5">{name} <KindBadge kind={info.kind} /></span>
              <span className="block truncate text-2xs text-muted" title={info.doc}>{info.doc}</span></span>
          </label>
        ))}
      </div>
      <p className="mt-1 text-2xs text-muted">Judge evaluators need a judge model. Custom-code evaluators can only be enabled from the CLI.</p>
    </fieldset>
  );
}
