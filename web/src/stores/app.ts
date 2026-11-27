import { create } from "zustand";

type Theme = "dark" | "light";

interface AppState {
  projectId: string | null;
  apiKey: string | null;
  theme: Theme;
  setProject: (id: string | null) => void;
  setApiKey: (key: string | null) => void;
  setTheme: (t: Theme) => void;
}

// localStorage can be unavailable (private mode, sandboxed previews): always guard it.
function read(key: string): string | null {
  try {
    return window.localStorage.getItem(key);
  } catch {
    return null;
  }
}
function write(key: string, value: string | null) {
  try {
    if (value === null) window.localStorage.removeItem(key);
    else window.localStorage.setItem(key, value);
  } catch {
    /* ignore */
  }
}

export function applyTheme(theme: Theme) {
  document.documentElement.classList.toggle("dark", theme === "dark");
}

export const useAppStore = create<AppState>((set) => ({
  projectId: read("evalforge.project"),
  // The API key stays in this browser only and is sent solely to this EvalForge server.
  apiKey: read("evalforge.apiKey"),
  theme: (read("evalforge.theme") as Theme) || "dark",
  setProject: (id) => {
    write("evalforge.project", id);
    set({ projectId: id });
  },
  setApiKey: (key) => {
    write("evalforge.apiKey", key);
    set({ apiKey: key });
  },
  setTheme: (theme) => {
    write("evalforge.theme", theme);
    applyTheme(theme);
    set({ theme });
  },
}));
