import { AlertTriangle, Loader2 } from "lucide-react";
import { ApiError } from "@/lib/api";

export function Loading({ label = "Loading" }: { label?: string }) {
  return (
    <div role="status" className="flex items-center gap-2 py-10 text-sm text-muted">
      <Loader2 size={16} className="animate-spin" /> {label}…
    </div>
  );
}

export function ErrorState({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  const message = error instanceof Error ? error.message : "Request failed";
  const unauth = error instanceof ApiError && error.status === 401;
  return (
    <div role="alert" className="panel flex items-start gap-3 border-fail/40 p-4 text-sm">
      <AlertTriangle size={18} className="mt-0.5 shrink-0 text-fail" />
      <div>
        <p className="font-medium">{unauth ? "This server needs an API key" : "Couldn't load this view"}</p>
        <p className="mt-1 text-muted">{unauth ? "Add a key under Settings → Access, then reload." : message}</p>
        {onRetry && !unauth && (
          <button onClick={onRetry} className="mt-2 text-sm text-heat hover:underline">Try again</button>
        )}
      </div>
    </div>
  );
}

export function Empty({ title, children, action }: { title: string; children?: React.ReactNode; action?: React.ReactNode }) {
  return (
    <div className="panel border-dashed px-6 py-10 text-center">
      <p className="font-medium">{title}</p>
      {children && <div className="mx-auto mt-1 max-w-md text-sm text-muted">{children}</div>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

export function Code({ children }: { children: React.ReactNode }) {
  return <code className="rounded bg-raised px-1.5 py-0.5 font-mono text-xs">{children}</code>;
}
