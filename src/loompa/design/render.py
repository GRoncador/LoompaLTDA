"""Pictures of pages at the two widths, with what code can see in them (plan 15.4 §6, 15.6).

The same headless Chrome the smoke uses (ADR-0030): each page is opened, laid out at 1280 and at
390 px, photographed, and checked in code — a page that scrolls sideways or an element sticking
out of its box, and, when axe-core ships with the package, the accessibility rules it reports as
serious or critical. No model looks at anything here.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from loompa import smoke
from loompa.smoke import (
    LAYOUT_PROBE,
    VIEWPORTS,
    SmokeResult,
    _screenshot,
    browser_page,
    find_chrome,
    layout_problems,
)

AXE_JS = Path(__file__).with_name("axe.min.js")
AXE_IMPACTS = ("serious", "critical")
PAGE_SETTLE_S = 1.0
AXE_RUN = """(async () => {
  const r = await axe.run(document, {resultTypes: ['violations']});
  return JSON.stringify(r.violations.map(v => ({id: v.id, impact: v.impact, help: v.help,
    nodes: v.nodes.length, target: (v.nodes[0] && v.nodes[0].target || []).join(' ')})));
})()"""


@dataclass
class PageLook:
    url: str
    shots: dict[str, Path] = field(default_factory=dict)  # viewport -> picture
    layout: dict[str, str] = field(default_factory=dict)  # key -> problem, as the smoke reports
    errors: list[str] = field(default_factory=list)  # JavaScript errors in the page
    a11y: list[dict] = field(default_factory=list)  # axe-core violations, serious and critical
    fonts: dict[str, str] = field(default_factory=dict)  # element -> computed font-family
    # selectors of the setup's actions that matched nothing: the approved state was not reached
    setup_missed: list[str] = field(default_factory=list)
    html: str = ""  # the page as the browser built it, when `look_at(markup=True)`

    @property
    def problems(self) -> list[str]:
        out = list(self.layout.values())
        out += [f"JavaScript error in the page: {e}" for e in dict.fromkeys(self.errors)][:3]
        out += [
            f"accessibility ({v.get('impact')}): {v.get('help')} — {v.get('nodes')} element(s), "
            f"first at {v.get('target') or 'the page'}"
            for v in self.a11y
        ]
        return out


def axe_available() -> bool:
    return AXE_JS.is_file()


async def look_at(
    pages: list[tuple[str, Path]] | list[tuple[str, Path, dict[str, Any] | None]],
    *,
    chrome: str | None = None,
    accessibility: bool = True,
    settle_s: float | None = None,
    markup: bool = False,
    session: Any = None,
) -> list[PageLook] | None:
    """Open each `(url, picture prefix[, setup])` and photograph it at both widths, as
    `<prefix>.desktop.png` and `<prefix>.mobile.png`. None when there is no browser to look with.
    A setup with `session` opens its page signed in with `session` (`loompa.session.Session`):
    its cookies and its local storage, cleared again after that page."""
    browser = chrome if chrome is not None else find_chrome()
    if not browser or not pages:
        return None
    axe_src = AXE_JS.read_text(encoding="utf-8") if accessibility and axe_available() else ""
    out: list[PageLook] = []
    async with browser_page(browser) as page:
        if page is None:
            return None
        for entry in pages:
            url, prefix = entry[0], entry[1]
            setup = entry[2] if len(entry) > 2 else None
            look = PageLook(url=url)
            page.errors.clear()
            await page.viewport(*VIEWPORTS[0][1:])
            script_id = ""
            signed = bool(setup and setup.get("session") and session is not None)
            if signed:
                await page.call(
                    "Network.setCookies",
                    cookies=[{"url": url, **c} if not c.get("domain") else c for c in session.cookies],
                )
                # the session's storage first, the screen's own entries over it
                setup = {**setup, "storage": {**session.storage_for(url), **(setup.get("storage") or {})}}
            if setup:
                # the state the approved screen shows, set before the page's own code runs:
                # tamagotchi S-079 (13/10) drew "the gift of the day" and every picture showed
                # a first visit, so the comparison could never pass
                added = await page.call(
                    "Page.addScriptToEvaluateOnNewDocument", source=setup_script(setup)
                )
                script_id = str(added.get("identifier") or "")
            at_ms = (setup or {}).get("at_ms")
            actions = (setup or {}).get("actions") or []
            failed = await _request(page, url, (setup or {}).get("requests") or [])
            await page.call("Page.navigate", url=url)
            await page.settle(
                at_ms / 1000 if at_ms is not None else PAGE_SETTLE_S if settle_s is None else settle_s
            )
            missed = await _act(page, actions)
            patch = (setup or {}).get("patch")
            missed |= await _patch(page, patch)
            for viewport, width, height, mobile in VIEWPORTS:
                await page.viewport(width, height, mobile)
                if at_ms is not None:
                    # an animation's moment: each width loads again and is photographed there
                    await page.call("Page.navigate", url=url)
                    await page.settle(at_ms / 1000)
                    missed |= await _act(page, actions)
                    missed |= await _patch(page, patch)
                else:
                    await page.settle(smoke.LAYOUT_SETTLE_S)
                seen = await page.evaluate(LAYOUT_PROBE)
                look.layout.update(layout_problems(viewport, json.loads(seen or "{}")))
                shot = SmokeResult()
                target = prefix.with_name(f"{prefix.name}.{viewport}.png")
                await _screenshot(page.call, target, width, shot)
                if shot.shots:
                    look.shots[viewport] = target
            try:
                look.fonts = json.loads(await page.evaluate(FONT_PROBE) or "{}")
            except ValueError:
                look.fonts = {}
            if axe_src:
                await page.viewport(*VIEWPORTS[0][1:])
                await page.evaluate(axe_src)
                raw = await page.evaluate(AXE_RUN, await_promise=True)
                try:
                    found = json.loads(raw or "[]")
                except ValueError:
                    found = []
                look.a11y = [v for v in found if v.get("impact") in AXE_IMPACTS]
            if markup:
                look.html = await page.evaluate("document.documentElement.outerHTML") or ""
            look.errors = list(page.errors)
            # a state the setup does not reach is said, not photographed as if it were reached
            look.setup_missed = sorted(missed) + failed
            if signed:
                await page.call("Network.clearBrowserCookies")  # the next page starts signed out
            if script_id:
                await page.call("Page.removeScriptToEvaluateOnNewDocument", identifier=script_id)
                # the next page starts from a clean origin, not from this screen's saved data
                await page.evaluate("try { localStorage.clear(); sessionStorage.clear() } catch (e) {}")
            out.append(look)
    return out


# the font each kind of text is drawn in, as the browser resolved it
FONT_PROBE = """JSON.stringify(Object.fromEntries(['body', 'h1', 'h2', 'p', 'button']
  .map((s) => [s, document.querySelector(s)])
  .filter(([, el]) => el)
  .map(([s, el]) => [s, getComputedStyle(el).fontFamily])))"""


def setup_script(setup: dict[str, Any]) -> str:
    """JavaScript run before the page's code: the screen's saved data in localStorage and, when
    given, the device's user agent and a clock fixed at that moment (new Date() and Date.now()
    start there and move on)."""
    storage = setup.get("storage") or {}
    lines = ["try { localStorage.clear();"]
    lines += [
        f"localStorage.setItem({json.dumps(k)}, {json.dumps(v)});" for k, v in storage.items()
    ]
    lines.append("} catch (e) {}")
    if agent := setup.get("user_agent"):
        lines.append(
            "try { Object.defineProperty(Navigator.prototype, 'userAgent',"
            f" {{get: () => {json.dumps(agent)}, configurable: true}}); }} catch (e) {{}}"
        )
    if clock := setup.get("clock"):
        lines.append(
            "(() => { const Real = Date; const start = Real.now();"
            f" const at = new Real({json.dumps(clock)}).getTime();"
            " const now = () => at + (Real.now() - start);"
            " class Fixed extends Real { constructor(...a) { super(...(a.length ? a : [now()])); } }"
            " Fixed.now = now; Fixed.parse = Real.parse; Fixed.UTC = Real.UTC;"
            " globalThis.Date = Fixed; })();"
        )
    return "\n".join(lines)


# one setup action on the loaded page, as the founder would do it: a click, a value typed into a
# field or picked in a list, with the events the page's code listens to. "" when it was done.
ACT_SCRIPT = """((a) => { const el = document.querySelector(a.selector); if (!el) return a.selector;
  if (a.do === 'click') { el.click(); return ''; }
  el.focus(); el.value = a.value;
  el.dispatchEvent(new Event('input', {bubbles: true}));
  el.dispatchEvent(new Event('change', {bubbles: true})); return ''; })"""


REQUEST_SCRIPT = """(async (rs) => { const out = [];
  for (const r of rs) {
    try {
      const res = await fetch(r.path, {method: r.method, credentials: 'include',
        headers: r.body === undefined ? {} : {'Content-Type': 'application/json'}, body: r.body});
      if (!res.ok) out.push(`request ${r.method} ${r.path} answered ${res.status}`);
    } catch (e) { out.push(`request ${r.method} ${r.path} failed: ${e}`); }
  }
  return JSON.stringify(out); })"""


async def _request(page: Any, url: str, requests: list[dict[str, Any]]) -> list[str]:
    """The screen's calls to the product's own API, made from its origin before the route opens
    (ADR-0084 §6); what failed. A drawn screen (a file) has no backend: nothing is sent."""
    from urllib.parse import urlparse

    parts = urlparse(url)
    if not requests or parts.scheme not in ("http", "https"):
        return []
    await page.call("Page.navigate", url=f"{parts.scheme}://{parts.netloc}/")
    await page.settle(smoke.LAYOUT_SETTLE_S)
    raw = await page.evaluate(f"{REQUEST_SCRIPT}({json.dumps(requests)})", await_promise=True)
    try:
        return [str(x) for x in json.loads(raw or "[]")]
    except ValueError:
        return []


# a screen's patch on the running page (plan 28.1, U1; item 1 of 10/11): the UX's snippet put in
# place by the browser itself, so any selector works and what the page's scripts drew stays
PATCH_SCRIPT = """((p) => { try { const el = document.querySelector(p.selector);
  if (!el) return p.selector;
  if (p.action === 'inner') el.innerHTML = p.html;
  else if (p.action === 'append') el.insertAdjacentHTML('beforeend', p.html);
  else if (p.action === 'prepend') el.insertAdjacentHTML('afterbegin', p.html);
  else el.outerHTML = p.html;
  return 'ok'; } catch (e) { return p.selector; } })"""


async def _patch(page: Any, patch: dict[str, Any] | None) -> set[str]:
    """Apply a screen's patch to the loaded page; the selector when it matched nothing."""
    if not patch or not patch.get("selector"):
        return set()
    try:
        found = await page.evaluate(f"{PATCH_SCRIPT}({json.dumps(patch)})")
    except Exception:  # noqa: BLE001 - a selector the browser refuses matched nothing
        found = str(patch.get("selector"))
    await page.settle(smoke.LAYOUT_SETTLE_S)
    # "ok" only when it ran: an evaluation that failed comes back empty, never as done
    return set() if found == "ok" else {str(found or patch.get("selector"))}


async def _act(page: Any, actions: list[dict[str, Any]]) -> set[str]:
    """Run a screen's setup actions in order; the selectors that matched no element."""
    missed: set[str] = set()
    for a in actions:
        if found := await page.evaluate(f"{ACT_SCRIPT}({json.dumps(a)})"):
            missed.add(str(found))
        await page.settle(smoke.LAYOUT_SETTLE_S)
    return missed


def file_url(path: Path) -> str:
    return Path(path).resolve().as_uri()
