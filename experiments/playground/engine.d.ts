export interface Settings {style: 'outline' | 'filled' | 'duotone'; pixel: boolean; grid: number; size: number; optical: boolean; fillFrom: 'auto' | 'morph' | 'drawn'; weight: number; sharp: number; ends: number; fit: boolean; duo: 'body' | 'detail' | 'set'}
export const STROKE: Record<string, number>;
export const libraries: string[];
export const drawn: Settings;
export function names(library: string): string[];
export function has(id: string, style: string): boolean;
export function build(id: string, s: Settings): {ink: string; accent: string; wash: string; k: number; base: string; parts: number};
export function fillMatch(id: string): number | null;
export function sharpLimit(id: string, base?: string): number;
export function lines(id: string): {d: string; nodes: [number, number, number][]} | undefined;
