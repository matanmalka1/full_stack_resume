/* What another app shared into this one, through the manifest's `share_target`: Android
   opens `/applications/new?title=…&text=…&url=…` when "Share" picks this app.

   Apps fill the three differently. LinkedIn's app sends its job link inside `text`
   ("Check out this job at Acme: https://…"), a browser sends it as `url`, and a shared
   selection of the posting itself is only `text`. */

const LINK_IN_TEXT = /https?:\/\/[^\s<>"']+/i;
/* Sentence punctuation a link is followed by in prose, never part of the link itself. */
const TRAILING_PUNCTUATION = /[.,;:!?)\]}'"»”]+$/;

/* Both null: something was shared, and none of it is a posting or its link. */
export interface SharedPosting {
  /* The posting's link, when one was shared. */
  url: string | null;
  /* The shared text, when it is the posting rather than a line around a link. */
  text: string | null;
}

const linkIn = (value: string): string | null => {
  const match = LINK_IN_TEXT.exec(value);
  return match === null ? null : match[0].replace(TRAILING_PUNCTUATION, "");
};

const SHARE_PARAMETERS = ["title", "text", "url"] as const;

/* What was shared, or null when the address carries no share at all. */
export const sharedPosting = (search: string): SharedPosting | null => {
  const params = new URLSearchParams(search);
  if (!SHARE_PARAMETERS.some((name) => params.has(name))) return null;

  const title = params.get("title")?.trim() ?? "";
  const text = params.get("text")?.trim() ?? "";
  const url = params.get("url")?.trim() ?? "";

  const link = linkIn(url) ?? linkIn(text) ?? linkIn(title);
  if (link !== null) return { url: link, text: null };
  /* No link anywhere: a long shared text is the posting itself; a few words are neither,
     and the screen says nothing usable arrived. */
  return { url: null, text: text.length >= 80 ? text : null };
};
