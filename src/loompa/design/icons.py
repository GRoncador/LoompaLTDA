"""Iconography and vector UI asset management for the Loompa software factory.

Replaces raster diffusion and noisy vtracer tracing for UI icons with clean,
deterministic vector components and library introspection.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

# Supported icon libraries detectable in package.json
ICON_LIBRARIES = {
    "lucide-react": "lucide-react",
    "lucide-vue-next": "lucide-vue-next",
    "lucide-svelte": "lucide-svelte",
    "lucide": "lucide",
    "@heroicons/react": "@heroicons/react",
    "@radix-ui/react-icons": "@radix-ui/react-icons",
    "@tabler/icons-react": "@tabler/icons-react",
}

# Universal canonical icons supported out of the box
CANONICAL_ICONS: dict[str, str] = {
    "search": '<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="11" cy="11" r="8"/><path d="m21 21-4.3-4.3"/></svg>',
    "settings": '<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12.22 2h-.44a2 2 0 0 0-2 2v.18a2 2 0 0 1-1 1.73l-.43.25a2 2 0 0 1-2 0l-.15-.08a2 2 0 0 0-2.73.73l-.22.38a2 2 0 0 0 .73 2.73l.15.1a2 2 0 0 1 1 1.72v.51a2 2 0 0 1-1 1.74l-.15.09a2 2 0 0 0-.73 2.73l.22.38a2 2 0 0 0 2.73.73l.15-.08a2 2 0 0 1 2 0l.43.25a2 2 0 0 1 1 1.73V20a2 2 0 0 0 2 2h.44a2 2 0 0 0 2-2v-.18a2 2 0 0 1 1-1.73l.43-.25a2 2 0 0 1 2 0l.15.08a2 2 0 0 0 2.73-.73l.22-.39a2 2 0 0 0-.73-2.73l-.15-.08a2 2 0 0 1-1-1.74v-.5a2 2 0 0 1 1-1.74l.15-.09a2 2 0 0 0 .73-2.73l-.22-.38a2 2 0 0 0-2.73-.73l-.15.08a2 2 0 0 1-2 0l-.43-.25a2 2 0 0 1-1-1.73V4a2 2 0 0 0-2-2z"/><circle cx="12" cy="12" r="3"/></svg>',
    "user": '<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M19 21v-2a4 4 0 0 0-4-4H9a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/></svg>',
    "check": '<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="20 6 9 17 4 12"/></svg>',
    "close": '<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg>',
    "alert": '<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><line x1="12" y1="8" x2="12" y2="12"/><line x1="12" y1="16" x2="12.01" y2="16"/></svg>',
    "trash": '<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="3 6 5 6 21 6"/><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/></svg>',
    "edit": '<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M17 3a2.85 2.83 0 1 1 4 4L7.5 20.5 2 22l1.5-5.5Z"/></svg>',
    "chevron-right": '<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="9 18 15 12 9 6"/></svg>',
    "chevron-left": '<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="15 18 9 12 15 6"/></svg>',
    "menu": '<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><line x1="4" y1="12" x2="20" y2="12"/><line x1="4" y1="6" x2="20" y2="6"/><line x1="4" y1="18" x2="20" y2="18"/></svg>',
}

# Fuzzy synonym mapping to normalize hallucinated names
SYNONYM_FALLBACKS: dict[str, str] = {
    "gear": "settings",
    "cog": "settings",
    "preferences": "settings",
    "options": "settings",
    "magnifier": "search",
    "find": "search",
    "lookup": "search",
    "profile": "user",
    "account": "user",
    "person": "user",
    "avatar": "user",
    "ok": "check",
    "success": "check",
    "done": "check",
    "cross": "close",
    "cancel": "close",
    "x": "close",
    "warning": "alert",
    "error": "alert",
    "danger": "alert",
    "delete": "trash",
    "remove": "trash",
    "pencil": "edit",
    "modify": "edit",
    "arrow-right": "chevron-right",
    "next": "chevron-right",
    "back": "chevron-left",
    "arrow-left": "chevron-left",
    "hamburger": "menu",
    "nav": "menu",
}


def detect_icon_library(root: Path) -> str | None:
    """Inspects package.json to identify an installed icon package."""
    pkg_file = Path(root) / "package.json"
    if not pkg_file.is_file():
        return None
    try:
        data = json.loads(pkg_file.read_text("utf-8"))
        deps = {**data.get("dependencies", {}), **data.get("devDependencies", {})}
        for key, lib in ICON_LIBRARIES.items():
            if key in deps:
                return lib
    except Exception:
        pass
    return None


def resolve_canonical_icon(name: str) -> tuple[str, str]:
    """Resolves an icon name to a canonical identifier and its verified clean SVG markup.

    Returns:
        (canonical_name, svg_markup)
    """
    clean = re.sub(r"[^\w-]", "", name.strip().lower().replace("_", "-"))
    if clean in CANONICAL_ICONS:
        return clean, CANONICAL_ICONS[clean]
    if clean in SYNONYM_FALLBACKS:
        canon = SYNONYM_FALLBACKS[clean]
        return canon, CANONICAL_ICONS[canon]
    # Default fallback to check or search
    return "check", CANONICAL_ICONS["check"]
