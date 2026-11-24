"use client";

import { useEffect, useRef } from "react";

const FOCUSABLE = [
  "a[href]",
  "button:not([disabled])",
  "input:not([disabled])",
  "select:not([disabled])",
  "textarea:not([disabled])",
  "[tabindex]:not([tabindex='-1'])",
].join(",");

/**
 * Shared behaviour for modal surfaces: body scroll lock, focus trap, Escape
 * to close, and focus restoration to the element that opened the dialog.
 *
 * `onClose` is read through a ref so an inline callback does not re-run the
 * effect (and reset focus) on every parent render.
 */
export function useDialog<T extends HTMLElement>(open: boolean, onClose: () => void) {
  const containerRef = useRef<T>(null);
  const onCloseRef = useRef(onClose);

  useEffect(() => {
    onCloseRef.current = onClose;
  }, [onClose]);

  useEffect(() => {
    if (!open) return;

    const previousFocus =
      document.activeElement instanceof HTMLElement ? document.activeElement : null;
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";

    const container = containerRef.current;

    // Hide the rest of the page from assistive tech and the tab order while
    // the dialog is open, without inerting the dialog's own ancestors. The
    // backdrop is skipped so clicking it still closes the dialog.
    const inerted: { el: Element; had: boolean }[] = [];
    let node: Element | null = container;
    while (node && node !== document.body) {
      const parent = node.parentElement;
      if (parent) {
        for (const sibling of Array.from(parent.children)) {
          if (sibling === node) continue;
          if (sibling.hasAttribute("data-dialog-backdrop")) continue;
          inerted.push({ el: sibling, had: sibling.hasAttribute("inert") });
          sibling.setAttribute("inert", "");
        }
      }
      node = parent;
    }

    const focusables = () =>
      Array.from(container?.querySelectorAll<HTMLElement>(FOCUSABLE) ?? []).filter(
        (element) => element.offsetParent !== null
      );

    const initial = focusables()[0] ?? container;
    initial?.focus();

    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault();
        onCloseRef.current();
        return;
      }
      if (event.key !== "Tab") return;

      const items = focusables();
      if (items.length === 0) {
        event.preventDefault();
        container?.focus();
        return;
      }

      const first = items[0];
      const last = items[items.length - 1];
      const active = document.activeElement;

      if (event.shiftKey && active === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && active === last) {
        event.preventDefault();
        first.focus();
      }
    };

    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("keydown", onKeyDown);
      document.body.style.overflow = previousOverflow;
      for (let i = inerted.length - 1; i >= 0; i -= 1) {
        const entry = inerted[i];
        if (!entry.had) entry.el.removeAttribute("inert");
      }
      previousFocus?.focus();
    };
  }, [open]);

  return containerRef;
}
