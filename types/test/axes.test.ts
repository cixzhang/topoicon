// Type tests for GR15 value axes. `npm run test:types` compiles this file;
// every `@ts-expect-error` line must be an error, every other line must pass.
import { Icon, IconGlyph, IconRegistry, withOptionalAxes } from '../glyph';

declare const battery: IconGlyph<{ level: number }>;
declare const batteryCharging: IconGlyph<{ level: number }>;
declare const bell: IconGlyph<{}>;
declare const volume: IconGlyph<{ level: number; muted: number }>;
declare const charging: boolean;

// 1. One glyph with a `level` axis. The 28 shipped steps are anchors inside it.
Icon({ icon: battery, level: 0.6 });
Icon({ icon: battery });
// @ts-expect-error a bell has no level axis
Icon({ icon: bell, level: 0.6 });
// @ts-expect-error level is a number
Icon({ icon: battery, level: 'full' });

// 2. Unions allow only the axes every member declares.
Icon({ icon: charging ? battery : batteryCharging, level: 0.6 });
// @ts-expect-error bell does not declare level, so battery | bell has no level
Icon({ icon: charging ? battery : bell, level: 0.6 });
Icon({ icon: charging ? battery : bell });
Icon({ icon: charging ? battery : volume, level: 0.3 });
// @ts-expect-error muted exists only on volume
Icon({ icon: charging ? battery : volume, muted: 1 });

// 3. Escape hatch for dynamic sets: optional axes, ignored (with a dev warning) where undeclared.
const dynamic = [battery, bell].map((g) => withOptionalAxes<{ level: number }>(g));
Icon({ icon: dynamic[0], level: 0.6 });

// 4. String names keep axis types only through a typed registry.
declare module '../glyph' {
  interface IconRegistry {
    battery: typeof battery;
    bell: typeof bell;
  }
}
Icon({ icon: 'battery', level: 0.6 });
// @ts-expect-error the registry says bell has no level
Icon({ icon: 'bell', level: 0.6 });
// @ts-expect-error unknown name
Icon({ icon: 'not-an-icon' });
export type _R = IconRegistry;
