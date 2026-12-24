import test from 'node:test';
import assert from 'node:assert/strict';
import { acharParedes } from '../web/paredes.js';

// caixa com as faces para fora: canto mínimo + tamanho
function caixa(x, y, z, w, h, d) {
  const p = (i, j, k) => [x + i * w, y + j * h, z + k * d], q = (a, b, c, e) => [...a, ...b, ...c, ...a, ...c, ...e];
  return [
    ...q(p(1, 0, 0), p(1, 1, 0), p(1, 1, 1), p(1, 0, 1)), ...q(p(0, 0, 0), p(0, 0, 1), p(0, 1, 1), p(0, 1, 0)),
    ...q(p(0, 0, 1), p(1, 0, 1), p(1, 1, 1), p(0, 1, 1)), ...q(p(0, 0, 0), p(0, 1, 0), p(1, 1, 0), p(1, 0, 0)),
    ...q(p(0, 1, 0), p(0, 1, 1), p(1, 1, 1), p(1, 1, 0)), ...q(p(0, 0, 0), p(1, 0, 0), p(1, 0, 1), p(0, 0, 1)),
  ];
}
const mexer = (t, g, k) => { const c = Math.cos(g), s = Math.sin(g), r = []; for (let i = 0; i < t.length; i += 3) r.push(k * (c * t[i] + s * t[i + 2]), k * t[i + 1], k * (c * t[i + 2] - s * t[i])); return r; };
// sala 8 x 5 vista por dentro (faces invertidas), com divisória de 12 cm em x = 5 e porta de 1 m
const inverter = t => { const r = []; for (let i = 0; i < t.length; i += 9) r.push(...t.slice(i, i + 3), ...t.slice(i + 6, i + 9), ...t.slice(i + 3, i + 6)); return r; };
const casa = (e = .12) => [...inverter(caixa(0, 0, 0, 8, 2.7, 5)), ...caixa(5, 0, 0, e, 2.7, 2), ...caixa(5, 0, 3, e, 2.7, 2), ...caixa(5, 2.1, 2, e, .6, 1)];
const op = { piso: 0, teto: 2.7, metro: 1 };

test('mede a divisória dos dois lados da porta', () => {
  const { duplas, simples } = acharParedes(casa(), op);
  assert.equal(duplas.length, 2);
  for (const d of duplas) { assert.ok(Math.abs(d.espessura - .12) < 1e-6); assert.ok(Math.abs(d.comprimento - 2) < .15); assert.ok(Math.abs(d.meio[0] - 5.06) < 1e-6); }
  assert.equal(simples.length, 4); // as externas só foram vistas por dentro: sem espessura
});
test('funciona com a casa girada e em outra unidade', () => {
  const { duplas } = acharParedes(mexer(casa(.2), .6, 3.7), { piso: 0, teto: 2.7 * 3.7, metro: 3.7 });
  assert.equal(duplas.length, 2);
  for (const d of duplas) assert.ok(Math.abs(d.espessura / 3.7 - .2) < 1e-3);
});
test('móvel e corredor estreito não viram parede', () => {
  const movel = acharParedes([...inverter(caixa(0, 0, 0, 4, 2.7, 4)), ...caixa(1, 0, 1, .4, 1.9, 1.5)], op);
  assert.equal(movel.duplas.length, 0);
  assert.equal(acharParedes(inverter(caixa(0, 0, 0, .5, 2.7, 4)), op).duplas.length, 0);
});
test('modelo sem parede não quebra', () => {
  assert.deepEqual(acharParedes([], op), { duplas: [], simples: [] });
  assert.deepEqual(acharParedes(caixa(0, 0, 0, 5, .1, 5), op), { duplas: [], simples: [] });
});
