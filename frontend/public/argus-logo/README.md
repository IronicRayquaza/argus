# Argus logo kit: Ocular A

A solid A whose counter is an eye. Argus Panoptes, the hundred-eyed watchman, as one initial: the product watches every clause and follows each defined term to its definition.

## Files

| File | Use |
| --- | --- |
| `argus-logo.svg` | Main logo (mark + wordmark), on light backgrounds |
| `argus-logo-white.svg` | Main logo on dark or blue backgrounds |
| `argus-logo@2x.png`, `argus-logo-white@2x.png` | Same, 128 px tall PNG, for slides, README, social |
| `argus-mark.svg`, `argus-mark-white.svg` | The A alone |
| `argus-mark-512.png` | The A alone, 512 px PNG |
| `argus-icon.svg`, `argus-icon-512.png` | App icon: white A on an ink tile, light-blue pupil |
| `apple-touch-icon.png` | 180 px icon for iOS home screens |
| `favicon.svg`, `favicon.ico`, `favicon-32.png`, `favicon-16.png` | Browser tab icon; wider counter, no pupil, so it stays clear at 16 px |

The wordmark is Inter Display Bold, converted to outlines, so the SVGs need no font installed.

## Site header and favicon

```html
<link rel="icon" href="/favicon.ico" sizes="any">
<link rel="icon" href="/favicon.svg" type="image/svg+xml">
<link rel="apple-touch-icon" href="/apple-touch-icon.png">

<a href="/" aria-label="Argus home">
  <img src="/argus-logo.svg" alt="Argus" height="24">
</a>
```

## Colours

| Name | Hex | Where |
| --- | --- | --- |
| Ink | `#111214` | The A and the wordmark |
| Argus blue | `#1F3FB0` | The pupil, on light backgrounds |
| Light blue | `#8FA6FF` | The pupil, on dark backgrounds |
| Paper | `#EFEEE8` | Suggested light background |

If your site's blue differs, replace `#1F3FB0` in `argus-logo.svg` and `argus-mark.svg`. It appears once in each.

## Rules

- Keep clear space around the logo of at least the width of the pupil's ring on every side.
- Smallest size: 20 px tall for the full logo; below that use the mark or the favicon.
- The pupil is the only colour. Don't recolour the A, add gradients, or outline the shapes.
- Don't stretch, rotate, or rebuild the wordmark in a live font.
