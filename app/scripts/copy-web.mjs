// game/index.html(게임 원본)을 앱의 www 폴더로 복사합니다.
import { mkdirSync, copyFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
const here = dirname(fileURLToPath(import.meta.url));
const src = join(here, '..', '..', 'game', 'index.html');
const out = join(here, '..', 'www');
mkdirSync(out, { recursive: true });
copyFileSync(src, join(out, 'index.html'));
console.log('copied game/index.html -> app/www/index.html');
