import type { ReactNode } from "react";
import { createPortal } from "react-dom";

import { usePhonePinnedSlot } from "./phonePinnedSlot";

/* Holds an element a phone pins to the viewport with `position: fixed`, and mounts it
   outside the page. The page enters with a transform (`cv-page-enter`), and a transformed
   ancestor is what a fixed element is placed against: on an iPhone the bar could stay
   attached to the page after the animation and scroll away with it. */
export const PhonePinned = ({ children }: { children: ReactNode }) => {
  const slot = usePhonePinnedSlot();
  return slot === null ? <>{children}</> : createPortal(children, slot);
};
