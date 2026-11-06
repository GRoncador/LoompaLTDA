import { Icon } from "./Icon";

export function Modal({
  title,
  children,
  onClose,
  wide = false,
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
  className?: string;
  footer?: React.ReactNode;
}) {
  const widthClass = className || (wide ? "max-w-5xl" : "max-w-2xl");
  return (
    <div className="fixed inset-0 z-40 flex items-center justify-center bg-black/60 p-4" onClick={onClose}>
      <div className={`card w-full !bg-panel ${widthClass} max-h-[92vh] flex flex-col p-5`} onClick={(e) => e.stopPropagation()}>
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
          <div className="mt-3 -mx-5 -mb-5 flex-shrink-0 border-t border-line/80 bg-panel px-5 py-3">
            {footer}
          </div>
        )}
      </div>
    </div>
  );
}
