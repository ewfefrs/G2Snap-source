# Font check (G2 simulator, LVGL framebuffer)

Test string sent as one text container (576x288, default font):

    G2 Chat
    Привет 125×48 ÷ √ − ⌫ ⏎ 🎤 ␣ ✓ ●

Screenshot: `docs/screens/font-check.png` (captured via `/api/screenshot/glasses`, simulator 0.9.5).

| Glyph(s) | Result |
|---|---|
| Latin, digits `0-9` | renders |
| Cyrillic `Привет` | renders |
| `×` (U+00D7) | renders |
| `÷` (U+00F7) | renders |
| `√` (U+221A) | renders |
| `−` (U+2212) | renders |
| `●` (U+25CF) | renders (large filled circle) |
| `⌫` (U+232B) | NOT rendered (blank) |
| `⏎` (U+23CE) | NOT rendered (blank) |
| `🎤` (U+1F3A4) | NOT rendered (blank) |
| `␣` (U+2423) | NOT rendered (blank) |
| `✓` (U+2713) | NOT rendered (blank) |

Implication for `GLYPHS` (Task 2): use `× ÷ √ − ●` freely; use ASCII/text labels
(e.g. `DEL`, `OK`, `MIC`, `SP`) or `<`/`>` style fallbacks instead of `⌫ ⏎ 🎤 ␣ ✓`.

Caveat: this is the simulator's font; real G2 firmware may differ slightly, so re-verify on hardware if possible.
