import emojiData from "unicode-emoji-json/data-by-emoji.json";
import emojiComponents from "unicode-emoji-json/data-emoji-components.json";

/**
 * chat-downloader writes each emoji in a chat message as its YouTube shortcut, e.g. ":face_with_tears_of_joy:".
 * For standard emoji the shortcut is the Unicode CLDR name in snake case, so the CLDR table turns most of them back
 * into the emoji. YouTube's own emotes (":face-green-smiling:", ":goodvibes:") and channel emotes (":_Fulllogo:") are
 * images with no Unicode equivalent: those come back as "emote" segments.
 */

export type EmojiDisplay = "emoji" | "hide" | "raw";

export type ChatSegment =
  | { kind: "text"; text: string }
  | { kind: "emoji"; char: string; code: string }
  | { kind: "emote"; name: string; code: string };

/** Older or YouTube-specific names for emoji that CLDR has since renamed. */
const ALIASES: Record<string, string> = {
  hugging_face: "smiling_face_with_open_hands",
  pouting_face: "enraged_face",
  knocked_out_face: "face_with_crossed_out_eyes",
  dark_sunglasses: "sunglasses",
  dromedary_camel: "camel",
  cat2: "cat",
  cow2: "cow",
  dog2: "dog",
  mouse2: "mouse",
  pencil2: "pencil",
  pig2: "pig",
  rabbit2: "rabbit",
  racehorse: "horse",
  train2: "train",
};

const BY_SLUG = new Map<string, string>(Object.entries(emojiData).map(([char, info]) => [info.slug, char]));
const SKIN_TONES = Object.entries(emojiComponents as Record<string, string>).filter(([name]) => name.endsWith("skin_tone"));

function lookup(slug: string): string | undefined {
  const direct = BY_SLUG.get(slug) ?? BY_SLUG.get(ALIASES[slug] ?? "");
  if (direct) return direct;
  // "thumbs_up_medium_skin_tone": base emoji plus a skin tone modifier.
  for (const [tone, modifier] of SKIN_TONES) {
    if (slug.endsWith(`_${tone}`)) {
      const base = lookup(slug.slice(0, -tone.length - 1));
      if (base) return base.replace(/️/g, "") + modifier;
    }
  }
  return undefined;
}

// At least one letter, so "12:30:45" is left alone.
const SHORTCODE_RE = /:([a-z0-9_+\-]*[a-z][a-z0-9_+\-]*):/gi;

/** Split chat text into plain text, recognized emoji and image-only emotes. */
export function splitChatText(text: string): ChatSegment[] {
  const out: ChatSegment[] = [];
  let last = 0;
  for (const m of text.matchAll(SHORTCODE_RE)) {
    const start = m.index;
    if (start > last) out.push({ kind: "text", text: text.slice(last, start) });
    const name = m[1];
    const char = lookup(name.toLowerCase());
    out.push(char ? { kind: "emoji", char, code: m[0] } : { kind: "emote", name: name.replace(/^_/, ""), code: m[0] });
    last = start + m[0].length;
  }
  if (last < text.length) out.push({ kind: "text", text: text.slice(last) });
  return out;
}

/** The text as a plain string, for tooltips, titles and other places that cannot hold markup. */
export function chatTextPlain(text: string, display: EmojiDisplay): string {
  if (display === "raw") return text;
  const parts = splitChatText(text).map((s) => {
    if (s.kind === "text") return s.text;
    if (display === "hide") return " ";
    return s.kind === "emoji" ? s.char : `[${s.name}]`;
  });
  return parts.join("").replace(/\s+/g, " ").trim();
}
