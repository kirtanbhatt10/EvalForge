import { create } from "zustand";
import { CheckCircle2, XCircle } from "lucide-react";
import { cn } from "@/lib/utils";

interface Toast { id: number; kind: "success" | "error"; text: string }
interface ToastState { toasts: Toast[]; push: (kind: Toast["kind"], text: string) => void; dismiss: (id: number) => void }

let seq = 0;
export const useToasts = create<ToastState>((set) => ({
  toasts: [],
  push: (kind, text) => {
    const id = ++seq;
    set((s) => ({ toasts: [...s.toasts, { id, kind, text }] }));
    setTimeout(() => set((s) => ({ toasts: s.toasts.filter((t) => t.id !== id) })), 5000);
  },
  dismiss: (id) => set((s) => ({ toasts: s.toasts.filter((t) => t.id !== id) })),
}));

export const toast = {
  success: (text: string) => useToasts.getState().push("success", text),
  error: (e: unknown) => useToasts.getState().push("error", e instanceof Error ? e.message : String(e)),
};

export function Toaster() {
  const { toasts, dismiss } = useToasts();
  return (
    <div aria-live="polite" className="fixed bottom-4 right-4 z-50 flex w-80 flex-col gap-2">
      {toasts.map((t) => (
        <button key={t.id} onClick={() => dismiss(t.id)}
          className={cn("panel flex items-start gap-2 p-3 text-left text-sm shadow-lg", t.kind === "error" && "border-fail/50")}>
          {t.kind === "success" ? <CheckCircle2 size={16} className="mt-0.5 text-pass" /> : <XCircle size={16} className="mt-0.5 text-fail" />}
          <span>{t.text}</span>
        </button>
      ))}
    </div>
  );
}
