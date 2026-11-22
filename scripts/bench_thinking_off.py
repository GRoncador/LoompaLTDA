"""Usage: bench_thinking_off.py <factory folder> <n> <out.json>

Item 7 (plan of 20/11): S-001's heaviest Worker calls replayed with MiMo's thinking off.
Same messages, same tools, same model and provider; only reasoning_effort="none"."""
import asyncio
import glob
import json
import sys
import time
from pathlib import Path

from loompa.aci.tools import TOOL_SPECS
from loompa.config.secrets import Secrets
from loompa.factory import Factory
from loompa.llm.providers import Message, ToolCall, build_provider
from loompa.trace import read_trace

root = Path(sys.argv[1])  # the factory folder
f = Factory.open(root)
prov = build_provider("opencode_go", f.config.providers["opencode_go"], secrets=Secrets.load(root))
N = int(sys.argv[2]) if len(sys.argv) > 2 else 8

def msgs(t, hashes):
    out = []
    for h in hashes:
        d = t.messages[h]
        calls = [ToolCall(c.get("id", ""), c["name"], c.get("arguments") or {}) for c in d.get("tool_calls") or []]
        out.append(Message(d["role"], str(d.get("content") or ""), tool_calls=calls,
                           tool_call_id=d.get("tool_call_id"), name=d.get("name")))
    return out

cases = []
for path in sorted(glob.glob(str(root / ".loompa/traces/SF-00*.jsonl"))):
    t = read_trace(Path(path))
    for s in t.spans:
        a = s.get("attrs") or {}
        if s.get("kind") != "llm" or a.get("role") != "worker" or s.get("status") != "ok":
            continue
        if a.get("provider") != "opencode_go" or (a.get("output_tokens") or 0) < 25000:
            continue
        if any(h not in t.messages for h in a.get("messages") or []):
            continue
        resp = t.messages.get(str(a.get("response") or "")) or {}
        cases.append(dict(story=s.get("story"), model=a["model"], tier=a.get("tier"), out=a["output_tokens"],
                          reasoning=a.get("reasoning_tokens"), ms=s.get("ms"), tools=a.get("tools") or [],
                          messages=msgs(t, a["messages"]),
                          recorded=[(c["name"], json.dumps(c.get("arguments"), ensure_ascii=False)[:160]) for c in resp.get("tool_calls") or []]))
# spread: the heaviest per model, alternating
flash = sorted([c for c in cases if "flash" in c["model"]], key=lambda c: -c["out"])
pro = sorted([c for c in cases if "pro" in c["model"]], key=lambda c: -c["out"])
picked = (flash[: N // 2] + pro[: N - N // 2])
print(f"{len(cases)} heavy calls found; replaying {len(picked)}", flush=True)

async def one(i, c):
    tools = [t for t in TOOL_SPECS if t["name"] in c["tools"]]
    t0 = time.monotonic()
    try:
        r = await prov.complete(c["model"], c["messages"], tools=tools, max_tokens=96000, reasoning_effort="none", temperature=0.2)
        got = [(tc.name, json.dumps(tc.arguments, ensure_ascii=False)[:160]) for tc in r.tool_calls]
        res = dict(out=r.output_tokens, reasoning=r.reasoning_tokens, ms=int((time.monotonic()-t0)*1000), finish=r.finish_reason, calls=got, text=(r.text or "")[:300])
    except Exception as e:
        res = dict(error=f"{type(e).__name__}: {e}"[:300], ms=int((time.monotonic()-t0)*1000))
    row = {k: v for k, v in c.items() if k != "messages"} | {"replay": res}
    print(json.dumps(row, ensure_ascii=False), flush=True)
    return row

async def main():
    rows = await asyncio.gather(*(one(i, c) for i, c in enumerate(picked)))
    Path(sys.argv[3]).write_text(json.dumps(rows, ensure_ascii=False, indent=1))
asyncio.run(main())
