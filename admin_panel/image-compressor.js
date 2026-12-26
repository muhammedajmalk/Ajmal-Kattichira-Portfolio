/**
 * Intelligent High-Quality Client-Side Image Compressor for Ajmal Kattichira Portfolio Admin.
 *
 * - Automatically compresses images strictly larger than 1 MB down to ~1 MB or less before upload.
 * - Leaves images already <= 1 MB completely untouched (no unnecessary re-encoding).
 * - Preserves exact original dimensions & aspect ratio first using binary-search iterative
 *   WebP quality adjustment (maximizing text/logo sharpness for graphic design posters).
 * - Only applies minimal proportional scaling when full-resolution output still exceeds 1 MB.
 * - Gracefully preserves the original File on any error without blocking upload.
 */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) {
    module.exports = factory();
  } else {
    root.PortfolioImageCompressor = factory();
  }
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
  const ONE_MB = 1024 * 1024; // 1,048,576 bytes
  const DEFAULT_SAFE_TARGET_BYTES = 1018 * 1024; // ~0.994 MB so rounded UI always stays <= 1.00 MB
  const MAX_QUALITY = 0.94;
  const SHARP_MIN_QUALITY = 0.72;
  const EXTENDED_MIN_QUALITY = 0.62;
  const SCALE_STEPS = [0.92, 0.84, 0.76, 0.68, 0.60, 0.52, 0.44, 0.36, 0.28];

  function sanitizeStem(name) {
    const clean = String(name || 'poster').replace(/\.[^.]+$/, '');
    const stem = clean.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '');
    return (stem || 'poster').slice(0, 60);
  }

  function extensionForMime(mime) {
    if (mime === 'image/webp') return '.webp';
    if (mime === 'image/jpeg') return '.jpg';
    if (mime === 'image/png') return '.png';
    if (mime === 'image/avif') return '.avif';
    return '.webp';
  }

  function computeCompressionStats(originalSize, compressedSize) {
    const orig = Math.max(0, Number(originalSize) || 0);
    const comp = Math.max(0, Number(compressedSize) || 0);
    const savedBytes = Math.max(0, orig - comp);
    const savedPercent = orig > 0 ? Math.round((savedBytes / orig) * 1000) / 10 : 0;
    return {
      originalSize: orig,
      compressedSize: comp,
      savedBytes,
      savedPercent,
    };
  }

  /**
   * Binary-search iterative quality optimizer.
   * Finds the HIGHEST encoding quality within [minQuality, maxQuality] whose byte size
   * is <= targetBytes, preserving maximum clarity for poster text, logos, and fine detail.
   */
  async function findOptimalQuality({
    encodeAtQuality,
    targetBytes,
    minQuality = SHARP_MIN_QUALITY,
    maxQuality = MAX_QUALITY,
    iterations = 6,
  }) {
    // 1. Try maximum crisp quality first (single fast pass when already <= target)
    const highBlob = await encodeAtQuality(maxQuality);
    if (!highBlob || highBlob.size <= 0) {
      return { hitTarget: false, blob: null, quality: maxQuality, attempts: 1 };
    }
    if (highBlob.size <= targetBytes) {
      return { hitTarget: true, blob: highBlob, quality: maxQuality, attempts: 1 };
    }

    // 2. Check lower bound before running binary search
    const lowBlob = await encodeAtQuality(minQuality);
    if (!lowBlob || lowBlob.size <= 0) {
      return { hitTarget: false, blob: highBlob, quality: maxQuality, attempts: 2 };
    }
    if (lowBlob.size > targetBytes) {
      return { hitTarget: false, blob: lowBlob, quality: minQuality, attempts: 2 };
    }

    // 3. Binary search between [minQuality, maxQuality] to maximize visual quality under targetBytes
    let lo = minQuality;
    let hi = maxQuality;
    let bestBlob = lowBlob;
    let bestQuality = minQuality;
    let attempts = 2;

    for (let i = 0; i < iterations; i += 1) {
      const mid = Math.round(((lo + hi) / 2) * 1000) / 1000;
      if (hi - lo < 0.012) break;
      const midBlob = await encodeAtQuality(mid);
      attempts += 1;
      if (!midBlob || midBlob.size <= 0) break;

      if (midBlob.size <= targetBytes) {
        bestBlob = midBlob;
        bestQuality = mid;
        lo = mid;
      } else {
        hi = mid;
      }
    }

    return {
      hitTarget: true,
      blob: bestBlob,
      quality: Math.round(bestQuality * 100) / 100,
      attempts,
    };
  }

  function canvasToBlob(canvas, mimeType, quality) {
    return new Promise((resolve) => {
      try {
        canvas.toBlob((blob) => resolve(blob || null), mimeType, quality);
      } catch {
        resolve(null);
      }
    });
  }

  function loadImageFromFile(file) {
    return new Promise((resolve, reject) => {
      const objectUrl = URL.createObjectURL(file);
      const img = new Image();
      img.decoding = 'async';
      img.onload = () => {
        const width = img.naturalWidth || img.width;
        const height = img.naturalHeight || img.height;
        URL.revokeObjectURL(objectUrl);
        if (!width || !height) {
          reject(new Error('Could not determine image dimensions.'));
          return;
        }
        resolve({ source: img, width, height, cleanup: () => {} });
      };
      img.onerror = () => {
        URL.revokeObjectURL(objectUrl);
        reject(new Error('Browser could not decode image for compression.'));
      };
      img.src = objectUrl;
    });
  }

  async function decodeImageSource(file) {
    if (typeof createImageBitmap === 'function') {
      try {
        const bitmap = await createImageBitmap(file);
        if (bitmap && bitmap.width > 0 && bitmap.height > 0) {
          return {
            source: bitmap,
            width: bitmap.width,
            height: bitmap.height,
            cleanup: () => {
              try {
                bitmap.close();
              } catch {
                // Ignore bitmap close errors
              }
            },
          };
        }
      } catch {
        // Fallback to HTMLImageElement below
      }
    }
    return loadImageFromFile(file);
  }

  function renderToCanvas(source, targetWidth, targetHeight) {
    const canvas = document.createElement('canvas');
    canvas.width = Math.max(1, Math.round(targetWidth));
    canvas.height = Math.max(1, Math.round(targetHeight));
    const ctx = canvas.getContext('2d', { alpha: true });
    if (!ctx) {
      throw new Error('Unable to initialize 2D canvas context for compression.');
    }
    ctx.imageSmoothingEnabled = true;
    ctx.imageSmoothingQuality = 'high';
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    ctx.drawImage(source, 0, 0, canvas.width, canvas.height);
    return canvas;
  }

  async function detectPreferredOutputMime(canvas, preferredMime) {
    const probe = await canvasToBlob(canvas, preferredMime, 0.85);
    if (probe && probe.type === preferredMime) {
      return preferredMime;
    }
    // Fallback to JPEG if the browser does not support WebP canvas encoding
    return 'image/jpeg';
  }

  /**
   * Automatically compresses an image File > 1 MB down to ~1 MB or less while preserving
   * original dimensions/aspect ratio as much as possible and maximizing visual sharpness.
   *
   * Never throws away or loses the original File: on any failure, returns `file: originalFile`
   * with `fallbackToOriginal: true` and a human-readable `error` message.
   */
  async function compressImageFile(file, options = {}) {
    const thresholdBytes = options.thresholdBytes || ONE_MB;
    const targetBytes = options.targetBytes || Math.min(DEFAULT_SAFE_TARGET_BYTES, thresholdBytes);
    const preferredMime = options.preferredMime || 'image/webp';
    const seoFilenameBase = options.seoFilenameBase || '';

    if (!file) {
      return {
        compressed: false,
        skippedReason: 'no_file',
        fallbackToOriginal: false,
        file: null,
        originalFile: null,
        ...computeCompressionStats(0, 0),
        originalWidth: null,
        originalHeight: null,
        width: null,
        height: null,
        quality: null,
        format: '',
        error: '',
      };
    }

    // Requirement 8: Do not unnecessarily compress images already <= 1 MB
    if (file.size <= thresholdBytes) {
      let dims = { width: null, height: null };
      try {
        const decoded = await decodeImageSource(file);
        dims = { width: decoded.width, height: decoded.height };
        decoded.cleanup();
      } catch {
        // Dimensions optional; never fail small images
      }
      return {
        compressed: false,
        skippedReason: 'already_under_limit',
        fallbackToOriginal: false,
        file,
        originalFile: file,
        ...computeCompressionStats(file.size, file.size),
        originalWidth: dims.width,
        originalHeight: dims.height,
        width: dims.width,
        height: dims.height,
        quality: null,
        format: file.type || '',
        error: '',
      };
    }

    let decoded = null;
    try {
      decoded = await decodeImageSource(file);
      const { source, width: origW, height: origH } = decoded;

      // Phase 1: Preserve 100% original dimensions first (highest clarity for text/logos)
      const fullCanvas = renderToCanvas(source, origW, origH);
      const outputMime = await detectPreferredOutputMime(fullCanvas, preferredMime);

      let chosenBlob = null;
      let chosenQuality = MAX_QUALITY;
      let chosenWidth = origW;
      let chosenHeight = origH;

      const phase1 = await findOptimalQuality({
        encodeAtQuality: (q) => canvasToBlob(fullCanvas, outputMime, q),
        targetBytes,
        minQuality: SHARP_MIN_QUALITY,
        maxQuality: MAX_QUALITY,
        iterations: 6,
      });

      if (phase1.hitTarget && phase1.blob) {
        chosenBlob = phase1.blob;
        chosenQuality = phase1.quality;
      } else {
        // Still at exact 100% original dimensions: try gentle extended quality band [0.62, 0.72]
        const phase1b = await findOptimalQuality({
          encodeAtQuality: (q) => canvasToBlob(fullCanvas, outputMime, q),
          targetBytes,
          minQuality: EXTENDED_MIN_QUALITY,
          maxQuality: SHARP_MIN_QUALITY,
          iterations: 5,
        });

        if (phase1b.hitTarget && phase1b.blob) {
          chosenBlob = phase1b.blob;
          chosenQuality = phase1b.quality;
        } else {
          // Keep track of smallest candidate so far
          let smallestBlob = phase1b.blob || phase1.blob;
          let smallestQuality = phase1b.blob ? phase1b.quality : phase1.quality;
          let smallestW = origW;
          let smallestH = origH;

          // Phase 2: Minimal proportional downscale (exact aspect ratio preserved) only if still > 1 MB
          for (const scale of SCALE_STEPS) {
            const nextW = Math.max(1, Math.round(origW * scale));
            const nextH = Math.max(1, Math.round(origH * scale));
            const scaledCanvas = renderToCanvas(source, nextW, nextH);

            const stepRes = await findOptimalQuality({
              encodeAtQuality: (q) => canvasToBlob(scaledCanvas, outputMime, q),
              targetBytes,
              minQuality: SHARP_MIN_QUALITY,
              maxQuality: 0.90,
              iterations: 5,
            });

            if (stepRes.blob && (!smallestBlob || stepRes.blob.size < smallestBlob.size)) {
              smallestBlob = stepRes.blob;
              smallestQuality = stepRes.quality;
              smallestW = nextW;
              smallestH = nextH;
            }

            if (stepRes.hitTarget && stepRes.blob) {
              chosenBlob = stepRes.blob;
              chosenQuality = stepRes.quality;
              chosenWidth = nextW;
              chosenHeight = nextH;
              break;
            }
          }

          if (!chosenBlob && smallestBlob) {
            chosenBlob = smallestBlob;
            chosenQuality = smallestQuality;
            chosenWidth = smallestW;
            chosenHeight = smallestH;
          }
        }
      }

      if (!chosenBlob || chosenBlob.size <= 0 || chosenBlob.size >= file.size) {
        return {
          compressed: false,
          skippedReason: 'original_is_smaller',
          fallbackToOriginal: false,
          file,
          originalFile: file,
          ...computeCompressionStats(file.size, file.size),
          originalWidth: origW,
          originalHeight: origH,
          width: origW,
          height: origH,
          quality: null,
          format: file.type || '',
          error: '',
        };
      }

      const stem = sanitizeStem(seoFilenameBase || file.name);
      const ext = extensionForMime(chosenBlob.type || outputMime);
      const compressedFile = new File([chosenBlob], `${stem}${ext}`, {
        type: chosenBlob.type || outputMime,
        lastModified: file.lastModified || Date.now(),
      });

      const stats = computeCompressionStats(file.size, compressedFile.size);
      return {
        compressed: true,
        skippedReason: null,
        fallbackToOriginal: false,
        file: compressedFile,
        originalFile: file,
        ...stats,
        originalWidth: origW,
        originalHeight: origH,
        width: chosenWidth,
        height: chosenHeight,
        dimensionsPreserved: chosenWidth === origW && chosenHeight === origH,
        quality: chosenQuality,
        format: compressedFile.type,
        error: '',
      };
    } catch (err) {
      // Requirement 11: Handle compression errors gracefully without losing the original image
      return {
        compressed: false,
        skippedReason: 'compression_error',
        fallbackToOriginal: true,
        file,
        originalFile: file,
        ...computeCompressionStats(file.size, file.size),
        originalWidth: null,
        originalHeight: null,
        width: null,
        height: null,
        quality: null,
        format: file.type || '',
        error: err?.message || 'Image compression failed; original image preserved.',
      };
    } finally {
      if (decoded && typeof decoded.cleanup === 'function') {
        decoded.cleanup();
      }
    }
  }

  return {
    ONE_MB,
    DEFAULT_SAFE_TARGET_BYTES,
    computeCompressionStats,
    findOptimalQuality,
    compressImageFile,
  };
});
