"""theme — account palettes for framework-v3, defined from scratch.

Derived from the reference grammar only (framework-v2/reference-analysis.md):
dark surface + one high-saturation keyword inversion (yellow money figure /
fluorescent AI accent / pink popup accent), red reserved for loss/strike.
No v1/v2 token values were carried over; every value below is new.
"""

THEMES = {
    "account-finance": {
        "bg": (7, 26, 16),          # green-black surface
        "surface": (13, 43, 26),
        "surface2": (19, 60, 36),
        "fg": (255, 255, 255),
        "muted": (166, 214, 182),
        "accent": (255, 212, 0),    # money yellow — keyword inversion
        "on_accent": (26, 19, 0),
        "danger": (255, 64, 48),    # loss / strikethrough
        "paper": (255, 246, 227),
        "on_paper": (30, 27, 20),
        "muted_paper": (122, 112, 92),
    },
    "account-ai": {
        "bg": (8, 10, 8),
        "surface": (17, 21, 17),
        "surface2": (26, 32, 26),
        "fg": (242, 245, 240),
        "muted": (158, 168, 156),
        "accent": (170, 240, 60),   # fluorescent lime
        "on_accent": (16, 26, 2),
        "danger": (255, 84, 70),
        "paper": (240, 242, 235),
        "on_paper": (20, 24, 20),
        "muted_paper": (110, 116, 108),
    },
    "account-popup": {
        "bg": (18, 12, 22),
        "surface": (30, 21, 38),
        "surface2": (42, 29, 52),
        "fg": (255, 255, 255),
        "muted": (216, 200, 226),
        "accent": (255, 110, 190),  # popup pink
        "on_accent": (38, 6, 26),
        "danger": (255, 64, 72),
        "paper": (255, 241, 247),
        "on_paper": (32, 20, 28),
        "muted_paper": (130, 108, 122),
    },
}
