import { Icon } from "./Icon";

export function Modal({
  title,
  children,
  onClose,
  wide = false,
  full = false,
  className,
  actions,
  footer,
}: {
  title: React.ReactNode;
  /** buttons beside the close one, e.g. a conversation's trash */
  actions?: React.ReactNode;
  children: React.ReactNode;
  onClose: () => void;
  wide?: boolean;
  /** almost the whole screen, a thin margin around (the conversations, founder 20/11) */
  full?: boolean;
  className?: string;
  footer?: React.ReactNode;
}) {
  const widthClass = className || (full ? "max-w-none" : wide ? "max-w-5xl" : "max-w-2xl");
  const size = full ? "h-[calc(100dvh-1rem)] p-4" : "max-h-[92vh] p-5";
  return (
    <div className={`fixed inset-0 z-40 flex items-center justify-center bg-black/60 ${full ? "p-2" : "p-4"}`} onClick={onClose}>
      <div className={`card w-full !bg-panel ${widthClass} ${size} flex flex-col`} onClick={(e) => e.stopPropagation()}>
        <div className="mb-3 flex flex-shrink-0 items-center justify-between">
          <h3 className="text-base font-semibold">{title}</h3>
          <div className="flex items-center gap-3">
            {actions}
            <button className="text-slate-400 hover:text-white" onClick={onClose}><Icon name="x" /></button>
          </div>
        </div>
        <div className="flex-1 overflow-y-auto min-h-0">
          {children}
        </div>
        {footer && (
          <div className={`mt-3 ${full ? "-mx-4 -mb-4 px-4" : "-mx-5 -mb-5 px-5"} flex-shrink-0 border-t border-line/80 bg-panel py-3`}>
            {footer}
          </div>
        )}
      </div>
    </div>
  );
}
