import { useEffect, useState } from "react";
import { Outlet } from "react-router-dom";
import { Sidebar } from "./Sidebar";
import { ShellContext } from "./shell";

/** Menu lateral fixo (lg+) e drawer com overlay no mobile. */
export function AppShell() {
  const [open, setOpen] = useState(false);

  useEffect(() => {
    if (!open) return;
    const esc = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("keydown", esc);
    return () => document.removeEventListener("keydown", esc);
  }, [open]);

  return (
    <ShellContext.Provider value={{ openMenu: () => setOpen(true) }}>
      <div className="flex min-h-screen">
        <aside className="sticky top-0 hidden h-screen w-56 flex-none overflow-y-auto border-r border-line bg-surface lg:block">
          <Sidebar />
        </aside>
        {open && <div className="fixed inset-0 z-30 bg-black/40 lg:hidden" onClick={() => setOpen(false)} />}
        <aside
          className={`fixed inset-y-0 left-0 z-40 w-56 overflow-y-auto border-r border-line bg-surface transition-transform duration-200 lg:hidden ${
            open ? "translate-x-0" : "-translate-x-full"
          }`}
        >
          <Sidebar onNavigate={() => setOpen(false)} />
        </aside>
        <div className="flex min-w-0 flex-1 flex-col">
          <Outlet />
        </div>
      </div>
    </ShellContext.Provider>
  );
}
