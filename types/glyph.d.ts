// GR15 — value axes in the type system.
//
// A glyph's type declares the continuous axes it accepts. `Icon` infers
// its props from the glyph, so `level` type-checks on a battery and is an
// error on a bell. Direction only; the Astryx `Icon` would take the same
// shape (see topology/THEMING.md).

/** One continuous axis of a glyph, as stored in the glyph file. */
export interface AxisSpec {
  readonly min: number;
  readonly max: number;
  readonly default: number;
  /** Shipped exact masters on this axis (e.g. battery25 -> 0.25). */
  readonly anchors?: readonly number[];
  /** "continuous" (default) or snap to the anchors. */
  readonly snap?: 'continuous' | 'anchors';
  /** Accessible wording, e.g. "Battery {percent}". */
  readonly label?: string;
}

/** Glyph data. `A` maps axis names to their value type (number). */
export type AxisValues = { [axis: string]: number | undefined };

export interface IconGlyph<A extends AxisValues = {}> {
  readonly name: string;
  readonly axes: { readonly [K in keyof A]-?: AxisSpec };
  /** Phantom field: carries the axis types; never set at runtime. */
  readonly __axes?: A;
}

/** Axis value types of a glyph (distributes over a union of glyphs). */
export type AxesOf<G> = G extends IconGlyph<infer A> ? A : never;

/**
 * Axes every member of G declares. `keyof` of a union keeps only the
 * common keys, and the [G] wrapper stops the conditional type from
 * distributing, so `battery | bell` yields no axes at all.
 */
export type CommonAxes<G> = [G] extends [IconGlyph<any>]
  ? { [K in keyof AxesOf<G>]?: AxesOf<G>[K] }
  : never;

/** Typed registry: products declare their names with module augmentation. */
export interface IconRegistry {}

export type ResolveIcon<I> = I extends keyof IconRegistry ? IconRegistry[I] : I;

export interface BaseIconProps<I> {
  icon: I;
  size?: number;
  variant?: string;
  /** Accessible name; omit for a decorative icon. */
  title?: string;
}

/**
 * Props are BaseIconProps plus the common axes of the glyph. This is one
 * object type, not a union of per-member prop types: TypeScript's excess
 * property check on unions accepts a property that exists in ANY member,
 * so a union of prop types would let `level` through for `battery | bell`.
 */
export type IconProps<I> = BaseIconProps<I> & CommonAxes<ResolveIcon<I>>;

export declare function Icon<I extends IconGlyph<any> | keyof IconRegistry>(props: IconProps<I>): unknown;

/**
 * Escape hatch for dynamic sets: treat the glyphs as accepting the axes
 * `A` optionally. Members that do not declare an axis ignore it at
 * runtime and warn in development.
 */
export declare function withOptionalAxes<A extends AxisValues>(
  glyph: IconGlyph<any>,
): IconGlyph<Partial<A>>;

/** A family: several glyphs that share the same axes (e.g. battery, batteryCharging). */
export type IconFamily<A extends AxisValues> = IconGlyph<A>;
