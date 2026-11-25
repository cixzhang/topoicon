// Fixture app source for the treeshake scanner: one usage of every
// form, plus the unresolvable cases. Expected scan result (see
// RENDERER.md "Treeshaking" for the walkthrough):
//   heart    -> outline            (no variant anywhere)
//   home     -> outline + duotone  (string variant prop)
//   bell     -> filled             ({"..."} expression variant)
//   search   -> filled             (variant variable, traced)
//   lock     -> outline + duotone  (theme object spread)
//   eye      -> outline + duotone  (theme-map entry spread)
//   settings -> outline            (ternary variant: warning, default)
//   mail     -> outline + duotone  (SVGIcon call form + theme spread)
//   camera   -> outline            (bare model.icons ref: variant unknown)
//   user     -> outline            (unknown spread: warning, default)
//   dynamicIcon -> unresolvable icon prop (warning, skipped)
import { SVGIcon } from "./icons";
import { boldTheme, THEMES, CARD_VARIANT } from "./themes";
// NOTE: unknownTheme is deliberately NOT imported anywhere — the
// scanner must warn that the spread cannot be resolved.

export function Toolbar({ isOn, dynamicIcon }) {
  return (
    <div>
      <SVGIcon icon="heart" />
      <SVGIcon icon="home" variant="duotone" />
      <SVGIcon icon="bell" variant={"filled"} />
      <SVGIcon icon="search" variant={CARD_VARIANT} />
      <SVGIcon {...boldTheme} icon="lock" />
      <SVGIcon {...THEMES.bold} icon="eye" />
      <SVGIcon icon="settings" variant={isOn ? "filled" : "outline"} />
      <SVGIcon {...unknownTheme} icon="user" />
      <SVGIcon icon={dynamicIcon} />
    </div>
  );
}

export function renderMailIcon(model) {
  // Call form with a theme spread.
  return SVGIcon({ ...boldTheme, icon: "mail" });
}

export function renderCameraIcon(model) {
  // Bare model reference: the scanner cannot know the variant.
  return model.icons.camera;
}
