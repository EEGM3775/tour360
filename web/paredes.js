// Acha as paredes na malha e mede a espessura: distância entre as duas faces, quando os dois lados foram vistos.
// Sem dependências, para rodar igual no navegador e nos testes.

const mediana = v => { const s = Float64Array.from(v).sort(); return s.length % 2 ? s[s.length >> 1] : (s[s.length / 2 - 1] + s[s.length / 2]) / 2; };

/**
 * @param tri   triângulos no mundo com Y para cima, 9 números cada
 * @param piso  altura do piso
 * @param teto  altura do teto
 * @param metro quanto vale 1 m nas unidades do modelo; só calibra as tolerâncias, não entra na medida
 * @returns { duplas: [{ cantos, meio, comprimento, espessura, variacao }], simples: [{ cantos, comprimento }] }
 *          cantos em [x, z]; "simples" são as paredes vistas de um lado só, sem espessura conhecida
 */
export function acharParedes(tri, { piso, teto, metro }) {
  const cel = .1 * metro, topo = Math.min(piso + 2.4 * metro, piso + .93 * (teto - piso));
  // Parede sobe até perto do teto. As duas faixas deixam de fora móvel, bancada e verga de porta.
  const faixas = [[piso + .9 * metro, piso + 1.9 * metro], [Math.min(piso + 1.95 * metro, topo - .2 * metro), topo]];
  const am = colher(tri, faixas, cel);
  const duplas = [], simples = [];
  for (const dir of direcoes(am)) {
    const lados = [-1, 1].map(s => planos(am, dir, s, faixas, metro, cel));
    const pares = [];
    for (const a of lados[0]) for (const b of lados[1]) {
      const e = b.s - a.s; // normais para fora: há parede maciça entre as duas faces
      if (e < .03 * metro || e > .6 * metro) continue;
      for (const [i0, i1] of a.trechos) for (const [j0, j1] of b.trechos) {
        const de = Math.max(i0, j0), ate = Math.min(i1, j1);
        if (ate - de + 1 >= 4) pares.push({ a, b, de, ate, e });
      }
    }
    const usado = new Map([...lados[0], ...lados[1]].map(p => [p, new Set()]));
    for (const { a, b, de, ate } of pares.sort((p, q) => p.e - q.e)) {
      const livres = []; for (let i = de; i <= ate; i++) if (!usado.get(a).has(i) && !usado.get(b).has(i)) livres.push(i);
      if (livres.length < 4) continue;
      const esp = livres.filter(i => a.local.has(i) && b.local.has(i)).map(i => b.local.get(i) - a.local.get(i));
      if (esp.length < 3) continue;
      livres.forEach(i => { usado.get(a).add(i); usado.get(b).add(i); });
      const espessura = mediana(esp), t0 = livres[0] * cel, t1 = (livres.at(-1) + 1) * cel;
      const centro = mediana(livres.filter(i => a.local.has(i) && b.local.has(i)).map(i => (a.local.get(i) + b.local.get(i)) / 2));
      duplas.push({
        cantos: retangulo(dir, centro - espessura / 2, centro + espessura / 2, t0, t1), meio: ponto(dir, centro, (t0 + t1) / 2),
        comprimento: t1 - t0, espessura, variacao: 1.4826 * mediana(esp.map(v => Math.abs(v - espessura))),
      });
    }
    lados.forEach((ps, k) => ps.forEach(p => {
      for (const [i0, i1] of p.trechos) for (let i = i0; i <= i1; i++) {
        if (usado.get(p).has(i)) continue;
        let f = i; while (f < i1 && !usado.get(p).has(f + 1)) f++;
        if (f - i + 1 >= 4) { const s = p.s, fora = s - (k ? 1 : -1) * .03 * metro; simples.push({ cantos: retangulo(dir, Math.min(s, fora), Math.max(s, fora), i * cel, (f + 1) * cel), comprimento: (f - i + 1) * cel }); }
        i = f;
      }
    }));
  }
  return { duplas, simples };
}

const ponto = ({ x, z }, s, t) => [s * x - t * z, s * z + t * x];
const retangulo = (d, s0, s1, t0, t1) => [ponto(d, s0, t0), ponto(d, s1, t0), ponto(d, s1, t1), ponto(d, s0, t1)];

function colher(tri, faixas, cel) { // amostras das faces verticais; triângulo grande é dividido
  const x = [], y = [], z = [], nx = [], nz = [], area = [];
  const baixo = faixas[0][0], alto = faixas[1][1];
  for (let k = 0; k < tri.length; k += 9) {
    const ay = tri[k + 1], by = tri[k + 4], cy = tri[k + 7];
    if (Math.max(ay, by, cy) < baixo || Math.min(ay, by, cy) > alto) continue;
    const ax = tri[k], az = tri[k + 2], ux = tri[k + 3] - ax, uy = by - ay, uz = tri[k + 5] - az, vx = tri[k + 6] - ax, vy = cy - ay, vz = tri[k + 8] - az;
    const px = uy * vz - uz * vy, py = uz * vx - ux * vz, pz = ux * vy - uy * vx, m = Math.hypot(px, py, pz), h = Math.hypot(px, pz);
    if (!(m > 0) || Math.abs(py) > .35 * m) continue;
    const lado = Math.max(Math.hypot(ux, uy, uz), Math.hypot(vx, vy, vz), Math.hypot(ux - vx, uy - vy, uz - vz));
    const n = Math.min(400, Math.max(1, Math.ceil(lado / (cel * .7)))), fatia = m / 2 / (n * n);
    for (let i = 0; i < n; i++) for (let j = 0; j < 2 * (n - i) - 1; j++) {
      const q = j >> 1, r = j % 2 ? 2 / 3 : 1 / 3, u = (i + r) / n, v = (q + r) / n, yy = ay + u * uy + v * vy;
      if (yy < baixo || yy > alto) continue;
      x.push(ax + u * ux + v * vx); y.push(yy); z.push(az + u * uz + v * vz); nx.push(px / h); nz.push(pz / h); area.push(fatia);
    }
  }
  return { x, y, z, nx, nz, area };
}

function direcoes({ nx, nz, area }) { // para onde as paredes olham, sem distinguir os dois lados
  const hist = new Float64Array(180); let total = 0;
  const ang = nx.map((v, i) => { const g = (Math.atan2(nz[i], v) * 180 / Math.PI + 360) % 180; hist[Math.floor(g) % 180] += area[i]; total += area[i]; return g; });
  const suave = hist.map((_, i) => { let s = 0; for (let k = -4; k <= 4; k++) s += hist[(i + k + 180) % 180]; return s; });
  const r = [], longe = (a, b) => { const d = Math.abs(a - b) % 180; return Math.min(d, 180 - d); };
  for (const i of [...suave.keys()].sort((a, b) => suave[b] - suave[a])) {
    if (suave[i] < .05 * total || r.length >= 6) break;
    if (r.some(d => longe(d.g, i + .5) < 20)) continue;
    let c = 0, s = 0; // média em ângulo dobrado, porque 0 e 180 graus são a mesma direção
    for (let k = 0; k < ang.length; k++) if (longe(ang[k], i + .5) < 8) { const a = ang[k] * Math.PI / 90; c += area[k] * Math.cos(a); s += area[k] * Math.sin(a); }
    const g = Math.atan2(s, c) / 2; r.push({ g: (g * 180 / Math.PI + 180) % 180, x: Math.cos(g), z: Math.sin(g) });
  }
  return r;
}

function planos(am, dir, sinal, faixas, metro, cel) { // faces de parede que olham para um dos lados
  const bin = .02 * metro, folga = .07 * metro, S = [], T = [], Y = [], A = [];
  for (let i = 0; i < am.x.length; i++) if ((am.nx[i] * dir.x + am.nz[i] * dir.z) * sinal > .9) {
    S.push(am.x[i] * dir.x + am.z[i] * dir.z); T.push(Math.floor((am.z[i] * dir.x - am.x[i] * dir.z) / cel)); Y.push(am.y[i]); A.push(am.area[i]);
  }
  const vivos = new Set(S.keys()), r = [];
  for (let vez = 0; vez < 60 && vivos.size; vez++) {
    const hist = new Map(); for (const i of vivos) { const b = Math.round(S[i] / bin); for (let k = -2; k <= 2; k++) hist.set(b + k, (hist.get(b + k) ?? 0) + A[i]); }
    let pico = null, maior = .25 * metro * metro; for (const [b, a] of hist) if (a > maior) { maior = a; pico = b; }
    if (pico === null) break;
    const meus = [...vivos].filter(i => Math.abs(S[i] - pico * bin) <= folga); meus.forEach(i => vivos.delete(i));
    const s = mediana(meus.map(i => S[i])), colunas = new Map();
    for (const i of meus) { if (!colunas.has(T[i])) colunas.set(T[i], []); colunas.get(T[i]).push(i); }
    const cheias = [...colunas].filter(([, is]) => faixas.every(([a, b]) => {
      const n = Math.max(1, Math.round((b - a) / cel)), v = new Set(is.filter(i => Y[i] >= a && Y[i] < b).map(i => Math.floor((Y[i] - a) / (b - a) * n))); return v.size >= n * .5;
    })).map(([t]) => t).sort((a, b) => a - b);
    const trechos = []; // falha pequena da reconstrução é emendada; vão de porta não
    for (const t of cheias) { const u = trechos.at(-1); if (u && t - u[1] <= 4) u[1] = t; else trechos.push([t, t]); }
    const bons = trechos.filter(([a, b]) => b - a + 1 >= 4); if (!bons.length) continue;
    r.push({ s, trechos: bons, local: new Map(cheias.map(t => [t, mediana(colunas.get(t).map(i => S[i]))])) });
  }
  return r;
}
