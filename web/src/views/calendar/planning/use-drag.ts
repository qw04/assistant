import { type PointerEvent as ReactPointerEvent, useEffect, useRef, useState } from "react";

/** Something with a length that can be dragged onto a day. Minutes count from midnight. */
export interface Dragged {
  taskId: string;
  title: string;
  minutes: number;
  /** The block it is, and where that starts, unless it is a task that waits. */
  block?: { id: string; from: number };
}

/** Where it would land: when it would start, out of the day, or nowhere. */
export type Landing = number | "out" | undefined;

interface Dragging {
  what: Dragged;
  landing: Landing;
}

const STEP_MINUTES = 5;
/** Less than this is a press, not a drag. */
const LEAST_PIXELS = 5;
/** So near to the edge of the screen, the page scrolls. */
const EDGE_PIXELS = 64;
const SCROLL_PIXELS = 8;

/** Marks what a finger drags by. Anywhere else, a finger scrolls the page. */
export const GRIP = { "data-grip": true };
/** Marks where a block is dropped to take it out of the day. */
export const OUT = { "data-drop": "out" };

/**
 * Dragging with a mouse or a finger. The browser's own dragging doesn't work with a finger
 * everywhere, and can't show where something will land.
 */
export function useDrag(onDrop: (what: Dragged, landing: number | "out") => void) {
  const [dragging, setDragging] = useState<Dragging>();
  const [column, setColumn] = useState<HTMLElement | null>(null);
  const [bar, setBar] = useState<HTMLElement | null>(null);
  const barNow = useRef(bar);
  const stop = useRef<() => void>(null);

  useEffect(() => {
    barNow.current = bar;
  }, [bar]);
  useEffect(
    () => () => {
      stop.current?.();
    },
    [],
  );

  function start(down: ReactPointerEvent, what: Dragged) {
    const grip = (down.target as Element).closest("[data-grip]");
    if (down.button !== 0 || (down.pointerType !== "mouse" && !grip)) return;
    if (!column || stop.current) return;
    const grab = what.block ? minuteAt(column, down.clientY) - what.block.from : 0;
    let at = { x: down.clientX, y: down.clientY };
    let landing: Landing;
    let frame: number | undefined;

    const follow = () => {
      const bottom = barNow.current?.getBoundingClientRect().top ?? window.innerHeight;
      if (at.y < EDGE_PIXELS) window.scrollBy(0, -SCROLL_PIXELS);
      else if (at.y > bottom - EDGE_PIXELS && at.y < bottom) window.scrollBy(0, SCROLL_PIXELS);
      const next = landingAt(column, at, grab, what);
      if (next !== landing || frame === undefined) setDragging({ what, landing: next });
      landing = next;
      frame = requestAnimationFrame(follow);
    };
    const move = (event: PointerEvent) => {
      if (event.pointerId !== down.pointerId) return;
      at = { x: event.clientX, y: event.clientY };
      const far = Math.hypot(at.x - down.clientX, at.y - down.clientY) >= LEAST_PIXELS;
      if (far && frame === undefined) follow();
    };
    const up = (event: PointerEvent) => {
      if (event.pointerId !== down.pointerId) return;
      const dragged = frame !== undefined;
      at = { x: event.clientX, y: event.clientY };
      const end = landingAt(column, at, grab, what);
      stop.current?.();
      if (!dragged) return;
      ignoreClick();
      if (end !== undefined && end !== what.block?.from) onDrop(what, end);
    };
    const giveUp = (event: Event) => {
      if (event instanceof KeyboardEvent && event.key !== "Escape") return;
      if (frame !== undefined) window.addEventListener("pointerup", ignoreClick, { once: true });
      stop.current?.();
    };
    const listening = new AbortController();
    const { signal } = listening;
    stop.current = () => {
      listening.abort();
      if (frame !== undefined) cancelAnimationFrame(frame);
      stop.current = null;
      setDragging(undefined);
    };
    window.addEventListener("pointermove", move, { signal });
    window.addEventListener("pointerup", up, { signal });
    window.addEventListener("pointercancel", giveUp, { signal });
    window.addEventListener("keydown", giveUp, { signal });
  }

  return { dragging, start, setColumn, setBar };
}

function landingAt(
  column: HTMLElement,
  { x, y }: { x: number; y: number },
  grab: number,
  { block }: Dragged,
): Landing {
  if (document.elementFromPoint(x, y)?.closest(`[data-drop="out"]`)) return block && "out";
  const { left, right, top, bottom } = column.getBoundingClientRect();
  if (x < left || x > right || y < top || y > bottom) return undefined;
  const { open, close } = hoursOf(column);
  const start = Math.round((minuteAt(column, y) - grab) / STEP_MINUTES) * STEP_MINUTES;
  return Math.min(Math.max(start, open * 60), close * 60 - STEP_MINUTES);
}

function minuteAt(column: HTMLElement, y: number): number {
  const { top, height } = column.getBoundingClientRect();
  const { open, close } = hoursOf(column);
  return (open + ((y - top) / height) * (close - open)) * 60;
}

/** The hours that the column draws. */
function hoursOf(column: HTMLElement): { open: number; close: number } {
  const style = getComputedStyle(column);
  const hour = (name: string) => Number(style.getPropertyValue(name));
  return { open: hour("--open"), close: hour("--close") };
}

/** Letting go over a link would open it. */
function ignoreClick() {
  const ignore = (event: Event) => {
    event.preventDefault();
    event.stopPropagation();
  };
  window.addEventListener("click", ignore, { capture: true });
  setTimeout(() => {
    window.removeEventListener("click", ignore, { capture: true });
  });
}
