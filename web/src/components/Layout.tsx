import { useEffect, useState } from "react";
import { NavLink, Outlet, useLocation } from "react-router-dom";
import {
  Activity, BarChart3, Boxes, Database, FlaskConical, GitCompareArrows, LayoutDashboard, Menu,
  Moon, Network, Settings, ShieldAlert, Sun, Swords, X,
} from "lucide-react";
import { Logo } from "@/components/Logo";
import { Toaster } from "@/components/Toaster";
import { useHealth, useProjects } from "@/hooks/queries";
import { useAppStore } from "@/stores/app";
import { cn } from "@/lib/utils";

// Grouped by the EvalForge workflow: evaluate -> investigate -> protect -> operate.
const NAV = [
  { group: null, items: [{ to: "/", label: "Overview", icon: LayoutDashboard }, { to: "/projects", label: "Projects", icon: Boxes }] },
  { group: "Evaluate", items: [
    { to: "/datasets", label: "Datasets", icon: Database },
    { to: "/arena", label: "Model Arena", icon: Swords },
    { to: "/experiments", label: "Experiments", icon: FlaskConical },
  ] },
  { group: "Investigate", items: [
    { to: "/regressions", label: "Regression Center", icon: GitCompareArrows },
    { to: "/agents", label: "Agent Inspector", icon: Network },
  ] },
  { group: "Protect", items: [{ to: "/security", label: "Security Lab", icon: ShieldAlert }] },
  { group: "Operate", items: [
    { to: "/costs", label: "Cost Analytics", icon: BarChart3 },
    { to: "/settings", label: "Settings", icon: Settings },
  ] },
];

function ProjectSwitcher() {
  const { data } = useProjects();
  const projectId = useAppStore((s) => s.projectId);
  const setProject = useAppStore((s) => s.setProject);
  useEffect(() => {
    if (data && data.length && !data.some((p) => p.id === projectId)) setProject(data[0].id);
  }, [data, projectId, setProject]);
  if (!data?.length) return <p className="px-3 text-xs text-muted">Create a project to begin</p>;
  return (
    <div className="px-3">
      <label htmlFor="project-switcher" className="label">Project</label>
      <select id="project-switcher" className="field h-8 text-xs" value={projectId ?? ""} onChange={(e) => setProject(e.target.value)}>
        {data.map((p) => (
          <option key={p.id} value={p.id}>{p.name}{p.environment === "demo" ? " (demo)" : ""}</option>
        ))}
      </select>
    </div>
  );
}

function Nav({ onNavigate }: { onNavigate?: () => void }) {
  return (
    <nav aria-label="Main" className="flex-1 space-y-4 overflow-y-auto px-2 py-4">
      {NAV.map((section, i) => (
        <div key={section.group ?? i}>
          {section.group && <p className="mb-1 px-2 text-2xs font-medium text-muted/80">{section.group}</p>}
          <ul className="space-y-0.5">
            {section.items.map(({ to, label, icon: Icon }) => (
              <li key={to}>
                <NavLink to={to} end={to === "/"} onClick={onNavigate}
                  className={({ isActive }) => cn(
                    "flex items-center gap-2.5 rounded px-2 py-1.5 text-sm",
                    isActive ? "bg-raised text-ink" : "text-muted hover:bg-raised/60 hover:text-ink",
                  )}>
                  <Icon size={15} strokeWidth={1.75} />{label}
                </NavLink>
              </li>
            ))}
          </ul>
        </div>
      ))}
    </nav>
  );
}

function SidebarFooter() {
  const { theme, setTheme } = useAppStore();
  const health = useHealth();
  return (
    <div className="flex items-center justify-between border-t border-line px-3 py-2.5 text-2xs text-muted">
      <span className="inline-flex items-center gap-1.5">
        <Activity size={12} className={health.data ? "text-pass" : "text-fail"} />
        {health.data ? `v${health.data.version}${health.data.demo_mode ? " · demo mode" : ""}` : "API offline"}
      </span>
      <button className="rounded p-1 hover:bg-raised hover:text-ink" onClick={() => setTheme(theme === "dark" ? "light" : "dark")}
        aria-label={`Switch to ${theme === "dark" ? "light" : "dark"} theme`}>
        {theme === "dark" ? <Sun size={14} /> : <Moon size={14} />}
      </button>
    </div>
  );
}

export function Layout() {
  const [open, setOpen] = useState(false);
  const location = useLocation();
  useEffect(() => setOpen(false), [location.pathname]);
  const brand = (
    <div className="flex items-center gap-2 px-4 py-4">
      <Logo /><span className="text-[15px] font-semibold tracking-tight">EvalForge</span>
    </div>
  );
  return (
    <div className="flex min-h-screen">
      <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:left-2 focus:top-2 focus:z-50 focus:bg-surface focus:p-2">Skip to content</a>
      <aside className="sticky top-0 hidden h-screen w-56 shrink-0 flex-col border-r border-line bg-surface lg:flex">
        {brand}<ProjectSwitcher /><Nav /><SidebarFooter />
      </aside>
      {open && (
        <div className="fixed inset-0 z-40 flex lg:hidden">
          <div className="flex w-64 flex-col border-r border-line bg-surface">
            <div className="flex items-center justify-between pr-2">{brand}
              <button aria-label="Close menu" className="rounded p-2 hover:bg-raised" onClick={() => setOpen(false)}><X size={16} /></button>
            </div>
            <ProjectSwitcher /><Nav onNavigate={() => setOpen(false)} /><SidebarFooter />
          </div>
          <button aria-label="Close menu" className="flex-1 bg-black/40" onClick={() => setOpen(false)} />
        </div>
      )}
      <div className="min-w-0 flex-1">
        <div className="flex items-center gap-2 border-b border-line bg-surface px-4 py-2.5 lg:hidden">
          <button aria-label="Open menu" className="rounded p-1.5 hover:bg-raised" onClick={() => setOpen(true)}><Menu size={18} /></button>
          <Logo size={20} /><span className="font-semibold">EvalForge</span>
        </div>
        <main id="main" className="mx-auto max-w-7xl px-4 py-6 sm:px-8 sm:py-8"><Outlet /></main>
      </div>
      <Toaster />
    </div>
  );
}
