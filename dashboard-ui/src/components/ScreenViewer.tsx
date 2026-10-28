import { useEffect, useState } from "react";

export type Viewing = { url: string; title: string; kind: "image" | "page" };

/** A screen or picture opened over the panel. A link to a new tab did nothing in a window that
 *  blocks new tabs (SP-032: the founder could not open the screens to approve them); this needs
 *  none. A page can be seen at computer or phone width; "nova aba" stays for a real browser. */
export function ScreenViewer({ viewing, onClose }: { viewing: Viewing | null; onClose: () => void }) {
  const [phone, setPhone] = useState(false);
  useEffect(() => {
    if (!viewing) return;
    const key = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, [viewing, onClose]);
  if (!viewing) return null;
  return (
    <div className="fixed inset-0 z-50 flex flex-col bg-black/80 p-3" onClick={onClose}>
      <div className="mb-2 flex items-center gap-3 text-xs text-slate-200" onClick={(e) => e.stopPropagation()}>
        <span className="font-medium">{viewing.title}</span>
        {viewing.kind === "page" && (
          <div className="flex gap-1">
            <button onClick={() => setPhone(false)} className={`rounded px-2 py-0.5 ${phone ? "bg-raised" : "bg-brand text-ink"}`}>Computador</button>
            <button onClick={() => setPhone(true)} className={`rounded px-2 py-0.5 ${phone ? "bg-brand text-ink" : "bg-raised"}`}>Celular (390 px)</button>
          </div>
        )}
        <a href={viewing.url} target="_blank" rel="noreferrer" className="text-sky-300 hover:underline">nova aba ↗</a>
        <button onClick={onClose} className="ml-auto rounded bg-raised px-2 py-0.5 hover:bg-line">Fechar ✕</button>
      </div>
      <div className="flex min-h-0 flex-1 justify-center overflow-auto" onClick={(e) => e.stopPropagation()}>
        {viewing.kind === "image" ? (
          <img src={viewing.url} alt={viewing.title} className="h-auto max-w-full self-start rounded bg-white" />
        ) : (
          <iframe src={viewing.url} title={viewing.title} className="h-full rounded bg-white" style={{ width: phone ? 390 : "min(1280px, 100%)" }} />
        )}
      </div>
    </div>
  );
}
