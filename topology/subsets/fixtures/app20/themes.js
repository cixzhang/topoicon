// Fixture app source for the 20-icon demo sets: renders the app-20
// icons with outline as the default, duotone on heart/home/bell via
// three different mechanisms (string prop, theme spread, variable).
// Scanning this directory must produce the same subset as the
// app-20-duotone3.json manifest (modulo the provenance block).
const ACCENT_VARIANT = "duotone";

const accentTheme = { variant: "duotone", weight: 0.5, size: 24 };
