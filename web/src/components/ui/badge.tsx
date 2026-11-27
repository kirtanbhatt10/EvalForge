import { cn } from "@/lib/utils";

export function Badge({ className, children, title }: { className?: string; children: React.ReactNode; title?: string }) {
  return (
    <span title={title} className={cn("inline-flex items-center gap-1 rounded border px-1.5 py-0.5 text-2xs font-medium leading-none", className)}>
      {children}
    </span>
  );
}
