// Fixture app source for the 20-icon demo sets (see themes.js).
import { SVGIcon } from "./icons";
import { accentTheme, ACCENT_VARIANT } from "./themes";

export function AppIcons() {
  return (
    <div>
      <SVGIcon icon="bell" variant={ACCENT_VARIANT} />
      <SVGIcon icon="calendar" />
      <SVGIcon icon="camera" />
      <SVGIcon icon="check" />
      <SVGIcon icon="download" />
      <SVGIcon icon="file" />
      <SVGIcon icon="folder" />
      <SVGIcon icon="heart" variant="duotone" />
      <SVGIcon {...accentTheme} icon="home" />
      <SVGIcon icon="image" />
      <SVGIcon icon="lock" />
      <SVGIcon icon="mail" />
      <SVGIcon icon="menu" />
      <SVGIcon icon="phone" />
      <SVGIcon icon="plus" />
      <SVGIcon icon="search" />
      <SVGIcon icon="settings" />
      <SVGIcon icon="upload" />
      <SVGIcon icon="user" />
      <SVGIcon icon="x" />
    </div>
  );
}
