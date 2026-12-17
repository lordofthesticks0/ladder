# Third-Party Notices

This project (**Ladder**, licensed under **GNU AGPL-3.0**) incorporates and adapts components and protocol conventions from the following upstream open-source projects:

## OpenPLC Editor (Autonomy Logic)
- **Source:** https://github.com/Autonomy-Logic/openplc-editor
- **License:** GNU General Public License v3.0 only (`GPL-3.0-only`)
- **Files adapted in this repository:**
  - `ui/src/openplc-ladder/style.ts` (adapted from `src/middleware/shared/utils/ladder-layout/style.ts`)
  - `ui/src/openplc-ladder/symbols.ts` (adapted from `src/middleware/shared/utils/ladder-layout/symbols.ts`)
  - `ui/src/openplc-ladder/ladder-symbol.tsx` (adapted from `src/frontend/components/_atoms/graphical-editor/ladder/ladder-symbol.tsx`)
- **Use:** Ladder Diagram SVG symbol geometry, contact/coil glyphs, typography, and theme palettes.

## OpenPLC Runtime / IEC 61131-3 Modbus Conventions (Autonomy Logic)
- **Source:** https://github.com/Autonomy-Logic/openplc-runtime
- **License:** GNU General Public License v3.0 only (`GPL-3.0-only`)
- **Use:** Standard OpenPLC IEC 61131-3 <-> Modbus register/coil mapping conventions (`%QX`, `%IX`, `%IW`, `%QW`, `%MW`, `%MD`) implemented in `src/ladder/drivers/openplc/`.
