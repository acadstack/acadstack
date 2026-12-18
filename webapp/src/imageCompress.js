import Compressor from "compressorjs";

/**
 * Re-encodes a photo as a JPEG of the given quality, scaled down only when
 * its long edge is over maxEdge px. Compressorjs also applies the EXIF
 * orientation of a phone photo. Resolves to the new Blob.
 */
export function compress(file, { maxEdge, quality }) {
  return new Promise((resolve, reject) => {
    new Compressor(file, {
      quality, maxWidth: maxEdge, maxHeight: maxEdge,
      mimeType: "image/jpeg", success: resolve, error: reject
    });
  });
}
