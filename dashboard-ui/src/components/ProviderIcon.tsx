import React from "react";
import aaMark from "../assets/providers/artificialanalysis.png";

interface ProviderIconProps {
  provider: string;
  model?: string;
  className?: string;
}

/** The API providers a factory can hold a key for, in the order the settings screen lists them.
 * `xai` is the company behind Grok; `google` is the vendor tag OpenRouter uses for Gemini. */
export const PROVIDER_NAMES: Record<string, string> = {
  openrouter: "OpenRouter",
  gemini: "Google Gemini",
  anthropic: "Anthropic Claude",
  openai: "OpenAI (ChatGPT)",
  xai: "xAI (Grok)",
  deepseek: "DeepSeek",
  xiaomi: "Xiaomi MiMo",
  zai: "Z.AI (GLM)",
  alibaba: "Alibaba Qwen",
  moonshot: "Moonshot Kimi",
  minimax: "MiniMax",
  opencode_go: "OpenCode Go",
  ollama: "Ollama (local)",
  tavily: "Tavily",
  artificial_analysis: "Artificial Analysis",
};

export const VENDOR_NAMES: Record<string, string> = {
  openai: "OpenAI",
  anthropic: "Anthropic",
  google: "Google Gemini",
  gemini: "Google Gemini",
  deepseek: "DeepSeek",
  meta: "Meta Llama",
  "meta-llama": "Meta Llama",
  qwen: "Qwen (Alibaba)",
  alibaba: "Qwen (Alibaba)",
  "x-ai": "xAI (Grok)",
  xai: "xAI (Grok)",
  grok: "xAI (Grok)",
  opencode_go: "OpenCode Go",
  ollama: "Ollama (local)",
  tavily: "Tavily",
  mistral: "Mistral AI",
  mistralai: "Mistral AI",
  "z-ai": "Z.ai (Zhipu)",
  glm: "Z.ai (Zhipu)",
  openrouter: "OpenRouter",
  groq: "Groq",
  amazon: "Amazon Nova",
  microsoft: "Microsoft",
  nvidia: "NVIDIA",
  cohere: "Cohere",
  perplexity: "Perplexity",
  moonshotai: "Moonshot AI",
  minimax: "MiniMax",
  bytedance: "ByteDance",
  baidu: "Baidu",
  tencent: "Tencent",
  xiaomi: "Xiaomi",
};

export function normalizeVendor(provider: string, model?: string): string {
  const p = (provider || "").toLowerCase().replace(/^~/, "");
  const m = (model || "").toLowerCase().replace(/^~/, "");

  if ((p === "openrouter" || !p) && m.includes("/")) {
    return m.split("/")[0].replace(/^~/, "");
  }
  if (p.includes("/")) {
    return p.split("/")[0].replace(/^~/, "");
  }
  if (m.startsWith("gpt") || m.startsWith("o1") || m.startsWith("o3") || m.startsWith("chatgpt")) return "openai";
  if (m.startsWith("claude")) return "anthropic";
  if (m.startsWith("gemini")) return "google";
  if (m.startsWith("deepseek")) return "deepseek";
  if (m.startsWith("llama")) return "meta";
  if (m.startsWith("qwen")) return "qwen";
  if (m.startsWith("grok")) return "x-ai";
  if (p === "xai") return "x-ai";
  if (p === "zai") return "z-ai";
  if (p === "moonshot") return "moonshotai";
  if (p === "gemini") return "google";
  if (m.startsWith("mistral") || m.startsWith("codestral")) return "mistralai";
  if (m.startsWith("glm")) return "z-ai";

  return p;
}

/**
 * Cleans the model display name by stripping brand/provider prefixes.
 * Examples:
 * - "DeepSeek: DeepSeek V4 Flash Latest" -> "DeepSeek V4 Flash Latest"
 * - "Z.ai: GLM Flash Latest (hoje: Z.ai: GLM-4-Flash)" -> "GLM Flash Latest (hoje: GLM-4-Flash)"
 * - "OpenAI: GPT Luna Latest (hoje: OpenAI: GPT-4.1-mini)" -> "GPT Luna Latest (hoje: GPT-4.1-mini)"
 * - "OpenAI: GPT-4o Mini" -> "GPT-4o Mini"
 * - "Meta: Llama 3.3 70B Instruct" -> "Llama 3.3 70B Instruct"
 */
export function cleanModelName(name: string): string {
  if (!name) return "";
  let s = name;
  // 1. Remove provider prefix inside target alias, e.g. "(hoje: Z.ai: GLM-4-Flash)" -> "(hoje: GLM-4-Flash)"
  s = s.replace(/\(hoje:\s*[^:]+:\s*/gi, "(hoje: ");
  // 2. Remove leading provider prefix like "OpenAI: ", "DeepSeek: ", "Z.ai: ", "~Z.ai: "
  s = s.replace(/^([~]?)[A-Za-z0-9._ -]+:\s*/, "$1");
  return s.trim();
}

/**
 * Strips the provider namespace from a model id (e.g. "openai/gpt-4o-mini" -> "gpt-4o-mini", "~z-ai/glm-flash" -> "~glm-flash")
 */
export function cleanModelId(id: string): string {
  if (!id) return "";
  if (id.includes("/")) {
    const isAlias = id.startsWith("~");
    const parts = id.replace(/^~/, "").split("/");
    return isAlias ? `~${parts.slice(1).join("/")}` : parts.slice(1).join("/");
  }
  return id;
}

// The real marks (LobeHub Icons, MIT; assets/providers/README.md). A mono mark draws in
// currentColor, a "-color" one in its own colours.
const SVGS = import.meta.glob("../assets/providers/*.svg", { query: "?raw", import: "default", eager: true }) as Record<string, string>;
const svg = (name: string) => SVGS[`../assets/providers/${name}.svg`];

const MARKS: Record<string, string> = {
  openai: "openai",
  anthropic: "anthropic",
  google: "gemini-color",
  gemini: "gemini-color",
  deepseek: "deepseek-color",
  meta: "meta-color",
  "meta-llama": "meta-color",
  qwen: "qwen-color",
  alibaba: "qwen-color",
  "x-ai": "xai",
  xai: "xai",
  grok: "grok",
  mistral: "mistral-color",
  mistralai: "mistral-color",
  "z-ai": "zai",
  zai: "zai",
  glm: "zai",
  openrouter: "openrouter",
  ollama: "ollama",
  tavily: "tavily-color",
  xiaomi: "xiaomimimo",
  moonshot: "moonshot",
  moonshotai: "moonshot",
  minimax: "minimax-color",
  opencode: "opencode",
  opencode_go: "opencode",
  nvidia: "nvidia-color",
  cohere: "cohere-color",
  perplexity: "perplexity-color",
  bytedance: "bytedance-color",
  "bytedance-seed": "bytedance-color",
  tencent: "tencent-color",
  stepfun: "stepfun-color",
  meituan: "longcat-color",
  baidu: "baidu-color",
};

export function ProviderIcon({ provider, model, className = "w-4 h-4 inline-block" }: ProviderIconProps) {
  const vendor = normalizeVendor(provider, model);
  // No `title` here: Safari turns a title on an inline element into a question-mark cursor and
  // never shows the text. Whatever needs a name shows it next to the mark instead.
  if (vendor === "artificial_analysis") {
    return (
      <span className="inline-flex items-center justify-center" aria-hidden="true">
        <img src={aaMark} alt="" className={`${className} rounded-sm`} />
      </span>
    );
  }
  const raw = MARKS[vendor] ? svg(MARKS[vendor]) : undefined;
  if (raw) {
    // the file's own size (1em) and title go: the class sizes it, the hover names it
    const sized = raw.replace(/<title>.*?<\/title>/, "").replace(/ height="1em"/, ' height="100%"').replace(/ width="1em"/, ' width="100%"');
    return <span className={`inline-flex items-center justify-center ${className}`} aria-hidden="true" dangerouslySetInnerHTML={{ __html: sized }} />;
  }
  return (
    <span className="inline-flex items-center justify-center" aria-hidden="true">
      <span className="inline-flex items-center justify-center rounded bg-slate-800 text-[10px] font-bold text-slate-300 uppercase px-1 py-0.5 border border-slate-700">
        {vendor.slice(0, 3)}
      </span>
    </span>
  );
}

/**
 * A provider's mark next to its name — what the providers tab lists and what a provider select
 * shows while it is open. Once one is chosen, only the mark stays (the `nameless` variant).
 */
export function ProviderBadge({
  provider,
  nameless = false,
  className = "w-4 h-4",
}: {
  provider: string;
  nameless?: boolean;
  className?: string;
}) {
  const name = PROVIDER_NAMES[provider] || VENDOR_NAMES[normalizeVendor(provider)] || provider;
  return (
    <span className="inline-flex items-center gap-1.5 min-w-0">
      <ProviderIcon provider={provider} className={`${className} flex-shrink-0 text-slate-300`} />
      {!nameless && <span className="truncate">{name}</span>}
    </span>
  );
}

/** The name a person reads for a model: "Fabricante: Modelo", and what an alias points to today. */
export function fullModelName(name: string, id: string): string {
  return name && name !== id ? name : id;
}
