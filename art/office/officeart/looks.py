"""Each role's look: hairstyle, hair ramp, overall and shirt (approved in the pilot, 03/11).

One green for everyone, only the Diretor grey: the hairstyle tells the roles apart. The overall is
the role's colour on the panel (ROLE_COLOR in dashboard-ui/src/components/LoompaFigure.tsx) and
follows the panel's colour story (Founder, 08/11): planning in blue (Analyst sky, Architect blue,
Product Owner indigo, Compliance cyan), building in purple (Worker violet, Inspector purple),
delivering in green (Deployer), the creative work in pink (UX pink, Designer rose), the Diretor
in amber (the founder's decisions); Storyteller orange, Metrics slate and the Product Manager
fuchsia stand apart. The Diretor's overall is a darker amber, the bright one read as skin. The shirt is darker higher up the org chart, lighter for the operational roles (a soft rule).
Letters: h/G/v hair (shade, base, light), U/u overall (base, shade), s/b shirt (base, shade).
"""

from officeart import oompa

GREEN = {"h": "#33691e", "G": "#558b2f", "v": "#7cb342"}
GREY = {"h": "#8fae92", "G": "#c5dac6", "v": "#f0f7ef"}

ROLES = {
    "master": {"label": "Diretor", "style": "ref", "hair": GREY,
               "U": "#b45309", "u": "#7c2d12", "s": "#3e2723", "b": "#2a1a16"},
    "product_owner": {"label": "Product Owner", "style": "beehive", "hair": GREEN,
                      "U": "#818cf8", "u": "#4338ca", "s": "#2c3a5e", "b": "#1d2742"},
    "analyst": {"label": "Analyst", "style": "pageboy", "hair": GREEN,
                "U": "#38bdf8", "u": "#0369a1", "s": "#e2675a", "b": "#a8433a"},
    "architect": {"label": "Architect", "style": "pompadour", "hair": GREEN,
                  "U": "#60a5fa", "u": "#1d4ed8", "s": "#4e342e", "b": "#3e2723"},
    "worker": {"label": "Worker", "style": "spiky", "hair": GREEN,
               "U": "#a78bfa", "u": "#6d28d9", "s": "#f3e09a", "b": "#c9b25e"},
    "inspector": {"label": "Inspector", "style": "afro", "hair": GREEN,
                  "U": "#c084fc", "u": "#7e22ce", "s": "#5f6f80", "b": "#424e5b"},
    "deployer": {"label": "Deployer", "style": "mohawk", "hair": GREEN,
                 "U": "#34d399", "u": "#047857", "s": "#bcd7f5", "b": "#87aedb"},
    "storyteller": {"label": "Storyteller", "style": "buns", "hair": GREEN,
                    "U": "#fb923c", "u": "#c2410c", "s": "#efe6d2", "b": "#c8b99a"},
    "metrics": {"label": "Metrics", "style": "ponytail", "hair": GREEN,
                "U": "#94a3b8", "u": "#475569", "s": "#d4a24a", "b": "#9c7430"},
    # added 03/11: the Product Manager (no panel colour: fuchsia, beside the Product Owner's violet), the
    # UX, the Designer (in a black turtleneck) and the Compliance (white shirt, slate overall)
    "product_manager": {"label": "Product Manager", "style": "crew", "hair": GREEN,
                        "U": "#e879f9", "u": "#a21caf", "s": "#2e2a4a", "b": "#1f1c33"},
    "ux": {"label": "UX", "style": "long", "hair": GREEN,
           "U": "#f472b6", "u": "#be185d", "s": "#e0e7ff", "b": "#a5b4fc"},
    "designer": {"label": "Designer", "style": "swoop", "hair": GREEN,
                 "U": "#fb7185", "u": "#be123c", "s": "#262626", "b": "#171717"},
    "compliance": {"label": "Compliance", "style": "side_part", "hair": GREEN,
                   "U": "#22d3ee", "u": "#0e7490", "s": "#f8fafc", "b": "#cbd5e1"},
}


def palette(role: str) -> dict[str, str]:
    r = ROLES[role]
    return {**oompa.PAL, **r["hair"], **{k: r[k] for k in "Uusb"}}
