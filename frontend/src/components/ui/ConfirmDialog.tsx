"use client";

import { useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import { useDialog } from "@/lib/useDialog";

interface ConfirmDialogProps {
  open: boolean;
  title: string;
  description?: string;
  confirmLabel?: string;
  cancelLabel?: string;
  tone?: "primary" | "danger";
  inputLabel?: string;
  inputPlaceholder?: string;
  inputRequired?: boolean;
  pending?: boolean;
  onConfirm: (value: string) => void;
  onCancel: () => void;
}

/**
 * Styled replacement for ``window.confirm``/``window.prompt``.
 *
 * Focus trap, scroll lock, Escape handling, and focus restoration come from
 * ``useDialog``; an optional textarea collects a free-text reason. The body is
 * mounted only while open, so the textarea resets without an effect.
 */
export function ConfirmDialog({ open, ...props }: ConfirmDialogProps) {
  return (
    <AnimatePresence>
      {open && <ConfirmDialogBody {...props} />}
    </AnimatePresence>
  );
}

function ConfirmDialogBody({
  title,
  description,
  confirmLabel = "Confirm",
  cancelLabel = "Cancel",
  tone = "primary",
  inputLabel,
  inputPlaceholder,
  inputRequired = false,
  pending = false,
  onConfirm,
  onCancel,
}: Omit<ConfirmDialogProps, "open">) {
  const dialogRef = useDialog<HTMLDivElement>(true, onCancel);
  const [value, setValue] = useState("");

  return (
    <>
      <motion.div
        data-dialog-backdrop
        className="fixed inset-0 z-[60] bg-black/40 backdrop-blur-[3px]"
        initial={{ opacity: 0 }}
        animate={{ opacity: 1 }}
        exit={{ opacity: 0 }}
        onClick={onCancel}
        aria-hidden="true"
      />
      <motion.div
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby="confirm-title"
        aria-describedby={description ? "confirm-description" : undefined}
        tabIndex={-1}
        className="fixed left-1/2 top-1/2 z-[60] max-h-[calc(100svh-2rem)] w-[calc(100%-2rem)] max-w-md -translate-x-1/2 -translate-y-1/2 overflow-y-auto rounded-xl border border-line bg-surface p-5 shadow-[0_40px_90px_-40px_rgb(0_0_0/0.7)] outline-none"
        initial={{ opacity: 0, y: -8, scale: 0.97 }}
        animate={{ opacity: 1, y: 0, scale: 1 }}
        exit={{ opacity: 0, y: -6, scale: 0.98 }}
        transition={{ type: "spring", stiffness: 400, damping: 32 }}
      >
        <h2
          id="confirm-title"
          className="font-display text-[20px] font-extrabold leading-[1.05] tracking-[-0.01em] text-ink"
        >
          {title}
        </h2>
        {description && (
          <p
            id="confirm-description"
            className="mt-2 text-[12px] leading-5 text-muted"
          >
            {description}
          </p>
        )}
        {inputLabel && (
          <label className="mt-3 flex flex-col gap-1">
            <span className="text-[9.5px] font-bold uppercase tracking-[0.14em] text-muted">
              {inputLabel}
            </span>
            <textarea
              value={value}
              onChange={(event) => setValue(event.target.value)}
              placeholder={inputPlaceholder}
              rows={3}
              className="control w-full resize-y py-2 text-base sm:text-[12px]"
            />
          </label>
        )}
        <div className="mt-5 flex flex-wrap justify-end gap-2">
          <button
            type="button"
            onClick={onCancel}
            disabled={pending}
            className="btn min-h-11 px-4"
          >
            {cancelLabel}
          </button>
          <button
            type="button"
            onClick={() => onConfirm(value.trim())}
            disabled={pending || (inputRequired && value.trim().length === 0)}
            className={`btn min-h-11 px-4 ${
              tone === "danger" ? "btn-signal" : "btn-primary"
            }`}
          >
            {pending ? "Working..." : confirmLabel}
          </button>
        </div>
      </motion.div>
    </>
  );
}