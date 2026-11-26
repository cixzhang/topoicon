// Icon sets own the axes (glyph model: "Axes are typed functions").
//
// An axis is a typed function: (value: T, glyph) => {transforms, deltas}.
// The SET declares its axes (value type, range or values, default, the
// function); a glyph stays light (topology + roles) and may add its own
// axes (GR15, e.g. battery level). `SetIcon` props come from both: the
// set's axes plus the glyph's own.

import type {IconGlyph, AxesOf, CommonAxes, BaseIconProps} from './glyph';

/** One named step an axis asks the runner to apply. */
export type Transform =
  | {name: 'offset'; delta: number; filledRule?: unknown; protectDots?: boolean}
  | {name: 'round'; roundness: number}
  | {name: 'scale'; k: number}
  | {name: 'pixel'; grid: number}
  | {name: 'css'; property: string; value: string | number};

/** A drawn master the glyph keeps at this value, by variant key ("outline@700"). */
export interface Delta { variant: string }

export interface AxisResult { transforms?: readonly Transform[]; deltas?: readonly Delta[] }

/** An axis declaration of value type T. */
export interface AxisDecl<T> {
  readonly type: 'enum' | 'number';
  readonly values?: readonly T[];
  readonly min?: number;
  readonly max?: number;
  readonly default: T;
  apply(value: T, glyph: IconGlyph<any>, ctx: {style: string; size: number}): AxisResult;
}

/** Axis value types of a set, e.g. {weight: 300 | 400 | 500 | 600 | 700; roundness: number}. */
export type AxisTypes = {[axis: string]: unknown};

export interface IconSet<A extends AxisTypes> {
  readonly name: string;
  readonly axes: {readonly [K in keyof A]-?: AxisDecl<A[K]>};
}

export type SetAxesOf<S> = S extends IconSet<infer A> ? A : never;

/** Props of an icon rendered by set S: base props, the set's axes, the glyph's own axes. */
export type SetIconProps<S extends IconSet<any>, G extends IconGlyph<any>> =
  BaseIconProps<G> & {[K in keyof SetAxesOf<S>]?: SetAxesOf<S>[K]} & CommonAxes<G>;

export declare function SetIcon<S extends IconSet<any>, G extends IconGlyph<any>>(
  props: {set: S} & SetIconProps<S, G>,
): unknown;

export declare function defineIconSet<A extends AxisTypes>(spec: {
  name: string;
  axes: {[K in keyof A]-?: AxisDecl<A[K]>};
}): IconSet<A>;

/** A theme swaps one axis implementation; the value type may change too. */
export declare function withAxis<A extends AxisTypes, K extends string, T>(
  set: IconSet<A>, name: K, axis: AxisDecl<T>, newName?: string,
): IconSet<Omit<A, K> & {[P in K]: T}>;

export type StandardWeight = 300 | 400 | 500 | 600 | 700;
export type StandardSet = IconSet<{weight: StandardWeight; roundness: number; pixelGrid: 0 | 8 | 10 | 12 | 16 | 24}>;
export type MonoSet = IconSet<{weight: number; roundness: number; pixelGrid: 0 | 8 | 10 | 12 | 16 | 24}>;
