import { useState } from "react";
import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { useDialog } from "@/lib/useDialog";

function DialogHarness() {
  const [open, setOpen] = useState(false);
  const ref = useDialog<HTMLDivElement>(open, () => setOpen(false));

  return (
    <div>
      <button type="button" onClick={() => setOpen(true)}>
        Open dialog
      </button>
      <div>
        <span>Background content</span>
      </div>
      {open && (
        <div ref={ref} role="dialog" aria-modal="true" tabIndex={-1}>
          <button type="button">First action</button>
          <button type="button">Second action</button>
        </div>
      )}
      <div data-dialog-backdrop="true">Backdrop</div>
    </div>
  );
}

function StaticDialog({ onClose }: { onClose: () => void }) {
  const ref = useDialog<HTMLDivElement>(true, onClose);
  return (
    <div>
      <button type="button">Opener</button>
      <div ref={ref} role="dialog" aria-modal="true" tabIndex={-1}>
        <button type="button">Inside</button>
      </div>
    </div>
  );
}

describe("useDialog", () => {
  it("locks scroll, traps focus, marks siblings inert, and restores focus", async () => {
    const user = userEvent.setup();
    render(<DialogHarness />);
    const opener = screen.getByRole("button", { name: "Open dialog" });
    await user.click(opener);

    const dialog = screen.getByRole("dialog");
    expect(document.body.style.overflow).toBe("hidden");
    expect(screen.getByRole("button", { name: "First action" })).toHaveFocus();

    // The opener and background content are siblings of the dialog and become
    // inert; the backdrop must stay clickable.
    expect(opener).toHaveAttribute("inert");
    const backdrop = screen.getByText("Backdrop");
    expect(backdrop).not.toHaveAttribute("inert");

    const first = screen.getByRole("button", { name: "First action" });
    const second = screen.getByRole("button", { name: "Second action" });

    second.focus();
    fireEvent.keyDown(document, { key: "Tab" });
    expect(first).toHaveFocus();

    fireEvent.keyDown(document, { key: "Tab", shiftKey: true });
    expect(second).toHaveFocus();

    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(document.body.style.overflow).toBe("");
    expect(opener).toHaveFocus();
    expect(opener).not.toHaveAttribute("inert");
    expect(dialog).not.toBeInTheDocument();
  });

  it("uses the latest onClose callback without re-running the effect", () => {
    const first = vi.fn();
    const second = vi.fn();
    const { rerender, unmount } = render(<StaticDialog onClose={first} />);
    expect(screen.getByRole("button", { name: "Inside" })).toHaveFocus();

    rerender(<StaticDialog onClose={second} />);
    fireEvent.keyDown(document, { key: "Escape" });

    expect(first).not.toHaveBeenCalled();
    expect(second).toHaveBeenCalledTimes(1);

    unmount();
    expect(document.body.style.overflow).toBe("");
  });
});
