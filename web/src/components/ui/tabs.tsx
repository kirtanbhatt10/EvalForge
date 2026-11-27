import * as T from "@radix-ui/react-tabs";
import { cn } from "@/lib/utils";

export const Tabs = T.Root;
export const TabsContent = T.Content;

export function TabsList({ children, className }: { children: React.ReactNode; className?: string }) {
  return <T.List className={cn("mb-4 flex gap-1 border-b border-line", className)}>{children}</T.List>;
}

export function TabsTrigger({ value, children }: { value: string; children: React.ReactNode }) {
  return (
    <T.Trigger
      value={value}
      className="-mb-px border-b-2 border-transparent px-3 py-2 text-sm text-muted hover:text-ink data-[state=active]:border-heat data-[state=active]:text-ink"
    >
      {children}
    </T.Trigger>
  );
}
