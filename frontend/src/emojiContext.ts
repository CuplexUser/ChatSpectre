import { createContext, useContext } from "react";
import type { EmojiDisplay } from "./lib/emoji";

export const EmojiDisplayContext = createContext<{ display: EmojiDisplay; setDisplay: (d: EmojiDisplay) => void }>({
  display: "emoji",
  setDisplay: () => {},
});

export const useEmojiDisplay = () => useContext(EmojiDisplayContext);
