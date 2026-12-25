import assert from 'node:assert/strict';
import crypto from 'node:crypto';
import test from 'node:test';

import {
  ALLOWED_CONTENT_TYPES,
  createBlobUploadHandler,
  validateUploadPathname,
  verifyUploadGrantToken,
} from '../api/blob-upload.mjs';

const TEST_SECRET = 'unit-test-django-secret-key-2026';
const TEST_ENV = {
  DJANGO_SECRET_KEY: TEST_SECRET,
  BLOB_READ_WRITE_TOKEN: 'vercel_blob_rw_unit_test_store_1234567890',
  MAX_BLOB_UPLOAD_MB: '50',
};

function mintGrantToken(overrides = {}, secret = TEST_SECRET) {
  const payload = {
    scope: 'vercel_blob_upload',
    admin_id: 1,
    username: 'ajmal',
    allowed_folders: ['graphic_gallery', 'graphic_covers', 'website_projects'],
    max_bytes: 50 * 1024 * 1024,
    exp: Math.floor(Date.now() / 1000) + 600,
    ...overrides,
  };
  const b64 = Buffer.from(JSON.stringify(payload), 'utf8').toString('base64url');
  const sig = crypto.createHmac('sha256', secret).update(b64, 'utf8').digest('hex');
  return `${b64}.${sig}`;
}

function makeFakeHandleUpload(captured = {}) {
  return async ({ body, onBeforeGenerateToken, onUploadCompleted }) => {
    if (body.type === 'blob.generate-client-token') {
      const tokenOpts = await onBeforeGenerateToken(
        body.payload.pathname,
        body.payload.clientPayload,
        Boolean(body.payload.multipart)
      );
      captured.tokenOpts = tokenOpts;
      return {
        type: 'blob.generate-client-token',
        clientToken: 'vercel_blob_client_token_mock_ok',
      };
    }
    if (body.type === 'blob.upload-completed') {
      await onUploadCompleted?.(body.payload);
      return { type: 'blob.upload-completed', response: 'ok' };
    }
    throw new Error(`Unsupported event: ${body.type}`);
  };
}

function makeGenerateRequest({ pathname, clientPayload = null, multipart = false, headers = {} }) {
  return new Request('https://www.ajmalkattichira.in/api/blob-upload', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...headers },
    body: JSON.stringify({
      type: 'blob.generate-client-token',
      payload: {
        pathname,
        multipart,
        clientPayload: clientPayload ? JSON.stringify(clientPayload) : null,
      },
    }),
  });
}

test('rejects unauthenticated requests with 401', async () => {
  const handler = createBlobUploadHandler({
    handleUploadFn: makeFakeHandleUpload(),
    env: TEST_ENV,
    fetchImpl: async () => new Response(JSON.stringify({ authenticated: false }), { status: 401 }),
  });

  const req = makeGenerateRequest({
    pathname: 'uploads/graphic_designs/gallery/poster.png',
    clientPayload: { folder: 'graphic_gallery', fileSize: 1024, contentType: 'image/png' },
  });
  const res = await handler(req);
  assert.equal(res.status, 401);
});

test('rejects tampered and expired upload grant tokens with 401', async () => {
  const handler = createBlobUploadHandler({
    handleUploadFn: makeFakeHandleUpload(),
    env: TEST_ENV,
  });

  const tampered = `${mintGrantToken().slice(0, -4)}dead`;
  assert.equal(verifyUploadGrantToken(tampered, TEST_ENV), null);

  const expired = mintGrantToken({ exp: Math.floor(Date.now() / 1000) - 30 });
  assert.equal(verifyUploadGrantToken(expired, TEST_ENV), null);

  const res = await handler(
    makeGenerateRequest({
      pathname: 'uploads/graphic_designs/gallery/poster.webp',
      headers: { 'X-Admin-Upload-Grant': expired },
    })
  );
  assert.equal(res.status, 401);
});

test('rejects path traversal, unauthorized folders, and non-image extensions', () => {
  assert.throws(() => validateUploadPathname('../secret.png'));
  assert.throws(() => validateUploadPathname('uploads/graphic_designs/gallery/../../etc/passwd.png'));
  assert.throws(() => validateUploadPathname('public/evil.png'));
  assert.throws(() => validateUploadPathname('uploads/graphic_designs/gallery/script.svg'));
  assert.throws(() => validateUploadPathname('uploads/graphic_designs/gallery/payload.html'));
  assert.throws(() =>
    validateUploadPathname('uploads/website_projects/thumb.png', ['graphic_gallery'])
  );

  const okAvif = validateUploadPathname('uploads/graphic_designs/gallery/event-poster.avif', [
    'graphic_gallery',
  ]);
  assert.equal(okAvif.folderKey, 'graphic_gallery');
  assert.equal(okAvif.ext, '.avif');
});

test('rejects oversized poster uploads (> 50 MB) with 400', async () => {
  const handler = createBlobUploadHandler({
    handleUploadFn: makeFakeHandleUpload(),
    env: TEST_ENV,
  });

  const res = await handler(
    makeGenerateRequest({
      pathname: 'uploads/graphic_designs/gallery/huge-poster.png',
      multipart: true,
      headers: { 'X-Admin-Upload-Grant': mintGrantToken() },
      clientPayload: {
        folder: 'graphic_gallery',
        fileSize: 55 * 1024 * 1024,
        contentType: 'image/png',
      },
    })
  );
  assert.equal(res.status, 400);
  const body = await res.json();
  assert.match(body.error, /exceeds the maximum allowed limit/i);
});

test('authorizes small and large (18 MB multipart) JPG/PNG/WebP/AVIF uploads cleanly', async () => {
  const captured = {};
  const handler = createBlobUploadHandler({
    handleUploadFn: makeFakeHandleUpload(captured),
    env: TEST_ENV,
  });

  const grant = mintGrantToken();

  // Small AVIF poster
  const smallRes = await handler(
    makeGenerateRequest({
      pathname: 'uploads/graphic_designs/gallery/flyer-small.avif',
      multipart: false,
      headers: { 'X-Admin-Upload-Grant': grant },
      clientPayload: {
        folder: 'graphic_gallery',
        fileSize: 250 * 1024,
        contentType: 'image/avif',
        originalName: 'flyer-small.avif',
        width: 1080,
        height: 1350,
      },
    })
  );
  assert.equal(smallRes.status, 200);
  const smallData = await smallRes.json();
  assert.equal(smallData.type, 'blob.generate-client-token');
  assert.deepEqual(captured.tokenOpts.allowedContentTypes, ALLOWED_CONTENT_TYPES);
  assert.equal(captured.tokenOpts.addRandomSuffix, true);

  // Large 18 MB print poster (previously failed with HTTP 413 on 4.5 MB serverless proxy)
  const largeRes = await handler(
    makeGenerateRequest({
      pathname: 'uploads/graphic_designs/gallery/conclave-poster-hd.png',
      multipart: true,
      headers: { 'X-Admin-Upload-Grant': grant },
      clientPayload: {
        folder: 'graphic_gallery',
        fileSize: 18 * 1024 * 1024,
        contentType: 'image/png',
        originalName: 'conclave-poster-hd.png',
        width: 3508,
        height: 4961,
      },
    })
  );
  assert.equal(largeRes.status, 200);
  assert.equal(captured.tokenOpts.maximumSizeInBytes, 50 * 1024 * 1024);

  // Verify BLOB_READ_WRITE_TOKEN is never leaked in the response body
  const largeText = JSON.stringify(await largeRes.json());
  assert.ok(!largeText.includes(TEST_ENV.BLOB_READ_WRITE_TOKEN));
});
