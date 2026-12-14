import { useState } from "react";

export function ThemeToggle() {
  const [dark, setDark] = useState(() => document.documentElement.dataset.theme === "dark");
  const label = dark ? "Usar tema claro" : "Usar tema escuro";

  const toggle = () => {
    const theme = dark ? "light" : "dark";
    document.documentElement.dataset.theme = theme;
    localStorage.setItem("theme", theme);
    setDark(!dark);
  };

  return (
    <button
      type="button"
      className="grid size-9 flex-none place-items-center rounded-lg border border-line text-muted hover:bg-soft hover:text-fg"
      onClick={toggle}
      aria-label={label}
      title={label}
    >
      {dark ? "☀" : "☾"}
    </button>
  );
}
