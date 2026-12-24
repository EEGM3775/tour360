// Gera capturas do apartamento sintético: node demo/gerar.mjs [360|fotos] <pasta de saída> [tripe]
import { createServer } from 'node:http';
import { readFile, writeFile, mkdir } from 'node:fs/promises';
import { createRequire } from 'node:module';
import path from 'node:path';
const req = createRequire(import.meta.url);
const { chromium } = req('playwright');
const [modo = '360', saida = 'demo/capturas', extra] = process.argv.slice(2);
const raiz = path.resolve(import.meta.dirname, '..');
const srv = createServer(async (q, r) => {
  const f = q.url === '/' ? 'demo/cena.html' : 'node_modules' + path.posix.normalize(q.url);
  try { const d = await readFile(path.join(raiz, f)); r.setHeader('content-type', f.endsWith('html') ? 'text/html' : 'text/javascript'); r.end(d); }
  catch { r.statusCode = 404; r.end(); }
}).listen(0);
await new Promise(ok => srv.on('listening', ok));
const nav = await chromium.launch({ args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'] });
const pg = await nav.newPage(); pg.on('pageerror', e => console.error(e));
await pg.goto(`http://localhost:${srv.address().port}/`); await pg.waitForFunction('window.pronto', null, { timeout: 60000 });
await mkdir(saida, { recursive: true });
const verdade = [];
const salvar = async (n, dados, pos) => { await writeFile(path.join(saida, n), Buffer.from(dados, 'base64')); verdade.push({ arquivo: n, pos }); };
let i = 0; const nome = () => `cap_${String(++i).padStart(3, '0')}.jpg`;
if (modo === '360') {
  const pts = [[.8,1.6],[.8,2.4],[.8,3.4],[.8,4.3],[1.8,1.7],[1.9,2.2],[2.2,4.2],[3.0,1.0],[3.2,1.8],[3.3,2.6],[3.2,3.5],[3.1,4.3],[4.0,1.0],[4.1,1.8],[4.2,2.5],[4.1,3.4],[4.7,2.5],[5.3,2.5],[5.6,3.2],[5.7,2.4],[5.8,4.2],[6.4,2.5],[6.4,3.3],[6.4,4.0],[7.2,2.5],[7.4,3.3]];
  for (const [x, z] of pts) { const p = [x, 1.5 + .06 * Math.sin(i * 2.1), z]; await salvar(nome(), await pg.evaluate(a => pano(...a), [...p, i * .35, extra === 'tripe']), p); }
} else {
  for (const [cx, cz, rx, rz] of [[2.6, 2.1, 1.3, .5], [3.2, 2.6, 1.1, 1.0], [6.4, 3.1, .8, .7]])
    for (let k = 0; k < 28; k++) { const a = k / 28 * 2 * Math.PI, p = [cx + rx * Math.cos(a), 1.45 + .15 * Math.sin(a * 3), cz + rz * Math.sin(a)];
      await salvar(nome(), await pg.evaluate(v => foto(...v), [...p, -a + (k % 2 ? .25 : -.25), k % 3 === 0 ? -.35 : -.05]), p); }
  for (let k = 0; k < 14; k++) { const p = [3.4 + k * .22, 1.5, 2.5]; await salvar(nome(), await pg.evaluate(v => foto(...v), [...p, -Math.PI / 2 + (k % 2 ? .3 : -.3), -.1]), p); }
}
await writeFile(path.join(saida, 'verdade.json'), JSON.stringify(verdade)); await nav.close(); srv.close(); console.log(`${i} imagens em ${saida}`);
