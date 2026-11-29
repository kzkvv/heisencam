export function resolveHardwareImage(image, variant) {
  if (/^ghcr\.io\/kzkvv\/heisencam:\d{4}\.\d{1,2}\.\d+$/.test(image)) {
    return `${image}-${variant}`;
  }
  return `ghcr.io/blakeblackshear/frigate:stable-${variant}`;
}
