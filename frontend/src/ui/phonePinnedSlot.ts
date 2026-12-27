import { createContext, useContext } from "react";

/* Where a phone's viewport-pinned elements are mounted: inside `main`, beside the page
   rather than within it (`PhonePinned`). Null outside the app layout and until the layout
   has mounted. */
export const PhonePinnedSlotContext = createContext<HTMLElement | null>(null);

export const usePhonePinnedSlot = (): HTMLElement | null => useContext(PhonePinnedSlotContext);
