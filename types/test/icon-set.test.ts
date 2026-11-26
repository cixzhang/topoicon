// Type tests for set-level axes: `npm run test:types`.
import type {IconGlyph} from '../glyph';
import {SetIcon, withAxis, type StandardSet, type MonoSet, type AxisDecl} from '../icon-set';

declare const standard: StandardSet;
declare const mono: MonoSet;
declare const battery: IconGlyph<{level: number}>;
declare const bell: IconGlyph<{}>;

// The set's axes are props, typed by the set's declarations.
SetIcon({set: standard, icon: bell, weight: 700});
SetIcon({set: standard, icon: bell, weight: 500, roundness: 0.8, pixelGrid: 12});
// @ts-expect-error the standard set's weight is one of 300..700
SetIcon({set: standard, icon: bell, weight: 650});
// The mono set declares weight as any number.
SetIcon({set: mono, icon: bell, weight: 650});
// @ts-expect-error pixelGrid is one of the declared grids
SetIcon({set: standard, icon: bell, pixelGrid: 9});

// The glyph's own axes still come from the glyph (GR15).
SetIcon({set: standard, icon: battery, weight: 700, level: 0.6});
// @ts-expect-error a bell has no level axis
SetIcon({set: standard, icon: bell, level: 0.6});
// @ts-expect-error a set axis the set does not declare
SetIcon({set: standard, icon: bell, width: 0.8});

// A theme swaps the weight implementation and its value type.
declare const linearWeight: AxisDecl<number>;
const brand = withAxis(standard, 'weight', linearWeight, 'brand');
SetIcon({set: brand, icon: bell, weight: 650});
// Adding a new axis through a theme makes it a prop.
declare const width: AxisDecl<number>;
const wide = withAxis(standard, 'width', width);
SetIcon({set: wide, icon: bell, width: 0.8});
