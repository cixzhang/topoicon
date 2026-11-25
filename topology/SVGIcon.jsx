// SVGIcon.jsx — thin React wrapper over the topological icon renderer.
//
// This is a shell, not a second implementation: every render goes through
// the single vanilla path, TopoRenderer.SVGIcon in ./renderer.js. The
// component's props ARE the theme targets (see "Theming contract" in
// RENDERER.md).
//
// The JSX sketch, literal:
//
//   <SVGIcon variant="duotone" icon={model.icons.heart} weight={0.5} size={24} />
//   <SVGIcon variant="outline" icon={model.icons.eye} size={16}
//            transform={[0.866, 0.5, -0.5, 0.866, 3.2, 3.2]} />
//   <SVGIcon variant="filled" icon={model.icons.home} size={32}
//            colors={{ ink: '#1a1a1a', wash: '#f59e0b', washOpacity: 0.5 }} />
//
// Props:
//   variant   string  'outline' | 'filled' | 'duotone' | any variant the
//                     icon ships (per-set vocabulary; unshipped variants
//                     fall back to outline with a warning, never a throw)
//   icon      object  one icon's data from the model (model.icons[name]),
//                     or a bare variants map — required
//   weight    number  weight adjustment in SVG units (default 0); the
//                     renderer clamps it to the topology caps and reports
//                     the applied delta
//   roundness number? GR10 theme axis, 0 (sharp) to 1 (round); default
//                     the master's authored value (renders it unchanged).
//                     Themes set it from --icon-roundness.
//   size      number  render size in px (default 24); drives the opsz
//                     death schedule below 24px
//   transform [a,b,c,d,e,f]?  optional affine matrix, applied after
//                     weight/size; degenerate matrices throw RangeError
//   colors    {ink?, wash?, washOpacity?}  defaults currentColor / #2563eb / 0.45
//   className string?  passed through to the wrapper <span>
//   style     object?  passed through to the wrapper <span>
//   onWarnings fn?    called with the warnings array after each render
//                     (fallbacks, caps, opsz deaths — see renderer.js)
//   aria-label string?  accessibility label; the wrapper gets role="img".
//                     Without it the wrapper is aria-hidden (decorative);
//                     the inner <svg> is always aria-hidden.
//
// Rendering: the vanilla renderer returns a full <svg> string, which the
// component hosts via dangerouslySetInnerHTML. That is safe here because
// the string is produced by our own renderer from model data (numbers and
// fixed element names), never from user input — parsing it into React
// elements would be a second renderer, which this file deliberately is not.
// The render result is memoized on the props that affect it.

import React from 'react';
import TopoRenderer from './renderer.js';

// Bundler interop: renderer.js is CommonJS (module.exports = api), so a
// bundler may hand us the api object as the default import, as a namespace
// with .default, or (in a plain <script> page) nothing at all — in which
// case the renderer registered itself as window.TopoRenderer.
const renderIcon =
  (TopoRenderer && TopoRenderer.SVGIcon) ||
  (TopoRenderer && TopoRenderer.default && TopoRenderer.default.SVGIcon) ||
  (typeof globalThis !== 'undefined' &&
    globalThis.TopoRenderer && globalThis.TopoRenderer.SVGIcon) ||
  (typeof globalThis !== 'undefined' && globalThis.SVGIcon);

if (!renderIcon) {
  throw new Error(
    'SVGIcon: TopoRenderer.SVGIcon not found — load topology/renderer.js ' +
    'before this component (bundler import or <script> tag).'
  );
}

function SVGIcon(props) {
  const {
    variant = 'outline',
    icon,
    weight = 0,
    roundness,
    size = 24,
    transform = null,
    colors,
    className,
    style,
    onWarnings,
    'aria-label': ariaLabel,
  } = props;

  const result = React.useMemo(
    () => renderIcon({ variant, icon, weight, roundness, size, transform, colors }),
    // The transform array and colors object are compared by identity;
    // pass stable references (or literals memoized by the caller) to
    // avoid re-rendering on every parent render.
    [variant, icon, weight, roundness, size, transform, colors]
  );

  React.useEffect(() => {
    if (onWarnings && result.warnings.length) onWarnings(result.warnings);
  }, [onWarnings, result]);

  return (
    <span
      className={className}
      style={{ display: 'inline-flex', ...style }}
      role={ariaLabel ? 'img' : undefined}
      aria-label={ariaLabel}
      aria-hidden={ariaLabel ? undefined : true}
      dangerouslySetInnerHTML={{ __html: result.svg }}
    />
  );
}

export default SVGIcon;
export { SVGIcon };
