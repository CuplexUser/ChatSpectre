import Box from "@mui/material/Box";
import { Fragment } from "react";
import { useEmojiDisplay } from "../emojiContext";
import { chatTextPlain, splitChatText } from "../lib/emoji";

/**
 * Chat text with emoji shortcodes drawn as emoji, hidden or left as codes, per the sidebar setting.
 * YouTube's own emotes have no Unicode form, so they show as a small labeled pill.
 */
export function ChatText({ text }: { text: string }) {
  const { display } = useEmojiDisplay();
  if (display === "raw") return <>{text}</>;

  if (display === "hide") {
    const plain = chatTextPlain(text, "hide");
    return plain ? <>{plain}</> : <EmojiOnly />;
  }

  return (
    <>
      {splitChatText(text).map((s, i) => {
        if (s.kind === "text") return <Fragment key={i}>{s.text}</Fragment>;
        if (s.kind === "emoji")
          return (
            <span key={i} title={s.code} role="img" aria-label={s.code.slice(1, -1).replace(/_/g, " ")}>
              {s.char}
            </span>
          );
        return (
          <Box
            key={i}
            component="span"
            title={`${s.code} (YouTube emote, no emoji equivalent)`}
            sx={{
              display: "inline-block",
              px: 0.6,
              mx: 0.15,
              borderRadius: 1,
              fontSize: "0.75em",
              lineHeight: 1.5,
              verticalAlign: "0.1em",
              bgcolor: "action.selected",
              color: "text.secondary",
              whiteSpace: "nowrap",
            }}
          >
            {s.name}
          </Box>
        );
      })}
    </>
  );
}

function EmojiOnly() {
  return (
    <Box component="span" sx={{ color: "text.secondary", fontStyle: "italic" }}>
      (emoji only)
    </Box>
  );
}

/** Plain-string form of chat text for titles and tooltips, following the same setting. */
export function useChatTextPlain() {
  const { display } = useEmojiDisplay();
  return (text: string) => chatTextPlain(text, display);
}
