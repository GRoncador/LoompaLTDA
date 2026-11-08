"""The product's current look, read in code (ADR-0084 §2).

An existing product already has a palette, fonts and usually a component kit: Tailwind's theme
(`tailwind.config.*`, or `@theme` in a stylesheet on Tailwind 4), CSS custom properties on
`:root`, a kit such as shadcn/ui, MUI or Vuetify, and a folder of its own components. The UX
reads files with its tools, but a model that greps a few files guesses the rest; this module
gives it the facts first, so the base's first alternative starts from what users already see,
the screens reuse the components the product has, and the Worker maps the tokens into the
product's own theme instead of a parallel set of variables.

Everything here is best effort and bounded: a file that cannot be read is skipped, and nothing
is ever written.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from loompa.design import colours_in

SKIP = {".git", ".loompa", "node_modules", ".venv", "venv", "dist", "build", ".next", "coverage"}
STYLE_SUFFIXES = (".css", ".scss", ".sass", ".less")
TAILWIND_CONFIGS = (
    "tailwind.config.js",
    "tailwind.config.ts",
    "tailwind.config.cjs",
    "tailwind.config.mjs",
)
# package -> the kit's name as the prompt says it (most popular first)
UI_KITS = {
    "@mui/material": "MUI (Material UI)",
    "@chakra-ui/react": "Chakra UI",
    "antd": "Ant Design",
    "@mantine/core": "Mantine",
    "react-bootstrap": "React Bootstrap",
    "bootstrap": "Bootstrap",
    "vuetify": "Vuetify",
    "quasar": "Quasar",
    "element-plus": "Element Plus",
    "primereact": "PrimeReact",
    "primevue": "PrimeVue",
    "daisyui": "daisyUI",
    "flowbite": "Flowbite",
    "@headlessui/react": "Headless UI",
    "@radix-ui/themes": "Radix Themes",
    "@angular/material": "Angular Material",
    "@ionic/react": "Ionic",
    "@ionic/vue": "Ionic",
    "react-native-paper": "React Native Paper",
    "nativewind": "NativeWind",
}
ICON_KITS = {
    "lucide-react": "lucide-react",
    "lucide-vue-next": "lucide-vue-next",
    "@heroicons/react": "Heroicons",
    "@radix-ui/react-icons": "Radix Icons",
    "@tabler/icons-react": "Tabler Icons",
    "react-icons": "react-icons",
    "@fortawesome/fontawesome-svg-core": "Font Awesome",
    "@mui/icons-material": "Material Icons",
    "@expo/vector-icons": "Expo vector icons",
}
COMPONENT_DIRS = (
    "src/components",
    "components",
    "app/components",
    "src/app/components",
    "src/lib/components",
    "src/ui",
    "lib/components",
)
NATIVE_MOBILE = {
    "react-native": "React Native",
    "expo": "Expo",
}
MAX_FILES = 400
MAX_VARIABLES = 60

_ROOT_BLOCK = re.compile(r"(?::root|\.dark|\[data-theme[^\]]*\]|@theme[^{]*)\s*\{([^}]*)\}", re.S)
_VAR = re.compile(r"(--[\w-]+)\s*:\s*([^;}\n]+)")
_FONT = re.compile(r"font-family\s*:\s*([^;}\n]+)", re.I)
_TW_COLOUR = re.compile(r"""['"]?([\w-]+)['"]?\s*:\s*['"](#[0-9a-fA-F]{3,8}|(?:rgb|hsl)a?\([^)'"]+\))['"]""")


@dataclass
class Theme:
    tailwind: str = ""  # "3" (config file), "4" (@theme / @import "tailwindcss"), or ""
    variables: dict[str, str] = field(default_factory=dict)  # CSS custom properties
    tailwind_colours: dict[str, str] = field(default_factory=dict)  # theme.extend.colors
    fonts: list[str] = field(default_factory=list)  # most used font-family values
    colours: list[str] = field(default_factory=list)  # most used literal colours
    ui_kit: list[str] = field(default_factory=list)
    icons: list[str] = field(default_factory=list)
    shadcn: bool = False
    component_dirs: list[str] = field(default_factory=list)
    native: str = ""  # "React Native", "Expo", "Flutter", "iOS", "Android" or ""
    dark_mode: bool = False  # the product already has a dark theme

    def empty(self) -> bool:
        return not (
            self.tailwind
            or self.variables
            or self.tailwind_colours
            or self.fonts
            or self.colours
            or self.ui_kit
            or self.component_dirs
            or self.native
        )


def _files(root: Path, suffixes: tuple[str, ...]) -> list[Path]:
    out: list[Path] = []
    for path in root.rglob("*"):
        if len(out) >= MAX_FILES:
            break
        rel = path.relative_to(root).parts
        if any(p in SKIP for p in rel):
            continue
        if path.suffix.lower() in suffixes and path.is_file():
            out.append(path)
    return out


def _read(path: Path, limit: int = 400_000) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="ignore")[:limit]
    except OSError:
        return ""


def _package(root: Path) -> dict[str, str]:
    deps: dict[str, str] = {}
    for p in [root / "package.json", *sorted(root.glob("*/package.json"))[:6]]:
        try:
            data = json.loads(_read(p))
        except ValueError:
            continue
        if isinstance(data, dict):
            for key in ("dependencies", "devDependencies", "peerDependencies"):
                if isinstance(data.get(key), dict):
                    deps.update({str(k): str(v) for k, v in data[key].items()})
    return deps


def read_theme(root: Path) -> Theme:
    """What the product already looks like and is built with, from its files."""
    t = Theme()
    if not root.is_dir():
        return t
    fonts: Counter[str] = Counter()
    colours: Counter[str] = Counter()
    for path in _files(root, STYLE_SUFFIXES):
        text = _read(path)
        if re.search(r"@import\s+['\"]tailwindcss['\"]|@theme\b", text):
            t.tailwind = "4"
        if re.search(r"\.dark\s*\{|prefers-color-scheme\s*:\s*dark|\[data-theme=['\"]?dark", text):
            t.dark_mode = True
        for block in _ROOT_BLOCK.findall(text):
            for name, value in _VAR.findall(block):
                if len(t.variables) < MAX_VARIABLES and name not in t.variables:
                    t.variables[name] = " ".join(value.split())[:80]
        fonts.update(" ".join(f.split())[:80] for f in _FONT.findall(text) if "var(" not in f)
        colours.update(colours_in(re.sub(r"--[\w-]+\s*:[^;}]+", "", text)))
    for name in TAILWIND_CONFIGS:
        if (root / name).is_file():
            t.tailwind = t.tailwind or "3"
            text = _read(root / name)
            if "darkMode" in text:
                t.dark_mode = True
            for key, value in _TW_COLOUR.findall(text):
                t.tailwind_colours.setdefault(key, value)
            break
    t.fonts = [f for f, _ in fonts.most_common(4)]
    t.colours = [c for c, _ in colours.most_common(12)]
    deps = _package(root)
    t.ui_kit = list(dict.fromkeys(v for k, v in UI_KITS.items() if k in deps))
    t.icons = list(dict.fromkeys(v for k, v in ICON_KITS.items() if k in deps))
    t.shadcn = (root / "components.json").is_file()
    if "tailwindcss" in deps and not t.tailwind:
        t.tailwind = "4" if deps["tailwindcss"].lstrip("^~>= ").startswith("4") else "3"
    t.component_dirs = [d for d in COMPONENT_DIRS if (root / d).is_dir()]
    t.native = next((v for k, v in NATIVE_MOBILE.items() if k in deps), "")
    if not t.native and (root / "pubspec.yaml").is_file():
        t.native = "Flutter"
    if not t.native and any(root.glob("*.xcodeproj")):
        t.native = "iOS"
    if not t.native and (root / "app" / "src" / "main" / "AndroidManifest.xml").is_file():
        t.native = "Android"
    return t


def theme_brief(t: Theme) -> str:
    """The theme as a prompt section, "" when the product has no look yet (greenfield)."""
    if t.empty():
        return ""
    lines = ["## The product's current look and kit (read by the factory from its files)"]
    if t.native:
        lines.append(f"- Native mobile app: {t.native}. Screens are drawn at phone size.")
    if t.tailwind:
        lines.append(f"- Tailwind CSS {t.tailwind}.")
    if t.tailwind_colours:
        pairs = ", ".join(f"{k} {v}" for k, v in list(t.tailwind_colours.items())[:20])
        lines.append(f"- Tailwind theme colours: {pairs}.")
    if t.variables:
        pairs = ", ".join(f"{k}: {v}" for k, v in list(t.variables.items())[:30])
        lines.append(f"- CSS custom properties: {pairs}.")
    if t.colours:
        lines.append(f"- Most used literal colours: {', '.join(t.colours)}.")
    if t.fonts:
        lines.append(f"- Fonts: {' | '.join(t.fonts)}.")
    if t.dark_mode:
        lines.append("- The product already has a dark theme.")
    kits = [*t.ui_kit, *(["shadcn/ui (components.json)"] if t.shadcn else [])]
    if kits:
        lines.append(f"- Component kit: {', '.join(kits)}.")
    if t.icons:
        lines.append(f"- Icons: {', '.join(t.icons)}.")
    if t.component_dirs:
        lines.append(f"- The product's own components: {', '.join(t.component_dirs)}.")
    return "\n".join(lines) + "\n\n"
