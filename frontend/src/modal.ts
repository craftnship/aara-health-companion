// Dialog behaviour shared by Aara's confirmation dialogs (pure helpers are unit tested).
import { useEffect, type RefObject } from 'react';

const FOCUSABLE = 'button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), a[href], [tabindex]:not([tabindex="-1"])';

/** Next focus index when Tab / Shift+Tab is pressed at the edge of a dialog (wraps around). */
export function trapFocusIndex(current: number, count: number, shiftKey: boolean): number {
  if (count <= 0) return -1;
  if (current < 0) return shiftKey ? count - 1 : 0;
  return shiftKey ? (current - 1 + count) % count : (current + 1) % count;
}

/** What a key press inside an open dialog should do. */
export function dialogKeyAction(key: string): 'close' | 'trap' | null {
  if (key === 'Escape' || key === 'Esc') return 'close';
  if (key === 'Tab') return 'trap';
  return null;
}

/** Activation is only possible once BOTH acknowledgements are ticked (the server checks again). */
export function canActivate(reviewed: boolean, clinicianAcknowledged: boolean, busy: boolean): boolean {
  return reviewed && clinicianAcknowledged && !busy;
}

/**
 * While `open`: locks background scrolling (the dialog itself still scrolls), moves focus into the dialog,
 * keeps Tab inside it, closes on Escape, and restores focus to the opener afterwards.
 */
export function useDialog(ref: RefObject<HTMLElement | null>, open: boolean, onClose: () => void): void {
  useEffect(() => {
    if (!open) return;
    const opener = document.activeElement as HTMLElement | null;
    const { overflow } = document.body.style;
    document.body.style.overflow = 'hidden';
    // Focus the dialog container first so screen readers start at the title/warning and arrow keys scroll it.
    ref.current?.focus({ preventScroll: true });
    const onKey = (e: KeyboardEvent) => {
      const action = dialogKeyAction(e.key);
      if (action === 'close') { e.preventDefault(); onClose(); return; }
      if (action !== 'trap' || !ref.current) return;
      const items = Array.from(ref.current.querySelectorAll<HTMLElement>(FOCUSABLE));
      const index = items.indexOf(document.activeElement as HTMLElement);
      const atEdge = index === -1 || (e.shiftKey ? index === 0 : index === items.length - 1);
      if (!atEdge) return;
      e.preventDefault();
      items[trapFocusIndex(index, items.length, e.shiftKey)]?.focus();
    };
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('keydown', onKey);
      document.body.style.overflow = overflow;
      opener?.focus?.({ preventScroll: true });
    };
  }, [open]);
}
