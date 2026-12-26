import assert from 'node:assert/strict';
import test from 'node:test';
import { createRequire } from 'node:module';

const require = createRequire(import.meta.url);
const compressor = require('../admin_panel/image-compressor.js');

test('skips compression for images already <= 1 MB without modifying original file', async () => {
  const smallFile = new File([new Uint8Array(650 * 1024)], 'small-poster.png', {
    type: 'image/png',
  });
  const res = await compressor.compressImageFile(smallFile);
  assert.equal(res.compressed, false);
  assert.equal(res.skippedReason, 'already_under_limit');
  assert.equal(res.file, smallFile);
  assert.equal(res.originalSize, 650 * 1024);
  assert.equal(res.compressedSize, 650 * 1024);
  assert.equal(res.savedPercent, 0);
});

test('binary-search findOptimalQuality selects highest quality that fits <= 1 MB', async () => {
  const target = compressor.DEFAULT_SAFE_TARGET_BYTES; // ~1018 KB
  // Simulate a poster whose WebP size scales smoothly with quality: 1.9 MB at q=0.94, ~900 KB at q=0.83
  const encodeAtQuality = async (q) => {
    const simulatedBytes = Math.round(350_000 + Math.pow(q, 4) * 2_000_000);
    return { size: simulatedBytes, type: 'image/webp' };
  };

  const out = await compressor.findOptimalQuality({
    encodeAtQuality,
    targetBytes: target,
    minQuality: 0.72,
    maxQuality: 0.94,
    iterations: 6,
  });

  assert.equal(out.hitTarget, true);
  assert.ok(out.blob.size <= target, `Expected size <= ${target}, got ${out.blob.size}`);
  // Highest fitting quality for 350k + 2M*q^4 <= 1,042,432 is q ~= 0.766 -> should converge near 0.76
  assert.ok(out.quality >= 0.75 && out.quality <= 0.78, `Unexpected quality: ${out.quality}`);
  assert.ok(out.attempts <= 8);
});

test('handles compression errors gracefully without losing the original file', async () => {
  const largeFile = new File([new Uint8Array(2 * 1024 * 1024)], 'large-poster.png', {
    type: 'image/png',
  });
  // In Node.js without DOM Image/Canvas, decode fails -> must gracefully preserve originalFile!
  const res = await compressor.compressImageFile(largeFile);
  assert.equal(res.compressed, false);
  assert.equal(res.fallbackToOriginal, true);
  assert.equal(res.file, largeFile);
  assert.equal(res.originalFile, largeFile);
  assert.ok(res.error.length > 0);
});

test('computeCompressionStats accurately calculates saved bytes and percentage', () => {
  const stats = compressor.computeCompressionStats(5 * 1024 * 1024, 800 * 1024);
  assert.equal(stats.originalSize, 5 * 1024 * 1024);
  assert.equal(stats.compressedSize, 800 * 1024);
  assert.equal(stats.savedBytes, 5 * 1024 * 1024 - 800 * 1024);
  assert.equal(stats.savedPercent, 84.4);
});
