import { type ReactNode, useEffect, useRef } from "react";

/** A question that needs a yes or no, on <dialog>: focus stays inside and Escape cancels. */
export function ConfirmDialog({
  title,
  confirm,
  busy,
  onConfirm,
  onClose,
  children,
}: {
  title: string;
  confirm: string;
  busy?: boolean;
  onConfirm: () => void;
  onClose: () => void;
  children: ReactNode;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const dialog = ref.current;
    if (dialog && !dialog.open) dialog.showModal?.();
    return () => dialog?.close?.();
  }, []);

  return (
    <dialog
      ref={ref}
      aria-label={title}
      onClose={() => !ref.current?.open && onClose()}
      className="pop w-[min(30rem,92vw)] rounded-xl border border-line bg-white p-0 text-text shadow-overlay"
    >
      <form
        method="dialog"
        onSubmit={(event) => {
          event.preventDefault();
          onConfirm();
        }}
        className="space-y-4 p-6"
      >
        <h2 className="text-lg font-semibold">{title}</h2>
        {children}
        <div className="flex flex-wrap justify-end gap-2 pt-2">
          <button type="button" onClick={onClose} className="btn-quiet">
            Cancel
          </button>
          <button type="submit" disabled={busy} className="btn-primary">
            {busy ? "Working" : confirm}
          </button>
        </div>
      </form>
    </dialog>
  );
}
