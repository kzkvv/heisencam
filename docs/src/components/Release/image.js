export function hasReleaseHardwareImages(image) {
  return /^ghcr\.io\/kzkvv\/heisencam:\d{4}\.\d{1,2}\.\d+$/.test(image);
}

export function resolveHardwareImage(image, variant) {
  return hasReleaseHardwareImages(image)
    ? `${image}-${variant}`
    : `heisencam:local-${variant}`;
}
