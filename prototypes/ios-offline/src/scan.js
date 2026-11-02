// Same normalization and paper-white alpha composite as ScanImageFilter.
export function scanPixels(pixels, options = {}) {
  const { contrast = 1.2, brightness = 0, threshold = .6, mode = 'grayscale' } = options;
  if (contrast < .5 || contrast > 3 || brightness < -.5 || brightness > .5 || threshold < .1 || threshold > .9 ||
      ![contrast, brightness, threshold].every(Number.isFinite) || !['color','grayscale','bw'].includes(mode)) throw Error('Invalid scan settings');
  const adjust = value => Math.max(0, Math.min(255, Math.round((value - 127.5) * contrast + 127.5 + brightness * 255)));
  for (let i = 0; i < pixels.length; i += 4) {
    const alpha = pixels[i + 3] / 255;
    const r = pixels[i] * alpha + 255 * (1 - alpha);
    const g = pixels[i + 1] * alpha + 255 * (1 - alpha);
    const b = pixels[i + 2] * alpha + 255 * (1 - alpha);
    if (mode === 'color') { pixels[i] = adjust(r); pixels[i+1] = adjust(g); pixels[i+2] = adjust(b); }
    else {
      let value = adjust(.299 * r + .587 * g + .114 * b);
      if (mode === 'bw') value = value >= threshold * 255 ? 255 : 0;
      pixels[i] = pixels[i+1] = pixels[i+2] = value;
    }
    pixels[i+3] = 255;
  }
  return pixels;
}
