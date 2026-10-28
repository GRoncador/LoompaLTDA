import { Icon } from "./Icon";

export function Modal({
  title,
  children,
  onClose,
  wide = false,
  className,
  actions,
}: {
  title: React.ReactNode;
  /** buttons beside the close one, e.g. a conversation's trash */
  actions?: React.ReactNode;
  children: React.ReactNode;
  onClose: () => void;
  wide?: boolean;
  className?: string;
}) {
  const widthClass = className || (wide ? "max-w-5xl" : "max-w-2xl");
  return (
    <div className="fixed inset-0 z-40 flex items-center justify-center bg-black/60 p-4" onClick={onClose}>
      <div className={`card w-full !bg-panel ${widthClass} max-h-[90vh] overflow-y-auto p-5`} onClick={(e) => e.stopPropagation()}>
        <div className="mb-3 flex items-center justify-between">
          <h3 className="text-base font-semibold">{title}</h3>
          <div className="flex items-center gap-3">
            {actions}
            <button className="text-slate-400 hover:text-white" onClick={onClose}><Icon name="x" /></button>
          </div>
        </div>
        {children}
      </div>
    </div>
  );
}
