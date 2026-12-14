import { build } from 'esbuild';
import { chmodSync, copyFileSync, existsSync, mkdirSync, readFileSync, readdirSync, writeFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

process.chdir(dirname(fileURLToPath(import.meta.url)));
if (process.config.variables.node_shared || Number(process.versions.node.split('.')[0]) < 22) {
  throw new Error('Build the bundled MCP with a standalone Node.js 22+ distribution.');
}

// Ship the same standalone executable that built the add-ins, without npm or npx.
const bin = dirname(process.execPath);
const license = [join(bin, 'LICENSE'), join(bin, '../LICENSE')].find(existsSync);
if (!license) throw new Error('Missing Node.js LICENSE. Use the official Node.js distribution.');
const node = process.platform === 'win32' ? 'dist/node.exe' : 'dist/node';
mkdirSync('dist', { recursive: true });
copyFileSync(process.execPath, node);
chmodSync(node, 0o755);

const result = await build({
  entryPoints: ['stdio.mjs'],
  outfile: 'dist/open-websearch.mjs',
  platform: 'node',
  target: 'node22',
  format: 'esm',
  bundle: true,
  minify: true,
  metafile: true,
  legalComments: 'eof',
  // Dynamic imports of Node built-ins in CommonJS dependencies. Expose only the
  // callable so jsdom skips its optional, unbundled synchronous XHR worker.
  banner: { js: 'import {createRequire as nodeRequire} from "node:module"; const require=nodeRequire(import.meta.url).bind(null);' },
});

// Include the licenses of packages actually bundled, including nested dependencies.
const notices = ['Node.js ' + process.version, readFileSync(license, 'utf8')];
const packages = new Set();
for (const input of Object.keys(result.metafile.inputs)) {
  const match = input.match(/^(.+\/node_modules\/|node_modules\/)(@[^/]+\/)?[^/]+/);
  if (match) packages.add(match[0]);
}
for (const dir of [...packages].sort()) {
  const manifest = JSON.parse(readFileSync(resolve(dir, 'package.json'), 'utf8'));
  notices.push(manifest.name + '@' + manifest.version + ' ' + (manifest.license ?? ''));
  for (const file of readdirSync(dir).filter(name => /^(license|copying|notice)([.-]|$)/i.test(name))) {
    notices.push(readFileSync(join(dir, file), 'utf8'));
  }
}
writeFileSync('dist/THIRD_PARTY_NOTICES.txt', notices.join('\n\n'));
