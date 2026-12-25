/**
 * Vercel Node.js Serverless Function — Direct Vercel Blob Client Upload Token Endpoint.
 *
 * Uses the official `@vercel/blob/client` `handleUpload()` server flow so the browser
 * uploads graphic design posters and project media directly to Vercel Blob Storage,
 * completely bypassing the 4.5 MB Vercel Serverless Function request body limit (HTTP 413).
 *
 * Security:
 *  - BLOB_READ_WRITE_TOKEN stays strictly server-side.
 *  - Every token issuance requires verified Admin authentication (HMAC-SHA256 upload grant
 *    issued by Django IsPortfolioAdmin or verified /api/admin/me/ session cookie).
 *  - Enforces strict folder prefixes, safe filename characters, allowed image MIME types
 *    (JPEG, PNG, WebP, AVIF), and configurable maximum file size.
 */
import crypto from 'node:crypto';
import { handleUpload } from '@vercel/blob/client';

export const ALLOWED_CONTENT_TYPES = [
  'image/jpeg',
  'image/png',
  'image/webp',
  'image/avif',
];

export const ALLOWED_EXTENSIONS = new Set([
  '.jpg',
  '.jpeg',
  '.png',
  '.webp',
  '.avif',
]);

export const UPLOAD_FOLDER_PREFIXES = {
  graphic_gallery: 'uploads/graphic_designs/gallery/',
  graphic_covers: 'uploads/graphic_designs/covers/',
  website_projects: 'uploads/website_projects/',
};

export class UploadAuthError extends Error {
  constructor(message = 'Admin authentication required.') {
    super(message);
    this.name = 'UploadAuthError';
    this.statusCode = 401;
  }
}

export class UploadValidationError extends Error {
  constructor(message) {
    super(message);
    this.name = 'UploadValidationError';
    this.statusCode = 400;
  }
}

export function getMaxBlobUploadBytes(env = process.env) {
  const rawMb = Number.parseInt(String(env.MAX_BLOB_UPLOAD_MB || '50'), 10);
  const clampedMb = Number.isFinite(rawMb) ? Math.min(Math.max(rawMb, 1), 100) : 50;
  return clampedMb * 1024 * 1024;
}

export function getSigningSecret(env = process.env) {
  const direct = (env.DJANGO_SECRET_KEY || env.SECRET_KEY || '').trim();
  if (direct) return direct;
  if (env.VERCEL || env.VERCEL_ENV) {
    const seed = env.VERCEL_PROJECT_ID || env.VERCEL_URL || 'ajmal-portfolio-vercel';
    return crypto.createHash('sha256').update(`ajmal-portfolio::${seed}`, 'utf8').digest('hex');
  }
  return '';
}

function base64UrlDecodeToString(value) {
  const normalized = value.replace(/-/g, '+').replace(/_/g, '/');
  const padLen = (4 - (normalized.length % 4)) % 4;
  return Buffer.from(normalized + '='.repeat(padLen), 'base64').toString('utf8');
}

/**
 * Verifies an HMAC-SHA256 upload grant token issued by Django's /api/admin/blob-upload-auth/.
 * Token format: "<base64url(json_payload)>.<hex_hmac_sha256>"
 */
export function verifyUploadGrantToken(token, env = process.env, nowSec = Date.now() / 1000) {
  if (!token || typeof token !== 'string') {
    return null;
  }
  const secret = getSigningSecret(env);
  if (!secret) {
    return null;
  }

  const parts = token.trim().split('.');
  if (parts.length !== 2 || !parts[0] || !parts[1]) {
    return null;
  }

  const [payloadB64, providedSigHex] = parts;
  if (!/^[a-f0-9]{64}$/i.test(providedSigHex)) {
    return null;
  }

  const expectedSigHex = crypto
    .createHmac('sha256', secret)
    .update(payloadB64, 'utf8')
    .digest('hex');

  const providedBuf = Buffer.from(providedSigHex.toLowerCase(), 'hex');
  const expectedBuf = Buffer.from(expectedSigHex.toLowerCase(), 'hex');
  if (providedBuf.length !== expectedBuf.length || !crypto.timingSafeEqual(providedBuf, expectedBuf)) {
    return null;
  }

  let payload;
  try {
    payload = JSON.parse(base64UrlDecodeToString(payloadB64));
  } catch {
    return null;
  }

  if (!payload || typeof payload !== 'object') return null;
  if (payload.scope !== 'vercel_blob_upload') return null;
  if (!payload.admin_id || !payload.username) return null;
  if (typeof payload.exp !== 'number' || payload.exp <= nowSec) return null;

  return payload;
}

/**
 * Validates that a client-requested upload pathname lives strictly inside one of the
 * permitted portfolio upload directories with a safe filename and allowed image extension.
 */
export function validateUploadPathname(pathname, allowedFolders = null) {
  if (!pathname || typeof pathname !== 'string') {
    throw new UploadValidationError('Upload pathname is required.');
  }
  const clean = pathname.trim();
  if (
    !clean ||
    clean.startsWith('/') ||
    clean.includes('..') ||
    clean.includes('\\') ||
    clean.includes('\0') ||
    !/^[a-zA-Z0-9._/-]+$/.test(clean)
  ) {
    throw new UploadValidationError('Invalid upload path.');
  }

  let matchedFolderKey = null;
  let relativeFilename = '';
  for (const [folderKey, prefix] of Object.entries(UPLOAD_FOLDER_PREFIXES)) {
    if (clean.startsWith(prefix)) {
      matchedFolderKey = folderKey;
      relativeFilename = clean.slice(prefix.length);
      break;
    }
  }

  if (!matchedFolderKey) {
    throw new UploadValidationError('Upload path is outside permitted portfolio upload folders.');
  }
  if (Array.isArray(allowedFolders) && allowedFolders.length > 0 && !allowedFolders.includes(matchedFolderKey)) {
    throw new UploadValidationError(`Upload token is not authorized for folder "${matchedFolderKey}".`);
  }
  if (!relativeFilename || relativeFilename.includes('/') || relativeFilename.startsWith('.')) {
    throw new UploadValidationError('Upload filename must be a single safe file inside the target folder.');
  }

  const dotIdx = relativeFilename.lastIndexOf('.');
  const ext = dotIdx >= 0 ? relativeFilename.slice(dotIdx).toLowerCase() : '';
  if (!ALLOWED_EXTENSIONS.has(ext)) {
    throw new UploadValidationError(
      `Unsupported image format "${ext || 'unknown'}". Allowed formats: JPG, JPEG, PNG, WebP, AVIF.`
    );
  }

  return { folderKey: matchedFolderKey, filename: relativeFilename, ext };
}

/**
 * Fallback admin verification via Django's /api/admin/me/ when only session cookies are sent.
 */
async function verifyAdminViaSessionEndpoint(request, fetchImpl = fetch) {
  const cookie = request.headers.get('cookie') || '';
  const auth = request.headers.get('authorization') || '';
  if (!cookie && !auth) {
    return null;
  }

  let origin = '';
  try {
    origin = new URL(request.url).origin;
  } catch {
    return null;
  }

  const forwardHeaders = { Accept: 'application/json' };
  if (cookie) forwardHeaders.Cookie = cookie;
  if (auth) forwardHeaders.Authorization = auth;

  const bypass = request.headers.get('x-vercel-protection-bypass');
  if (bypass) forwardHeaders['x-vercel-protection-bypass'] = bypass;

  try {
    const res = await fetchImpl(`${origin}/api/admin/me/`, {
      method: 'GET',
      headers: forwardHeaders,
    });
    if (!res.ok) return null;
    const data = await res.json();
    if (data && data.authenticated && data.admin && data.admin.username) {
      return {
        admin_id: data.admin.id,
        username: data.admin.username,
        allowed_folders: Object.keys(UPLOAD_FOLDER_PREFIXES),
      };
    }
  } catch (err) {
    console.error('[blob-upload] Session verification fallback failed:', err?.message || err);
  }
  return null;
}

/**
 * Factory for creating the POST handler (makes unit testing with injected handleUpload clean).
 */
export function createBlobUploadHandler({
  handleUploadFn = handleUpload,
  env = process.env,
  fetchImpl = fetch,
} = {}) {
  return async function postHandler(request) {
    let body;
    try {
      body = await request.json();
    } catch {
      return Response.json(
        { error: 'Invalid JSON request payload.' },
        { status: 400 }
      );
    }

    if (!body || typeof body !== 'object' || !body.type) {
      return Response.json(
        { error: 'Missing Vercel Blob handleUpload event type.' },
        { status: 400 }
      );
    }

    const blobToken = (env.BLOB_READ_WRITE_TOKEN || '').trim();
    if (!blobToken) {
      console.error('[blob-upload] BLOB_READ_WRITE_TOKEN is not configured on the server.');
      return Response.json(
        { error: 'Vercel Blob storage is not configured on the server.' },
        { status: 500 }
      );
    }

    const maxBytes = getMaxBlobUploadBytes(env);

    try {
      const jsonResponse = await handleUploadFn({
        body,
        request,
        token: blobToken,
        onBeforeGenerateToken: async (pathname, clientPayload) => {
          // 1. Authenticate admin user before issuing any upload token
          const grantHeader = request.headers.get('x-admin-upload-grant') || '';
          let authContext = verifyUploadGrantToken(grantHeader, env);
          if (!authContext) {
            authContext = await verifyAdminViaSessionEndpoint(request, fetchImpl);
          }
          if (!authContext) {
            throw new UploadAuthError('Admin authentication required to upload portfolio media.');
          }

          // 2. Validate destination pathname & extension
          const { folderKey } = validateUploadPathname(pathname, authContext.allowed_folders);

          // 3. Validate client metadata (file size & MIME type)
          let meta = {};
          if (clientPayload) {
            try {
              meta = JSON.parse(clientPayload);
            } catch {
              throw new UploadValidationError('Invalid upload metadata payload.');
            }
          }

          const effectiveMaxBytes =
            typeof authContext.max_bytes === 'number' && authContext.max_bytes > 0
              ? Math.min(authContext.max_bytes, maxBytes)
              : maxBytes;

          if (meta.fileSize !== undefined && meta.fileSize !== null) {
            const sizeNum = Number(meta.fileSize);
            if (!Number.isFinite(sizeNum) || sizeNum <= 0) {
              throw new UploadValidationError('File appears empty or invalid.');
            }
            if (sizeNum > effectiveMaxBytes) {
              const limitMb = Math.round((effectiveMaxBytes / (1024 * 1024)) * 10) / 10;
              throw new UploadValidationError(
                `File size exceeds the maximum allowed limit of ${limitMb} MB.`
              );
            }
          }

          if (meta.contentType && !ALLOWED_CONTENT_TYPES.includes(String(meta.contentType).toLowerCase())) {
            throw new UploadValidationError(
              `Unsupported image MIME type "${meta.contentType}". Allowed: JPEG, PNG, WebP, AVIF.`
            );
          }

          return {
            allowedContentTypes: ALLOWED_CONTENT_TYPES,
            maximumSizeInBytes: effectiveMaxBytes,
            addRandomSuffix: true,
            allowOverwrite: false,
            cacheControlMaxAge: 31536000,
            validUntil: Date.now() + 10 * 60 * 1000,
            tokenPayload: JSON.stringify({
              adminId: authContext.admin_id,
              username: authContext.username,
              folder: folderKey,
              originalName: String(meta.originalName || '').slice(0, 140),
              width: Number.isFinite(Number(meta.width)) ? Number(meta.width) : null,
              height: Number.isFinite(Number(meta.height)) ? Number(meta.height) : null,
            }),
          };
        },
        onUploadCompleted: async ({ blob, tokenPayload }) => {
          // Database record creation is triggered immediately by the authenticated Admin UI
          // via POST /api/graphic-designs/register-blob/ (works identically in dev, preview, & prod).
          console.info('[blob-upload] Direct Blob upload completed:', {
            pathname: blob?.pathname,
            contentType: blob?.contentType,
            hasTokenPayload: Boolean(tokenPayload),
          });
        },
      });

      return Response.json(jsonResponse, { status: 200 });
    } catch (error) {
      const statusCode =
        error instanceof UploadAuthError
          ? 401
          : error instanceof UploadValidationError
            ? 400
            : 400;
      console.error('[blob-upload] Upload handler error:', {
        statusCode,
        message: error?.message || String(error),
      });
      // Returning 400 on non-auth failures ensures Vercel Blob does not retry bad webhook payloads.
      return Response.json(
        { error: error?.message || 'Unable to authorize blob upload.' },
        { status: statusCode }
      );
    }
  };
}

export const POST = createBlobUploadHandler();
