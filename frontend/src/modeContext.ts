import { createContext, useContext } from "react";
import { vizColors } from "./theme";

export type Mode = "light" | "dark";

export const ModeContext = createContext<{ mode: Mode; toggle: () => void }>({ mode: "dark", toggle: () => {} });

export const useMode = () => useContext(ModeContext);

/** Chart colors for the current mode (dark steps are selected separately, not flipped). */
export const useViz = () => vizColors[useMode().mode];
