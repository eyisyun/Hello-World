// game/index.html(게임 원본)을 앱의 www 폴더로 복사하고,
// Firebase 어댑터(src/fb.js)를 www/fb/fb.js 로 묶고, 설정(fb-config.js)을 www/fb/config.js 로 복사합니다.
import { mkdirSync, copyFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { build } from 'esbuild';
const here = dirname(fileURLToPath(import.meta.url));
const root = join(here, '..');
const out = join(root, 'www');
mkdirSync(join(out, 'fb'), { recursive: true });
copyFileSync(join(root, '..', 'game', 'index.html'), join(out, 'index.html'));
copyFileSync(join(root, 'fb-config.js'), join(out, 'fb', 'config.js'));
await build({
  entryPoints: [join(root, 'src', 'fb.js')], bundle: true, format: 'iife', minify: true,
  target: ['es2020'], legalComments: 'none', outfile: join(out, 'fb', 'fb.js'), logLevel: 'warning',
});
console.log('www 준비 완료: index.html, fb/fb.js, fb/config.js');
