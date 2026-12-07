import { Minus, MoveHorizontal, Plus } from "lucide-react";
import { useLayoutEffect, useRef, useState } from "react";

import { Button } from "@/ui/Button";
import { cx } from "@/ui/cx";
import { DocumentSketch } from "@/ui/DocumentSketch";
import { PAGE_HEIGHT_PX, PAGE_WIDTH_PX } from "@/ui/documentPage";

const MIN_ZOOM_PERCENT = 25;
const MAX_ZOOM_PERCENT = 200;
const ZOOM_STEP_PERCENT = 10;

/* The canvas pads the page on every side; the fit calculation reads the padded
   viewport's content box, so the padding never pushes the page into a scrollbar. */
const CANVAS_PADDING_PX = 16;
/* The zoom toolbar floats over the canvas's bottom edge rather than taking a row above
   the page; the canvas keeps this much room under the page so, scrolled to its end, the
   toolbar does not hide the page's last lines. */
const TOOLBAR_CLEARANCE_PX = 56;

interface DocumentFrameProps {
  /* The document behind the frame is being replaced: the page dims until it loads. */
  busy?: boolean;
  /* The room around the page; a phone that shows the page edge to edge narrows it. */
  canvasPadding?: number;
  className?: string;
  onLoad?: () => void;
  /* "frame" bounds the canvas to the screen and scrolls the page inside it, for a frame
     that sits beside other work; "page" shows the whole page and lets the screen scroll,
     so a screen whose subject is the document has no scroll inside a scroll. */
  scroll?: "frame" | "page";
  src: string;
  title: string;
}

type ZoomMode = "fit" | "manual";

const clampZoom = (zoom: number): number => Math.min(MAX_ZOOM_PERCENT, Math.max(MIN_ZOOM_PERCENT, zoom));
const fitZoomForWidth = (width: number): number =>
  Math.min(100, Math.max(MIN_ZOOM_PERCENT, (width / PAGE_WIDTH_PX) * 100));

/* The rendered CV remains a fixed 794x1123 A4 page. This component changes only the
   browser presentation around that page: the iframe always receives its native layout
   dimensions, while a transform and an explicitly-sized canvas provide zoom and
   scrollbars without reflowing the document or changing the rendered artifact.

   It owns its whole presentation - canvas, the page on it, and the zoom toolbar floating
   over both - so every
   screen that shows a CV shows the same object, and no caller wraps the toolbar in a
   surface of its own. */
export const DocumentFrame = ({
  busy = false,
  canvasPadding = CANVAS_PADDING_PX,
  className,
  onLoad,
  scroll = "frame",
  src,
  title,
}: DocumentFrameProps) => {
  const viewportRef = useRef<HTMLElement>(null);
  const [fitZoom, setFitZoom] = useState(100);
  const [manualZoom, setManualZoom] = useState(100);
  const [zoomMode, setZoomMode] = useState<ZoomMode>("fit");
  /* Until the first document paints, the page shows the sketch of one. A later src
     replaces a page already on screen, which `busy` dims instead. */
  const [painted, setPainted] = useState(false);

  useLayoutEffect(() => {
    const node = viewportRef.current;
    if (node === null || typeof ResizeObserver === "undefined") return undefined;
    const observer = new ResizeObserver((entries) => {
      const width = entries[0]?.contentRect.width ?? 0;
      if (width > 0) setFitZoom(fitZoomForWidth(width));
    });
    observer.observe(node);
    return () => observer.disconnect();
  }, []);

  const zoom = zoomMode === "fit" ? fitZoom : manualZoom;
  const scale = zoom / 100;
  const shownZoom = Math.round(zoom);

  const selectManualZoom = (nextZoom: number) => {
    setManualZoom(clampZoom(nextZoom));
    setZoomMode("manual");
  };

  return (
    <div
      className={cx(
        "flex min-w-0 flex-col overflow-clip rounded-surface border border-cv-border bg-cv-canvas",
        className,
      )}
    >
      <section
        aria-busy={busy || undefined}
        aria-label="מסמך קורות החיים — ניתן לגלול"
        className={cx(
          "w-full",
          scroll === "frame"
            ? "overflow-auto overscroll-contain [scrollbar-gutter:stable]"
            : "overflow-x-auto overflow-y-hidden",
        )}
        dir="ltr"
        ref={viewportRef}
        style={{
          height: PAGE_HEIGHT_PX * scale + canvasPadding * 2 + TOOLBAR_CLEARANCE_PX,
          maxHeight: scroll === "frame" ? "75vh" : undefined,
          padding: canvasPadding,
          paddingBottom: canvasPadding + TOOLBAR_CLEARANCE_PX,
        }}
        /* A scrollable document must be focusable for arrow/PageUp/PageDown navigation.
           It is intentionally not an application control, so no interactive ARIA role
           describes it more accurately than its named section semantics. */
        // oxlint-disable-next-line jsx-a11y/no-noninteractive-tabindex
        tabIndex={0}
      >
        <div
          className={cx(
            "relative mx-auto shrink-0 bg-cv-surface shadow-document ring-1 ring-cv-hairline transition-opacity duration-200",
            busy && "opacity-60",
          )}
          style={{ height: PAGE_HEIGHT_PX * scale, width: PAGE_WIDTH_PX * scale }}
        >
          <iframe
            className="absolute left-0 top-0 border-0 bg-cv-surface"
            onLoad={() => {
              setPainted(true);
              onLoad?.();
            }}
            sandbox=""
            src={src}
            style={{
              height: PAGE_HEIGHT_PX,
              transform: `scale(${scale})`,
              transformOrigin: "top left",
              width: PAGE_WIDTH_PX,
            }}
            title={title}
          />
          {painted ? null : <DocumentSketch scale={scale} />}
        </div>
      </section>
      {/* Sticky to the screen's bottom (above a phone's navigation bar), so the controls
          stay at hand over a long page; at the frame's end they rest on its bottom edge. */}
      <div
        className="pointer-events-none sticky bottom-[calc(var(--cv-bottom-nav-height)+0.75rem)] z-(--cv-z-content-raised) -mt-14 flex h-14 items-center justify-center"
      >
        <div
          aria-label="בקרות זום למסמך"
          className="pointer-events-auto inline-flex items-center gap-0.5 rounded-full border border-cv-hairline bg-cv-surface/90 p-1 shadow-fab backdrop-blur-md"
          role="toolbar"
        >
          <Button
            aria-label="הקטנת המסמך"
            disabled={zoom <= MIN_ZOOM_PERCENT}
            onClick={() => selectManualZoom(zoom - ZOOM_STEP_PERCENT)}
            size="icon-sm"
            variant="quiet"
          >
            <Minus aria-hidden="true" className="size-icon-md" />
          </Button>
          <output
            aria-live="polite"
            className="min-w-12 text-center text-label font-semibold tabular-nums text-cv-text"
          >
            {shownZoom}%
          </output>
          <Button
            aria-label="הגדלת המסמך"
            disabled={zoom >= MAX_ZOOM_PERCENT}
            onClick={() => selectManualZoom(zoom + ZOOM_STEP_PERCENT)}
            size="icon-sm"
            variant="quiet"
          >
            <Plus aria-hidden="true" className="size-icon-md" />
          </Button>
          <span aria-hidden="true" className="mx-1 h-5 w-px bg-cv-border" />
          <button
            aria-pressed={zoomMode === "fit"}
            className={cx(
              "inline-flex min-h-8 items-center gap-1.5 rounded-full px-3 text-label font-bold transition-colors duration-200",
              zoomMode === "fit"
                ? "bg-cv-accent-soft text-cv-text"
                : "text-cv-text-muted hover:bg-cv-surface-muted hover:text-cv-text",
            )}
            onClick={() => setZoomMode("fit")}
            type="button"
          >
            <MoveHorizontal aria-hidden="true" className="size-icon-md" />
            התאמה לרוחב
          </button>
        </div>
      </div>
    </div>
  );
};
