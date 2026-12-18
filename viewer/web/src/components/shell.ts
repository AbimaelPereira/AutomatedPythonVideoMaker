import { createContext, useContext } from "react";

/** Abre o menu lateral no mobile (botão na TopBar). */
export const ShellContext = createContext<{ openMenu: () => void }>({ openMenu: () => {} });

export function useShell() {
  return useContext(ShellContext);
}
