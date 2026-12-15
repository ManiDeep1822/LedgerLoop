import { execFile } from 'node:child_process';
import { access, readFile, writeFile } from 'node:fs/promises';
import { createServer, request as httpsRequest } from 'node:https';
import { once } from 'node:events';
import { join } from 'node:path';
import { promisify } from 'node:util';

const execute = promisify(execFile);

export async function validationCertificate(folder) {
  let openssl = process.env.OPENSSL_BIN;
  if (!openssl && process.platform === 'win32') {
    const gitOpenSSL = join(process.env.ProgramFiles || 'C:/Program Files', 'Git', 'mingw64', 'bin', 'openssl.exe');
    openssl = await access(gitOpenSSL).then(() => gitOpenSSL, () => undefined);
  }
  const keyFile = join(folder, 'loopback.key');
  const certFile = join(folder, 'loopback.pem');
  const configFile = join(folder, 'openssl.cnf');
  await writeFile(configFile, '[req]\ndistinguished_name=subject\n[subject]\n');
  try {
    await execute(openssl || 'openssl', [
      'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-days', '1',
      '-config', configFile,
      '-subj', '/CN=ToolSwap Loopback Validation',
      '-addext', 'subjectAltName=IP:127.0.0.1',
      '-keyout', keyFile, '-out', certFile,
    ], { timeout: 15_000, windowsHide: true });
  } catch {
    throw new Error('Could not generate a loopback certificate. Install OpenSSL or set OPENSSL_BIN.');
  }
  const [key, cert] = await Promise.all([readFile(keyFile), readFile(certFile)]);
  return { key, cert };
}

export async function withValidationHttps(certificate, handler, run) {
  const server = createServer(certificate).listen(0, '127.0.0.1');
  try {
    await once(server, 'listening');
    const origin = 'https://127.0.0.1:' + server.address().port;
    server.on('request', handler(origin));
    const send = (path, method, body, cookie) => new Promise((resolve, reject) => {
      const req = httpsRequest(origin + path, {
        method, ca: certificate.cert, timeout: 100_000,
        headers: { origin, 'content-type': 'application/json', ...(cookie ? { cookie } : {}) },
      }, res => {
        const chunks = [];
        res.on('data', chunk => chunks.push(chunk));
        res.on('error', reject);
        res.on('end', () => resolve({
          status: res.statusCode,
          headers: res.headers,
          json: () => JSON.parse(Buffer.concat(chunks).toString('utf8')),
        }));
      });
      req.on('timeout', () => req.destroy(new Error('Loopback HTTPS request timed out')));
      req.on('error', reject);
      req.end(body === undefined ? undefined : JSON.stringify(body));
    });
    return await run(send);
  } finally {
    await new Promise(resolve => server.close(resolve));
  }
}
