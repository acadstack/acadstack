import Compressor from "compressorjs";

/**
 * Re-encodes a photo as a JPEG of the given quality, scaled down only when
 * its long edge is over maxEdge px. Compressorjs also applies the EXIF
 * orientation of a phone photo. Resolves to the new Blob. With strict (the
 * default), a JPEG within maxEdge whose new copy would be larger is returned
 * as it is; pass strict: false to always get the re-encoded copy.
 */
export function compress(file, { maxEdge, quality, strict = true }) {
  return new Promise((resolve, reject) => {
    new Compressor(file, {
      quality, maxWidth: maxEdge, maxHeight: maxEdge, strict,
      mimeType: "image/jpeg", success: resolve, error: reject
    });
  });
}
