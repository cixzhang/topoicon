export interface Settings {style: 'outline' | 'filled' | 'duotone'; pixel: boolean; grid: number; size: number; optical: boolean; fillFrom: 'auto' | 'morph' | 'drawn'; weight: number; sharp: number; ends: number; fit: boolean; duo: 'body' | 'detail' | 'alternate' | 'set'}
export interface Drawing {ink: string; accent: string; wash: string; k: number; base: string; parts: number}
export const names: string[];
export const drawn: Settings;
export function build(name: string, s: Settings): Drawing;
export function lines(name: string): {d: string; nodes: [number, number, number][]} | undefined;
export function fillMatch(name: string): number | null;
