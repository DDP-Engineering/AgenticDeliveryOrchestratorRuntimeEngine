import { useEffect, type RefObject } from "react";

/**
 * Open a native modal dialog for the lifetime of the component: the dialog
 * owns focus containment while mounted, and the element that had focus when it
 * opened gets focus back after it closes.
 */
export function useModalDialog(dialog: RefObject<HTMLDialogElement | null>): void {
  useEffect(() => {
    const trigger = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    const node = dialog.current;
    node?.showModal();
    return () => { node?.close(); if (trigger?.isConnected) trigger.focus(); };
  }, []);
}
