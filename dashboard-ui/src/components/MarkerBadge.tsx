import type { ReactNode } from "react";

/** A story's risk markers as insignia (Founder, 28/10): each has its own shape, symbol and color,
 *  sits beside the complexity, and says its name, what it means and what it changes only on hover.
 *  The markers come from the Master's classification and the plan's paths (engine/phases.py). */
export interface MarkerInfo {
  label: string;
  means: string;
  changes: string;
  color: string;
  shape: ReactNode; // the badge's outline, in a 16×16 box
  symbol: ReactNode; // what is drawn inside it
}

const HEXAGON = <polygon points="8,0.9 14.6,4.6 14.6,11.4 8,15.1 1.4,11.4 1.4,4.6" />;
const SHIELD = <path d="M8 0.9 L14.4 3.3 V7.6 C14.4 11.3 11.6 13.9 8 15.1 C4.4 13.9 1.6 11.3 1.6 7.6 V3.3 Z" />;
const DIAMOND = <polygon points="8,0.6 15.4,8 8,15.4 0.6,8" />;
const MEDAL = <circle cx="8" cy="8" r="7" />;
const BOOKMARK = <path d="M2.6 1.2 H13.4 V15 L8 11.9 L2.6 15 Z" />;
const TILE = <rect x="1.2" y="1.2" width="13.6" height="13.6" rx="3.2" />;
const TRIANGLE = <path d="M8 1 L15.2 14.6 H0.8 Z" strokeLinejoin="round" />;

export const MARKERS: Record<string, MarkerInfo> = {
  schema: {
    label: "Dados guardados",
    means: "mexe no formato dos dados guardados: banco, tabelas ou migração",
    changes: "o plano é revisto antes do código (verificação prévia), com o impacto e como desfazer",
    color: "#a78bfa",
    shape: HEXAGON,
    symbol: (
      <g fill="none" strokeWidth="1.2">
        <ellipse cx="8" cy="5.4" rx="3.1" ry="1.25" />
        <path d="M4.9 5.4 V10.6 A3.1 1.25 0 0 0 11.1 10.6 V5.4" />
        <path d="M4.9 8 A3.1 1.25 0 0 0 11.1 8" />
      </g>
    ),
  },
  security: {
    label: "Segurança",
    means: "mexe em login, permissões, pagamento, credenciais ou na proteção contra código de terceiros",
    changes: "o plano é revisto antes do código, e um achado de segurança do Inspector bloqueia a entrega",
    color: "#f87171",
    shape: SHIELD,
    symbol: (
      <g stroke="none">
        <circle cx="8" cy="6.6" r="1.6" />
        <path d="M7.3 7.6 L6.8 11.2 H9.2 L8.7 7.6 Z" />
      </g>
    ),
  },
  infra: {
    label: "Infraestrutura",
    means: "mexe em publicação, CI, ferramentas de build ou no ambiente do servidor",
    changes: "o plano é revisto antes do código; a insígnia sai se o plano mostrar que não toca nisso",
    color: "#fb923c",
    shape: DIAMOND,
    symbol: (
      <g fill="none" strokeWidth="1.3" strokeLinecap="round" strokeLinejoin="round">
        <path d="M8 4.6 V9.6" />
        <path d="M6 6.6 L8 4.6 L10 6.6" />
        <path d="M5.4 11.2 H10.6" />
      </g>
    ),
  },
  personal: {
    label: "Dados pessoais",
    means: "guarda ou mostra dados de pessoas: nome, contato, documentos, localização ou comportamento",
    changes: "a especificação passa por uma revisão de conformidade antes do código",
    color: "#2dd4bf",
    shape: MEDAL,
    symbol: (
      <g stroke="none">
        <circle cx="8" cy="6" r="1.85" />
        <path d="M4.6 11.6 C5.1 9.2 10.9 9.2 11.4 11.6 Z" />
      </g>
    ),
  },
  study: {
    label: "Estudo",
    means: "precisa de fatos de fora do código antes da especificação: uma lei, termos de um fornecedor, o mercado",
    changes: "ganha uma etapa de estudo, com fontes, antes da especificação",
    color: "#a3e635",
    shape: BOOKMARK,
    symbol: (
      <g fill="none" strokeWidth="1.3" strokeLinecap="round">
        <circle cx="7.5" cy="6.1" r="2" />
        <path d="M9 7.6 L10.6 9.2" />
      </g>
    ),
  },
  analytics: {
    label: "Métricas",
    means: "mede como as pessoas usam o produto",
    changes: "vira uma pesquisa conduzida pelo Metrics Loompa, não código",
    color: "#38bdf8",
    shape: TILE,
    symbol: (
      <g stroke="none">
        <rect x="4.3" y="8.6" width="1.7" height="3.4" rx="0.4" />
        <rect x="7.15" y="6.4" width="1.7" height="5.6" rx="0.4" />
        <rect x="10" y="4.2" width="1.7" height="7.8" rx="0.4" />
      </g>
    ),
  },
  debt: {
    label: "Dívida técnica",
    means: "limpeza ou refatoração do código, sem mudar o que a pessoa vê ou faz",
    changes: "nada no caminho da história; a insígnia só diz o que ela é",
    color: "#fbbf24",
    shape: TRIANGLE,
    symbol: (
      <g fill="none" strokeWidth="1.25" strokeLinecap="round" strokeLinejoin="round">
        <path d="M9.9 6.4 L7.9 9.6" />
        <path d="M6.2 9.6 H9.4 L8.9 12.6 H6.7 Z" />
      </g>
    ),
  },
};

export function markerHint(m: string): string {
  const info = MARKERS[m];
  return info ? `${info.label}: ${info.means}.\nO que muda: ${info.changes}.` : m;
}

/** One insignia; `size` in px. An unknown marker shows a neutral dot with its raw name. */
export function MarkerBadge({ marker, size = 15 }: { marker: string; size?: number }) {
  const info = MARKERS[marker];
  if (!info) return <span className="text-[9px] text-slate-400" title={marker}>•</span>;
  return (
    <span className="inline-flex cursor-default items-center" title={markerHint(marker)} aria-label={info.label}>
      <svg width={size} height={size} viewBox="0 0 16 16" className="drop-shadow-[0_0_2px_rgba(0,0,0,0.6)]" style={{ color: info.color }}>
        <g fill="currentColor" fillOpacity="0.2" stroke="currentColor" strokeWidth="1.1">{info.shape}</g>
        <g fill="currentColor" stroke="currentColor">{info.symbol}</g>
      </svg>
    </span>
  );
}
