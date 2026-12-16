import React, { useId, useLayoutEffect, useRef } from "react";
import { X } from "lucide-react";

import { useAppStore } from "../store/useAppStore";

const activeDialogs: HTMLDivElement[] = [];

interface ModalProps {
  open: boolean;
  title: string;
  onClose: () => void;
  children: React.ReactNode;
  maxWidthClass?: string;
}

export const Modal: React.FC<ModalProps> = ({
  open,
  title,
  onClose,
  children,
  maxWidthClass = "max-w-lg",
}) => {
  const layer = useRef<HTMLDivElement>(null);
  const closeRef = useRef(onClose);
  const titleId = useId();
  const closeId = useId();
  const t = useAppStore(s => s.t);

  useLayoutEffect(() => { closeRef.current = onClose; }, [onClose]);
  useLayoutEffect(() => {
    const node = layer.current;
    if (!open || !node) return;
    const previous = document.activeElement;
    activeDialogs.push(node);
    node.style.zIndex = String(60 + activeDialogs.length);
    // Focus the container, keeping the soft keyboard closed until a field is selected.
    node.focus({ preventScroll: true });
    const onKey = (event: KeyboardEvent) => {
      if (event.defaultPrevented || activeDialogs[activeDialogs.length - 1] !== node) return;
      if (event.key === "Escape") {
        event.preventDefault();
        event.stopImmediatePropagation();
        closeRef.current();
        return;
      }
      if (event.key !== "Tab") return;
      const targets = Array.from(node.querySelectorAll<HTMLElement>(
        'button, a[href], input, textarea, select, [tabindex], [contenteditable="true"]',
      )).filter(el => el.tabIndex >= 0 && !el.matches(":disabled") && el.getClientRects().length > 0 &&
        !el.closest('[hidden], [inert], [aria-hidden="true"]'));
      const first = targets[0], last = targets[targets.length - 1];
      if (!first || !last) {
        event.preventDefault();
        node.focus();
        return;
      }
      const focused = document.activeElement;
      if (!focused || !node.contains(focused) || focused === node || focused === (event.shiftKey ? first : last)) {
        event.preventDefault();
        (event.shiftKey ? last : first).focus();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("keydown", onKey);
      const index = activeDialogs.indexOf(node);
      const top = index === activeDialogs.length - 1;
      if (index >= 0) activeDialogs.splice(index, 1);
      if (top && previous instanceof HTMLElement && previous.isConnected) previous.focus({ preventScroll: true });
    };
  }, [open]);

  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/65 backdrop-blur-sm"
      ref={layer}
      tabIndex={-1}
      role="dialog"
      aria-modal="true"
      aria-labelledby={titleId}
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div
        className={`w-full ${maxWidthClass} max-h-[88vh] flex flex-col rounded-2xl bg-white dark:bg-cockpit-panel border border-slate-200 dark:border-cockpit-border shadow-2xl overflow-hidden`}
      >
        <div className="px-5 py-3.5 flex items-center justify-between border-b border-slate-200 dark:border-cockpit-border">
          <h3 id={titleId} className="font-semibold text-base min-w-0 break-words leading-snug pr-3">{title}</h3>
          <button
            type="button"
            onClick={onClose}
            data-testid="modal-close" aria-label={t("common.close")} aria-labelledby={closeId}
            className="p-1.5 rounded-lg text-slate-400 hover:text-slate-200 hover:bg-white/10 transition-colors"
          >
            <span className="sr-only" id={closeId}>{t("common.close")}</span>
            <X className="w-4 h-4" />
          </button>
        </div>
        <div className="p-5 overflow-y-auto flex-1">{children}</div>
      </div>
    </div>
  );
};
