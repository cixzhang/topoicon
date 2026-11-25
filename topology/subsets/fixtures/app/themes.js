// Fixture app source for the treeshake scanner: exercises every
// usage form the scanner understands (and the ones it warns about).
// Not a real app — a test input. See RENDERER.md "Treeshaking".

// Theme objects. boldTheme is spread into usages below; THEMES is a
// theme map; partyTheme is never used (expect an unused-theme warning).
const boldTheme = {
  variant: "duotone",
  weight: 0.5,
  size: 24,
  transform: null,
  colors: { ink: "#7c2d12", wash: "#f59e0b", washOpacity: 0.6 },
};

const THEMES = {
  feather: { variant: "outline", weight: -0.35, size: 24 },
  bold: { variant: "duotone", weight: 0.5, size: 24 },
};

const partyTheme = { variant: "filled", weight: 0, size: 24 };

// A variant constant, traced by the scanner.
const CARD_VARIANT = "filled";
