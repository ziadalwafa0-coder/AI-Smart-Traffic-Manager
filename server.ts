import { spawn, type ChildProcess } from 'node:child_process';
import crypto from 'node:crypto';
import fs from 'node:fs';
import http from 'node:http';
import path from 'node:path';
import express from 'express';
import { createServer as createViteServer } from 'vite';

const PORT = 3000;
const CV_PORT = 8001;
const ROOT_DIR = process.cwd();
const UPLOADS_DIR = path.join(ROOT_DIR, 'data', 'uploads');
const ALLOWED_VIDEO_EXTS = new Set(['.mp4', '.avi', '.mov', '.webm', '.mkv']);
const MAX_UPLOAD_BYTES = 1024 * 1024 * 1024; // 1 GB
const MAX_CHUNK_BYTES = 16 * 1024 * 1024; // 16 MB per chunk

interface UploadSession {
  destPath: string;
  originalName: string;
  bytesWritten: number;
  createdAt: number;
}

const uploadSessions = new Map<string, UploadSession>();

let cvProcess: ChildProcess | null = null;

function resolvePythonExecutable(): string {
  const candidates = [
    path.join(ROOT_DIR, '.venv', 'bin', 'python'),
    path.join(ROOT_DIR, '.venv', 'Scripts', 'python.exe'),
    'python3',
    'python',
  ];
  for (const candidate of candidates) {
    if (candidate === 'python3' || candidate === 'python') {
      return candidate;
    }
    if (fs.existsSync(candidate)) {
      return candidate;
    }
  }
  return 'python3';
}

function startCvService(): void {
  if (cvProcess && !cvProcess.killed) return;
  const pythonBin = resolvePythonExecutable();
  cvProcess = spawn(pythonBin, ['-m', 'core.cv_service', '--host', '127.0.0.1', '--port', String(CV_PORT)], {
    cwd: ROOT_DIR,
    stdio: ['ignore', 'pipe', 'pipe'],
  });
  cvProcess.stdout?.on('data', (chunk) => {
    const msg = chunk.toString().trim();
    if (msg) console.log(`[cv-engine] ${msg}`);
  });
  cvProcess.stderr?.on('data', (chunk) => {
    const msg = chunk.toString().trim();
    if (msg) console.error(`[cv-engine] ${msg}`);
  });
  cvProcess.on('exit', (code) => {
    console.warn(`[cv-engine] exited with code ${code}`);
    cvProcess = null;
  });
}

async function waitForCvReady(timeoutMs = 12000): Promise<boolean> {
  const start = Date.now();
  while (Date.now() - start < timeoutMs) {
    const ok = await new Promise<boolean>((resolve) => {
      const req = http.get(`http://127.0.0.1:${CV_PORT}/health`, (res) => {
        res.resume();
        resolve(res.statusCode === 200);
      });
      req.on('error', () => resolve(false));
      req.setTimeout(500, () => {
        req.destroy();
        resolve(false);
      });
    });
    if (ok) return true;
    await new Promise((r) => setTimeout(r, 250));
  }
  return false;
}

function proxyToCv(req: express.Request, res: express.Response, targetPath: string): void {
  const proxyReq = http.request(
    {
      hostname: '127.0.0.1',
      port: CV_PORT,
      path: targetPath,
      method: req.method,
      headers: {
        ...req.headers,
        host: `127.0.0.1:${CV_PORT}`,
      },
    },
    (proxyRes) => {
      proxyRes.socket?.setNoDelay?.(true);
      res.socket?.setNoDelay?.(true);
      res.status(proxyRes.statusCode || 502);
      for (const [k, v] of Object.entries(proxyRes.headers)) {
        if (v !== undefined) res.setHeader(k, v);
      }
      res.flushHeaders?.();
      proxyRes.pipe(res);
    },
  );

  proxyReq.on('error', (err) => {
    if (!res.headersSent) {
      res.status(503).json({ error: `CV engine unavailable: ${err.message}` });
    }
  });

  req.pipe(proxyReq);
}

function callCvJson(endpointPath: string, payload: Record<string, unknown>): Promise<{ status: number; body: Record<string, unknown> }> {
  return new Promise((resolve, reject) => {
    const raw = Buffer.from(JSON.stringify(payload), 'utf-8');
    const req = http.request(
      {
        hostname: '127.0.0.1',
        port: CV_PORT,
        path: endpointPath,
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'Content-Length': String(raw.length),
        },
      },
      (res) => {
        const chunks: Buffer[] = [];
        res.on('data', (c) => chunks.push(Buffer.from(c)));
        res.on('end', () => {
          try {
            const parsed = JSON.parse(Buffer.concat(chunks).toString('utf-8') || '{}');
            resolve({ status: res.statusCode || 500, body: parsed });
          } catch {
            resolve({ status: res.statusCode || 500, body: { error: 'Invalid JSON from CV service.' } });
          }
        });
      },
    );
    req.on('error', reject);
    req.write(raw);
    req.end();
  });
}

function cleanupExpiredUploadSessions(): void {
  const cutoff = Date.now() - 60 * 60 * 1000;
  for (const [id, session] of uploadSessions.entries()) {
    if (session.createdAt < cutoff) {
      uploadSessions.delete(id);
      fs.rm(session.destPath, { force: true }, () => {});
    }
  }
}

async function main(): Promise<void> {
  fs.mkdirSync(UPLOADS_DIR, { recursive: true });
  startCvService();
  const ready = await waitForCvReady();
  if (!ready) {
    console.warn('[server] CV service did not become ready within timeout; continuing startup.');
  }

  const app = express();

  app.get('/api/docs/:docName', (req, res) => {
    const docName = req.params.docName;
    const allowed: Record<string, string> = {
      technical: path.join(ROOT_DIR, 'docs', 'TECHNICAL_DOCUMENTATION.md'),
      arabic: path.join(ROOT_DIR, 'docs', 'ARABIC_PRESENTATION_GUIDE.md'),
      license: path.join(ROOT_DIR, 'assets', 'SOURCE_LICENSE.md'),
    };
    const filePath = allowed[docName];
    if (!filePath || !fs.existsSync(filePath)) {
      res.status(404).json({ error: 'Document not found' });
      return;
    }
    res.json({ content: fs.readFileSync(filePath, 'utf-8') });
  });

  app.post('/api/cv/upload-init', express.json(), (req, res) => {
    cleanupExpiredUploadSessions();
    const rawName = typeof req.body?.filename === 'string' ? req.body.filename : 'uploaded.mp4';
    const baseName = path.basename(rawName).replace(/[^a-zA-Z0-9._-]/g, '_') || 'uploaded.mp4';
    const ext = path.extname(baseName).toLowerCase();
    if (!ALLOWED_VIDEO_EXTS.has(ext)) {
      res.status(400).json({ error: `Unsupported video format '${ext}'. Allowed: MP4, AVI, MOV, WEBM, MKV.` });
      return;
    }
    const size = Number(req.body?.size ?? 0);
    if (!Number.isFinite(size) || size <= 0 || size > MAX_UPLOAD_BYTES) {
      res.status(400).json({ error: 'Video file size must be between 1 byte and 1 GB.' });
      return;
    }

    const uploadId = crypto.randomUUID();
    const destPath = path.resolve(UPLOADS_DIR, `${uploadId}_${baseName}`);
    if (!destPath.startsWith(path.resolve(UPLOADS_DIR) + path.sep)) {
      res.status(400).json({ error: 'Invalid destination filename.' });
      return;
    }
    fs.writeFileSync(destPath, '');
    uploadSessions.set(uploadId, {
      destPath,
      originalName: path.basename(rawName),
      bytesWritten: 0,
      createdAt: Date.now(),
    });
    res.json({ ok: true, uploadId, filename: path.basename(rawName) });
  });

  app.post('/api/cv/upload-chunk', (req, res) => {
    const uploadId = typeof req.query.uploadId === 'string' ? req.query.uploadId : '';
    const session = uploadSessions.get(uploadId);
    if (!session) {
      req.resume();
      res.status(404).json({ error: 'Upload session not found or expired.' });
      return;
    }

    const writeStream = fs.createWriteStream(session.destPath, { flags: 'a' });
    let chunkBytes = 0;
    let aborted = false;

    const fail = (status: number, msg: string) => {
      if (aborted) return;
      aborted = true;
      req.unpipe(writeStream);
      writeStream.destroy();
      req.resume();
      if (!res.headersSent) res.status(status).json({ error: msg });
    };

    req.on('data', (chunk: Buffer) => {
      chunkBytes += chunk.length;
      if (chunkBytes > MAX_CHUNK_BYTES) {
        fail(413, 'Chunk exceeds maximum allowed size.');
        return;
      }
      if (session.bytesWritten + chunkBytes > MAX_UPLOAD_BYTES) {
        fail(413, 'Uploaded video exceeds 1 GB limit.');
      }
    });

    req.on('aborted', () => {
      aborted = true;
      writeStream.destroy();
    });

    writeStream.on('error', (err) => {
      fail(500, `Failed to write upload chunk: ${err.message}`);
    });

    writeStream.on('finish', () => {
      if (aborted) return;
      session.bytesWritten += chunkBytes;
      res.json({ ok: true, bytesWritten: session.bytesWritten });
    });

    req.pipe(writeStream);
  });

  app.post('/api/cv/upload-complete', express.json(), async (req, res) => {
    const uploadId = typeof req.body?.uploadId === 'string' ? req.body.uploadId : '';
    const session = uploadSessions.get(uploadId);
    if (!session) {
      res.status(404).json({ error: 'Upload session not found or expired.' });
      return;
    }
    uploadSessions.delete(uploadId);

    if (session.bytesWritten <= 0) {
      fs.rm(session.destPath, { force: true }, () => {});
      res.status(400).json({ error: 'Uploaded file is empty.' });
      return;
    }

    try {
      if (!cvProcess) startCvService();
      const validation = await callCvJson('/cv/validate-file', { path: session.destPath });
      if (validation.status !== 200) {
        fs.rm(session.destPath, { force: true }, () => {});
        res.status(validation.status).json(validation.body);
        return;
      }
      res.json({
        ok: true,
        path: session.destPath,
        filename: session.originalName,
        info: validation.body.info,
      });
    } catch (err) {
      res.status(503).json({
        error: err instanceof Error ? err.message : 'Failed to validate uploaded video.',
      });
    }
  });

  app.use('/api', (req, res) => {
    if (!cvProcess) startCvService();
    proxyToCv(req, res, req.url);
  });

  const isProd = process.env.NODE_ENV === 'production';
  if (!isProd) {
    const vite = await createViteServer({
      server: { middlewareMode: true },
      appType: 'spa',
    });
    app.use(vite.middlewares);
  } else {
    const distDir = path.join(ROOT_DIR, 'dist');
    app.use(express.static(distDir));
    app.get('*', (_req, res) => {
      res.sendFile(path.join(distDir, 'index.html'));
    });
  }

  const server = app.listen(PORT, '0.0.0.0', () => {
    console.log(`Smart Traffic Control Center running at http://localhost:${PORT}`);
  });

  const shutdown = () => {
    server.close();
    if (cvProcess && !cvProcess.killed) {
      cvProcess.kill('SIGTERM');
    }
    process.exit(0);
  };
  process.on('SIGINT', shutdown);
  process.on('SIGTERM', shutdown);
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
