import { useEffect, useState } from "react";
import type { SprintClosing } from "../types";
import { Icon } from "./Icon";

const clock = (since: string, now: number) => {
  const s = Math.max(0, Math.floor((now - Date.parse(since)) / 1000));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
};

/** The bar under the header while a finished sprint is being closed: the step it is on and how
 * long the close has run. The board showed SP-037 done while the mutation sample, Wonka and the
 * report ran for minutes, and the founder read it as a line with nothing going on (02/11). */
export default function ClosingBar({ closing }: { closing: SprintClosing | null | undefined }) {
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    if (!closing) return;
    const tick = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(tick);
  }, [closing]);
  if (!closing) return null;
  return (
    <div role="status" className="flex items-center gap-3 bg-amber-900/60 px-4 py-2 text-sm text-amber-100">
      <Icon name="flag" className="h-4 w-4 shrink-0 animate-pulse" />
      <span>
        Fechando o {closing.sprint_id}: {closing.label} · {clock(closing.since, now)}. O relatório chega na Caixa de
        Entrada quando terminar; espere antes de pausar a esteira ou montar o próximo sprint.
      </span>
    </div>
  );
}
