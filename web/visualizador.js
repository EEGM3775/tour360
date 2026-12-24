import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { DRACOLoader } from 'three/addons/loaders/DRACOLoader.js';
import { MeshoptDecoder } from 'three/addons/libs/meshopt_decoder.module.js';
import { MeshBVH, acceleratedRaycast } from 'three-mesh-bvh';
import { api, el, avisar } from './comum.js';
import { acharParedes } from './paredes.js';

THREE.Mesh.prototype.raycast = acceleratedRaycast;
const $ = id => document.getElementById(id);
const V = (...a) => new THREE.Vector3(...a);
const id = new URLSearchParams(location.search).get('id');
const FOV = 75;
const noApp = navigator.userAgent.includes('Tour360App');          // aberto dentro do aplicativo Android
const leve = noApp || matchMedia('(pointer: coarse)').matches; // celular tem pouca memória de vídeo

let espaco, corpo, splat = null;          // corpo = malha ou splat
let caixa, piso = 0, teto = 0, tamanho = 1, olho = 1; // no mundo, em unidades do modelo
let pontos = [], atual = null, modo = null, voo = null;
let ferramenta = null, medidas = [], rascunho = [];
let yaw = 0, pitch = 0;
let paredes = null; // calculadas na primeira vez que a maquete ou a planta aparece

// ---------- cena ----------
const render = new THREE.WebGLRenderer({ antialias: true });
render.setPixelRatio(Math.min(devicePixelRatio, 2));
render.localClippingEnabled = true;
$('tela').append(render.domElement);
const cena = new THREE.Scene(); cena.background = new THREE.Color('#1b2129');
const mundo = new THREE.Group(); cena.add(mundo);          // referencial do modelo -> Y para cima
const guias = new THREE.Group(); cena.add(guias);          // linhas de medição
const discos = new THREE.Group(); cena.add(discos);        // pontos de captura no piso
const lajes = new THREE.Group(); cena.add(lajes);          // miolo das paredes, visto de cima
const persp = new THREE.PerspectiveCamera(FOV, 1, .01, 1000);
const orto = new THREE.OrthographicCamera(-1, 1, 1, -1, .01, 1000);
let cam = persp;
const orbita = new OrbitControls(persp, render.domElement); orbita.enableDamping = true; orbita.maxPolarAngle = Math.PI * .49;
const mapa = new OrbitControls(orto, render.domElement);
mapa.enableRotate = false; mapa.screenSpacePanning = true;
mapa.mouseButtons.LEFT = THREE.MOUSE.PAN; mapa.touches.ONE = THREE.TOUCH.PAN;
orbita.enabled = mapa.enabled = false;
const corte = new THREE.Plane(V(0, -1, 0), 0);
const raio = new THREE.Raycaster(); raio.firstHitOnly = true;

// ---------- panoramas projetados na malha (a transição "andando" do Matterport) ----------
const pano = {
  uniforms: {
    A: { value: null }, B: { value: null }, rA: { value: new THREE.Matrix3() }, rB: { value: new THREE.Matrix3() },
    pA: { value: V() }, pB: { value: V() }, t: { value: 0 },
  },
  vertexShader: 'varying vec3 w;void main(){vec4 p=modelMatrix*vec4(position,1.);w=p.xyz;gl_Position=projectionMatrix*viewMatrix*p;}',
  fragmentShader: `uniform sampler2D A,B;uniform mat3 rA,rB;uniform vec3 pA,pB;uniform float t;varying vec3 w;
    // câmera do OpenSfM: x direita, y baixo, z frente
    vec3 olhar(sampler2D s,mat3 r,vec3 p){vec3 d=normalize(r*(w-p));
      return texture2D(s,vec2(atan(d.x,d.z)/6.28318531+.5,.5-asin(clamp(d.y,-1.,1.))/3.14159265)).rgb;}
    void main(){vec3 c=olhar(A,rA,pA);if(t>0.)c=mix(c,olhar(B,rB,pB),t);gl_FragColor=vec4(c,1.);
      #include <colorspace_fragment>
    }`,
};
const matPano = new THREE.ShaderMaterial({ ...pano, side: THREE.DoubleSide });
const ceu = new THREE.Mesh(new THREE.SphereGeometry(1, 64, 32), new THREE.ShaderMaterial({ ...pano, side: THREE.BackSide, depthWrite: false, depthTest: false }));
ceu.material.uniforms = matPano.uniforms; ceu.renderOrder = -1; ceu.frustumCulled = false; ceu.visible = false; cena.add(ceu);

const cachePano = new Map();
function textura(p) {
  if (!cachePano.has(p)) {
    cachePano.set(p, (async () => {
      const r = await fetch(`/arquivos/${id}/${p.foto}`); if (!r.ok) throw new Error('foto ausente');
      const max = Math.min(render.capabilities.maxTextureSize, leve ? 4096 : 8192);
      let img = await createImageBitmap(await r.blob(), { imageOrientation: 'flipY' });
      if (img.width > max) img = await createImageBitmap(img, { resizeWidth: max, resizeHeight: Math.round(img.height * max / img.width) });
      const t = new THREE.Texture(img);
      Object.assign(t, { colorSpace: THREE.SRGBColorSpace, generateMipmaps: false, minFilter: THREE.LinearFilter, wrapS: THREE.RepeatWrapping, flipY: false, needsUpdate: true });
      return t;
    })());
    cachePano.get(p).catch(() => cachePano.delete(p));
  }
  const pronta = cachePano.get(p); cachePano.delete(p); cachePano.set(p, pronta); // mais recente no fim
  for (const [k, v] of cachePano) {
    if (cachePano.size <= (leve ? 5 : 8)) break;
    if (k === atual || k === p || k === voo?.para) continue;
    cachePano.delete(k); v.then(t => { t.dispose(); t.image.close?.(); }, () => {});
  }
  return pronta;
}
function porPano(letra, p, t) {
  const u = matPano.uniforms;
  u[letra].value = t; u['p' + letra].value.copy(p.mundo); u['r' + letra].value.copy(p.giro);
}
const tem360 = () => espaco.tipo === '360' && pontos.some(p => p.foto);

// ---------- carga ----------
async function carregarMalha(url) {
  const draco = new DRACOLoader().setDecoderPath('/libs/three/examples/jsm/libs/draco/gltf/');
  const gltf = await new GLTFLoader().setDRACOLoader(draco).setMeshoptDecoder(MeshoptDecoder).loadAsync(url, e => e.total && ($('etapa').textContent = `Carregando o modelo ${Math.round(100 * e.loaded / e.total)}%`));
  draco.dispose(); let luz = false;
  gltf.scene.traverse(o => {
    if (!o.isMesh) return;
    o.geometry.boundsTree = new MeshBVH(o.geometry);
    const trocar = m => {
      // fotogrametria já traz a luz na textura; o lado de trás some e abre a maquete como no Matterport
      const base = { map: m.map, color: m.color, vertexColors: m.vertexColors, side: THREE.FrontSide, clippingPlanes: [corte], transparent: m.transparent, opacity: m.opacity };
      if (m.map || m.vertexColors) return new THREE.MeshBasicMaterial(base);
      luz = true; return new THREE.MeshLambertMaterial(base);
    };
    o.material = Array.isArray(o.material) ? o.material.map(trocar) : trocar(o.material);
    o.userData.baked = o.material;
  });
  if (luz) { cena.add(new THREE.HemisphereLight('#ffffff', '#8a8378', 2.4)); const d = new THREE.DirectionalLight('#fff', 1.2); d.position.set(1, 3, 2); cena.add(d); }
  return gltf.scene;
}
async function carregarSplat(url) {
  const { SparkRenderer, SplatMesh, SplatEdit, SplatEditSdf, SplatEditSdfType, SplatEditRgbaBlendMode } = await import('@sparkjsdev/spark');
  cena.add(new SparkRenderer({ renderer: render }));
  const m = new SplatMesh({ url }); await m.initialized;
  // corte dos splats: tudo acima do plano fica transparente
  splat = new SplatEditSdf({ type: SplatEditSdfType.PLANE, opacity: 0 });
  splat.rotation.x = Math.PI / 2;
  const e = new SplatEdit({ rgbaBlendMode: SplatEditRgbaBlendMode.MULTIPLY, sdfs: [splat] }); e.add(splat); cena.add(e);
  return m;
}

function amostras(max = 60000) { // posições no mundo, para medir o espaço ignorando ruído
  const r = [], v = V();
  corpo.updateWorldMatrix(true, true);
  if (corpo.forEachSplat) {
    const salto = Math.max(1, Math.floor((corpo.splats ?? corpo.packedSplats).getNumSplats() / max));
    corpo.forEachSplat((i, c, _s, _q, o) => { if (i % salto === 0 && o > .3) r.push(v.copy(c).applyMatrix4(corpo.matrixWorld).clone()); });
  } else {
    let n = 0; corpo.traverse(o => { if (o.isMesh) n += o.geometry.attributes.position.count; });
    const salto = Math.max(1, Math.floor(n / max));
    corpo.traverse(o => { if (o.isMesh) { const p = o.geometry.attributes.position; for (let i = 0; i < p.count; i += salto) r.push(v.fromBufferAttribute(p, i).applyMatrix4(o.matrixWorld).clone()); } });
  }
  return r;
}
function medirEspaco() {
  mundo.quaternion.fromArray(espaco.rotacao); mundo.updateMatrixWorld(true);
  const a = amostras(); if (!a.length) throw new Error('O modelo está vazio.');
  const q = (k, f) => { const s = a.map(p => p[k]).sort((x, y) => x - y); return s[Math.min(s.length - 1, Math.floor(f * s.length))]; };
  const lim = f => [V(q('x', f), q('y', f), q('z', f)), V(q('x', 1 - f), q('y', 1 - f), q('z', 1 - f))];
  caixa = new THREE.Box3(...lim(.004)); piso = lim(.02)[0].y;
  const d = caixa.getSize(V()); tamanho = Math.max(d.x, d.z, d.y * .5); 
  const mRot = new THREE.Matrix4().makeRotationFromQuaternion(mundo.quaternion).transpose();
  pontos = espaco.pontos.map(p => {
    const w = V(...p.pos).applyMatrix4(mundo.matrixWorld);
    const cam3 = new THREE.Matrix4().setFromMatrix3(new THREE.Matrix3().set(...p.matriz)).multiply(mRot);
    const frente = V(cam3.elements[2], cam3.elements[6], cam3.elements[10]); // linha z = para onde a câmera olha
    return { ...p, mundo: w, giro: new THREE.Matrix3().setFromMatrix4(cam3), frente };
  });
  if (pontos.length && !corpo.forEachSplat) { // o piso é o que está logo abaixo das câmeras
    const alt = pontos.map(p => baixo(p.mundo)).filter(h => h !== null).sort((x, y) => x - y);
    if (alt.length) piso = alt[Math.floor(alt.length * .4)];
  }
  teto = caixa.max.y; // o topo da caixa tem ruído; o teto de verdade é o que está logo acima das câmeras
  if (pontos.length && !corpo.forEachSplat) {
    const alt = pontos.map(p => tocar(p.mundo, V(0, 1, 0))?.point.y).filter(h => h !== undefined).sort((x, y) => x - y);
    if (alt.length >= pontos.length / 2) teto = Math.min(teto, alt[alt.length >> 1]);
  }
  const alturas = pontos.map(p => p.mundo.y - piso).sort((x, y) => x - y);
  olho = alturas.length ? alturas[alturas.length >> 1] : espaco.tipo === 'importado' && espaco.escala ? 1.5 / espaco.escala : Math.max(.01, (caixa.max.y - piso) * .58);
  persp.near = tamanho / 3000; persp.far = tamanho * 60; persp.updateProjectionMatrix();
  orbita.minDistance = tamanho * .05; orbita.maxDistance = tamanho * 8;
}
function baixo(p) { const h = tocar(p, V(0, -1, 0)); return h ? h.point.y : null; }
function tocar(origem, dir, max = Infinity) {
  raio.set(origem, dir); raio.near = 0; raio.far = max;
  return raio.intersectObject(corpo, true)[0] ?? null;
}
function desenharDiscos() {
  discos.clear();
  const r = olho * .11, g = new THREE.RingGeometry(r * .68, r, 40).rotateX(-Math.PI / 2), alvo = new THREE.CircleGeometry(r * 1.5, 20).rotateX(-Math.PI / 2);
  for (const p of pontos) {
    const m = new THREE.Mesh(g, new THREE.MeshBasicMaterial({ color: '#fff', transparent: true, opacity: .8, depthTest: true, side: THREE.DoubleSide }));
    m.position.set(p.mundo.x, piso + olho * .015, p.mundo.z); m.userData.ponto = p;
    const inv = new THREE.Mesh(alvo, new THREE.MeshBasicMaterial({ visible: false, side: THREE.DoubleSide })); inv.userData.ponto = p; m.add(inv);
    p.disco = m; discos.add(m);
  }
}

// ---------- paredes ----------
function triangulos() {
  let n = 0; const v = V(), malhas = []; corpo.updateWorldMatrix(true, true);
  corpo.traverse(o => { if (o.isMesh) { malhas.push(o); n += (o.geometry.index ?? o.geometry.attributes.position).count; } });
  const t = new Float32Array(n * 3); let k = 0;
  for (const o of malhas) { const p = o.geometry.attributes.position, ix = o.geometry.index; for (let i = 0; i < (ix ?? p).count; i++, k += 3) v.fromBufferAttribute(p, ix ? ix.getX(i) : i).applyMatrix4(o.matrixWorld).toArray(t, k); }
  return t;
}
function desenharParedes() {
  const liga = $('paredes').checked && modo !== 'dentro' && !corpo.forEachSplat;
  if (liga && !paredes) {
    paredes = acharParedes(triangulos(), { piso, teto, metro: espaco.escala ? 1 / espaco.escala : olho / 1.5 });
    lajes.traverse(o => { o.geometry?.dispose(); o.material?.dispose(); }); lajes.clear();
    for (const [lista, cor, soPlanta] of [[paredes.simples, '#8d99a8', true], [paredes.duplas, '#f1f3f5', false]]) {
      if (!lista.length) continue;
      const g = new THREE.BufferGeometry().setFromPoints(lista.flatMap(({ cantos: [a, b, c, d] }) => [a, b, c, a, c, d].map(([x, z]) => V(x, 0, z))));
      const m = new THREE.Mesh(g, new THREE.MeshBasicMaterial({ color: cor, side: THREE.DoubleSide })); m.userData.soPlanta = soPlanta; lajes.add(m);
    }
    lajes.traverse(o => { o.raycast = () => {}; }); // não atrapalha cliques
  }
  lajes.visible = liga;
  lajes.children.forEach(o => { o.visible = modo === 'planta' || !o.userData.soPlanta; o.material.depthTest = modo !== 'planta'; o.renderOrder = modo === 'planta' ? 2 : 0; });
  const d = paredes?.duplas.length;
  $('paredesinfo').textContent = !liga ? '' : !d ? 'Nenhuma parede foi vista dos dois lados.' : !espaco.escala ? 'Defina a escala em Medir para ver em cm.' : modo === 'casa' ? 'As medidas aparecem na Planta.' : '';
  $('paredesinfo').hidden = !$('paredesinfo').textContent;
  rotulos();
}

// ---------- modos ----------
function material(projetado) {
  if (corpo.forEachSplat) return;
  corpo.traverse(o => { if (o.isMesh) o.material = projetado ? matPano : o.userData.baked; });
}
function aplicarCorte() {
  const f = modo === 'dentro' ? 1 : +$('altura').value;
  // sem corte pedido, some só a casca do teto, que visto de cima deixa riscos; com outro andar acima, nada some
  const casca = modo !== 'dentro' && !corpo.forEachSplat && caixa.max.y - teto < (teto - piso) * .2 ? piso + (teto - piso) * .95 : 1e9;
  const y = f >= 1 ? casca : Math.min(casca, piso + (caixa.max.y - piso) * f);
  corte.constant = y;
  if (splat) splat.position.y = Math.min(y, caixa.max.y + tamanho * 50);
  lajes.position.y = Math.min(y, teto);
}
async function mudarModo(novo, { ponto, voar = true } = {}) {
  if (novo === modo && !ponto) return;
  const antes = modo; modo = novo;
  document.querySelectorAll('[data-modo]').forEach(b => b.setAttribute('aria-pressed', b.dataset.modo === novo));
  orbita.enabled = novo === 'casa'; mapa.enabled = novo === 'planta';
  $('corte').hidden = novo === 'dentro';
  aplicarCorte(); desenharParedes();
  const centro = caixa.getCenter(V());
  if (novo === 'dentro') {
    cam = persp;
    const p = ponto ?? atual ?? pontoInicial();
    if (p) return irPara(p, voar);
    ceu.visible = false; material(false);
    const pos = V(centro.x, piso + olho, centro.z);
    return voarPara(pos, { yaw, pitch: 0 }, voar && antes ? 900 : 0);
  }
  ceu.visible = false; material(false); voo = null;
  if (novo === 'planta') {
    cam = orto; const d = caixa.getSize(V()), asp = innerWidth / innerHeight, folga = 1.25;
    const h = Math.max(d.z, d.x / asp) * folga / 2;
    Object.assign(orto, { left: -h * asp, right: h * asp, top: h, bottom: -h, zoom: 1, near: .01, far: tamanho * 12 }); orto.userData.h = h; orto.updateProjectionMatrix();
    orto.up.set(0, 0, -1); orto.position.set(centro.x, piso + tamanho * 6, centro.z); mapa.target.set(centro.x, piso, centro.z); mapa.update();
  } else {
    const de = cam === persp && antes ? persp.position.clone() : null; cam = persp; persp.fov = 45; persp.updateProjectionMatrix();
    const dir = V(-.55, .95, .8).normalize(), dist = caixa.getSize(V()).length() * 1.5 * Math.max(1, 1 / persp.aspect);
    const ate = centro.clone().addScaledVector(dir, dist);
    orbita.target.copy(centro); 
    if (de && voar) { orbita.enabled = false; voo = { tipo: 'orbita', de, ate, centro, t0: performance.now(), dur: 1100 }; }
    else { persp.position.copy(ate); orbita.update(); }
  }
}
function pontoInicial() {
  if (!pontos.length) return null;
  const c = pontos.reduce((s, p) => s.add(p.mundo), V()).divideScalar(pontos.length);
  return pontos.reduce((a, b) => a.mundo.distanceTo(c) <= b.mundo.distanceTo(c) ? a : b);
}
const suave = t => t * t * (3 - 2 * t);
let pedido = 0;
async function irPara(p, animar = true) {
  const meu = ++pedido, proj = tem360() && p.foto;
  let tex = null;
  if (proj) try { tex = await textura(p); } catch { avisar('Não encontrei a foto deste ponto.'); }
  if (meu !== pedido || modo !== 'dentro') return;
  const de = atual; persp.fov = FOV; persp.updateProjectionMatrix(); cam = persp;
  if (tex) {
    material(true); ceu.visible = true;
    if (de && de !== p && animar && de.foto && ceu.visible && matPano.uniforms.A.value) { porPano('B', p, tex); matPano.uniforms.t.value = 0; }
    else { porPano('A', p, tex); matPano.uniforms.t.value = 0; }
  } else { material(false); ceu.visible = false; }
  if (!de) { yaw = Math.atan2(-p.frente.x, -p.frente.z); pitch = 0; }
  const fim = () => {
    atual = p; if (tex) { porPano('A', p, tex); matPano.uniforms.t.value = 0; }
    pontos.filter(o => o !== p && o.foto && tem360()).sort((a, b) => a.mundo.distanceTo(p.mundo) - b.mundo.distanceTo(p.mundo)).slice(0, 3).forEach(o => textura(o).catch(() => {}));
    if (painel === 'mais') abrirPainel('mais');
  };
  const dist = persp.position.distanceTo(p.mundo);
  voarPara(p.mundo, { yaw, pitch }, animar ? Math.min(1600, 500 + 900 * dist / tamanho * 3) : 0, fim, p);
}
function voarPara(pos, giro, dur, fim, para) {
  if (!dur) { persp.position.copy(pos); yaw = giro.yaw; pitch = giro.pitch; voo = null; fim?.(); return; }
  voo = { tipo: 'dentro', de: persp.position.clone(), ate: pos.clone(), t0: performance.now(), dur, fim, para };
}
function vizinho(dir, alvo) { // próximo ponto na direção pedida, sem atravessar parede quando dá
  const aqui = persp.position; let melhor = null, nota = Infinity;
  for (const p of pontos) {
    if (p === atual) continue;
    const d = p.mundo.clone().sub(aqui); d.y = 0; const dist = d.length(); if (dist < 1e-6) continue;
    const cos = d.normalize().dot(dir); if (cos < .5) continue;
    let n = alvo ? Math.hypot(p.mundo.x - alvo.x, p.mundo.z - alvo.z) + dist * (1 - cos) : dist * (2.2 - cos * 1.2);
    const parede = !corpo.forEachSplat && tocar(aqui, p.mundo.clone().sub(aqui).normalize(), aqui.distanceTo(p.mundo) * .97);
    if (parede) n += tamanho;
    if (n < nota) { nota = n; melhor = p; }
  }
  if (alvo && melhor && atual && Math.hypot(atual.mundo.x - alvo.x, atual.mundo.z - alvo.z) < nota * .5) return null;
  return melhor;
}
const direcao = (extra = 0) => V(-Math.sin(yaw + extra), 0, -Math.cos(yaw + extra));

// ---------- ponteiro e teclado ----------
const rato = new THREE.Vector2(); let arrasto = null; const dedos = new Map(); let pinca = 0;
function mirar(e) { const r = render.domElement.getBoundingClientRect(); rato.set((e.clientX - r.left) / r.width * 2 - 1, 1 - (e.clientY - r.top) / r.height * 2); raio.setFromCamera(rato, cam); raio.near = 0; raio.far = Infinity; }
function acerto(e) {
  let h = tocarTela(e);
  if (!h && splat) for (const [x, y] of [[5, 0], [-5, 0], [0, 5], [0, -5]]) if ((h = tocarTela({ clientX: e.clientX + x, clientY: e.clientY + y }))) break; // splats têm vãos
  return h;
}
function tocarTela(e) { // respeita o corte e o lado invisível das paredes
  mirar(e); const so = raio.firstHitOnly; raio.firstHitOnly = modo === 'dentro';
  const h = raio.intersectObject(corpo, true).find(i => i.point.y <= corte.constant); raio.firstHitOnly = so; return h ?? null;
}
const disco = e => { mirar(e); const h = raio.intersectObject(discos, true)[0]; return h?.object.userData.ponto ?? null; };
const dom = render.domElement;
dom.addEventListener('pointerdown', e => {
  dedos.set(e.pointerId, e); arrasto = { x: e.clientX, y: e.clientY, yaw, pitch, moveu: dedos.size > 1 };
  if (modo === 'dentro') dom.setPointerCapture(e.pointerId);
});
dom.addEventListener('pointermove', e => {
  if (dedos.has(e.pointerId)) dedos.set(e.pointerId, e);
  if (arrasto) {
    const dx = e.clientX - arrasto.x, dy = e.clientY - arrasto.y; if (Math.hypot(dx, dy) > 5) arrasto.moveu = true;
    if (modo === 'dentro' && dedos.size === 1) { const k = persp.fov / innerHeight * Math.PI / 180; yaw = arrasto.yaw + dx * k; pitch = THREE.MathUtils.clamp(arrasto.pitch + dy * k, -1.5, 1.5); }
    if (modo === 'dentro' && dedos.size === 2) { const [a, b] = [...dedos.values()], d = Math.hypot(a.clientX - b.clientX, a.clientY - b.clientY); if (pinca) zoom(pinca / d); pinca = d; }
  } else if (!ferramenta) {
    const p = disco(e); dom.style.cursor = p ? 'pointer' : ''; for (const d of discos.children) d.material.color.set(d.userData.ponto === p ? '#ff8a3d' : '#ffffff');
  }
});
const solta = e => { dedos.delete(e.pointerId); pinca = 0; if (!dedos.size) { const a = arrasto; arrasto = null; return a; } };
dom.addEventListener('pointercancel', solta);
dom.addEventListener('pointerup', e => { const a = solta(e); if (a && !a.moveu && e.button === 0) clicar(e); });
function zoom(f) { persp.fov = THREE.MathUtils.clamp(persp.fov * f, 25, 95); persp.updateProjectionMatrix(); }
dom.addEventListener('wheel', e => { if (modo === 'dentro') { e.preventDefault(); zoom(Math.exp(e.deltaY * .0008)); } }, { passive: false });
function clicar(e) {
  if (ferramenta) { const h = acerto(e); return h ? marcar(h.point) : avisar('Clique sobre uma superfície do modelo.'); }
  if (voo) return;
  const p = disco(e); if (p) return modo === 'dentro' ? irPara(p) : mudarModo('dentro', { ponto: p });
  const h = acerto(e); if (!h) return;
  if (pontos.length) {
    if (modo !== 'dentro') return mudarModo('dentro', { ponto: pontos.reduce((a, b) => a.mundo.distanceTo(h.point) <= b.mundo.distanceTo(h.point) ? a : b) });
    const d = h.point.clone().sub(persp.position).setY(0).normalize(), v = vizinho(d, h.point); if (v) irPara(v);
  } else { // modelo importado: anda até onde clicou
    const pos = V(h.point.x, piso + olho, h.point.z);
    if (modo === 'dentro') { const d = pos.clone().sub(persp.position), l = d.length(); if (h.point.y > piso + olho * .5) d.setLength(Math.max(0, l - olho * .5)); voarPara(persp.position.clone().add(d), { yaw, pitch }, 700); }
    else { mudarModo('dentro', { voar: false }); persp.position.copy(pos); }
  }
}
const teclas = new Set();
addEventListener('keydown', e => {
  if (e.target.matches('input,textarea,select') || e.ctrlKey || e.metaKey || e.altKey) return;
  if (e.key === 'Escape') return abrirPainel(null);
  const k = e.key.toLowerCase(), giro = { arrowup: 0, w: 0, arrowdown: Math.PI, s: Math.PI, a: Math.PI / 2, d: -Math.PI / 2 };
  if (modo !== 'dentro') return;
  if (k === 'arrowleft' || k === 'arrowright') { teclas.add(k); e.preventDefault(); }
  else if (k in giro) { e.preventDefault(); if (!pontos.length) teclas.add(k); else if (!voo) { const p = vizinho(direcao(giro[k])); if (p) irPara(p); } }
});
addEventListener('keyup', e => teclas.delete(e.key.toLowerCase())); addEventListener('blur', () => teclas.clear());

// ---------- medir e anotar ----------
const local = p => mundo.worldToLocal(p.clone()), noMundo = a => V(...a).applyMatrix4(mundo.matrixWorld);
const num = (v, c = 2) => v.toLocaleString('pt-BR', { minimumFractionDigits: c, maximumFractionDigits: c });
const comprimento = u => espaco.escala ? `${num(u * espaco.escala)} m` : `${num(u)} un.`;
const superficie = u => espaco.escala ? `${num(u * espaco.escala ** 2)} m²` : `${num(u)} un.²`;
function areaDe(ps) { const n = V(), a = V(); for (let i = 1; i < ps.length - 1; i++) n.add(a.crossVectors(ps[i].clone().sub(ps[0]), ps[i + 1].clone().sub(ps[0]))); return n.length() / 2; }
function marcar(p) {
  if (ferramenta === 'nota') { ferramenta = null; return editarNota({ id: crypto.randomUUID?.() ?? String(Date.now() + Math.random()), titulo: '', texto: '', cor: '#e8590c', pos: local(p).toArray() }, true); }
  rascunho.push(p.clone());
  if (ferramenta === 'medir' && rascunho.length === 2) { medidas.push({ tipo: 'medir', ps: rascunho }); rascunho = []; }
  desenharMedidas(); abrirPainel(painel);
}
function desenharMedidas() {
  guias.traverse(o => { o.geometry?.dispose(); o.material?.dispose(); }); guias.clear();
  const linha = (ps, fecha, cor) => {
    const l = new THREE[fecha ? 'LineLoop' : 'Line'](new THREE.BufferGeometry().setFromPoints(ps), new THREE.LineBasicMaterial({ color: cor, depthTest: false })); l.renderOrder = 5; guias.add(l);
    for (const p of ps) { const m = new THREE.Points(new THREE.BufferGeometry().setFromPoints([p]), new THREE.PointsMaterial({ color: cor, size: 9, sizeAttenuation: false, depthTest: false })); m.renderOrder = 6; guias.add(m); }
  };
  for (const m of medidas) linha(m.ps, m.tipo === 'area', '#ffd43b');
  if (rascunho.length) linha(rascunho, false, '#ff8a3d');
  rotulos();
}
let etiquetas = [];
function rotulos() {
  $('rotulos').replaceChildren(); etiquetas = [];
  const por = (no, pos, medida) => { $('rotulos').append(no); etiquetas.push({ no, pos, medida }); };
  for (const m of medidas) {
    const meio = m.ps.reduce((s, p) => s.add(p), V()).divideScalar(m.ps.length);
    por(el('span', { className: 'cota' }, m.tipo === 'area' ? superficie(areaDe(m.ps)) : comprimento(m.ps[0].distanceTo(m.ps[1]))), meio, true);
  }
  if (modo === 'planta' && lajes.visible && espaco.escala) for (const p of paredes?.duplas ?? [])
    por(el('span', { className: 'cota' }, `${num(p.espessura * espaco.escala * 100, 0)} cm`), V(p.meio[0], piso, p.meio[1]), true);
  for (const n of espaco.notas) {
    const b = el('button', { className: 'pino', title: n.titulo, ariaLabel: `Nota: ${n.titulo}`, onclick: () => verNota(n) }); b.style.background = n.cor;
    por(b, noMundo(n.pos), false);
  }
}
function posicionarRotulos() {
  const v = V();
  for (const { no, pos, medida } of etiquetas) {
    v.copy(pos).project(cam); let ok = v.z < 1 && Math.abs(v.x) < 1.05 && Math.abs(v.y) < 1.05;
    if (ok && !medida && modo === 'dentro' && !voo && !corpo.forEachSplat) { // nota atrás da parede não aparece
      const d = pos.clone().sub(persp.position), l = d.length(); ok = !tocar(persp.position, d.normalize(), l * .94);
    }
    no.style.display = ok ? '' : 'none';
    if (ok) no.style.transform = `translate(${(v.x + 1) / 2 * innerWidth}px,${(1 - v.y) / 2 * innerHeight}px) translate(-50%,-50%)`;
  }
}

// ---------- painéis ----------
let painel = null;
const salvar = async campos => { try { espaco = { ...espaco, ...await api(`/api/espacos/${id}`, 'PATCH', campos) }; if (campos.escala) { paredes = null; desenharParedes(); } else rotulos(); return true; } catch (e) { avisar(e.message); return false; } };
function mostrar(...nos) { $('painel').replaceChildren(el('button', { className: 'fechar', ariaLabel: 'Fechar', onclick: () => abrirPainel(null) }, '×'), ...nos); $('painel').hidden = false; }
function abrirPainel(qual) {
  if (qual !== painel) rascunho = [];
  painel = qual; ferramenta = qual === 'medir' || qual === 'area' ? qual : null;
  dom.style.cursor = ferramenta ? 'crosshair' : '';
  document.querySelectorAll('[data-painel]').forEach(b => b.setAttribute('aria-pressed', b.dataset.painel === qual));
  desenharMedidas();
  if (!qual) { $('painel').hidden = true; return; }
  ({ medir: painelMedir, area: painelMedir, notas: painelNotas, mais: painelMais })[qual]();
}
function painelMedir() {
  const area = painel === 'area', minhas = medidas.filter(m => m.tipo === painel), ult = minhas.at(-1), nos = [el('h2', {}, area ? 'Medir área' : 'Medir distância')];
  nos.push(el('p', {}, area ? (rascunho.length ? `${rascunho.length} canto(s) marcado(s).` : 'Clique nos cantos da superfície e depois feche a área.') : (rascunho.length ? 'Agora clique no segundo ponto.' : 'Clique em dois pontos do modelo.')));
  if (area && rascunho.length > 2) nos.push(el('button', { className: 'cheio', onclick: () => { medidas.push({ tipo: 'area', ps: rascunho }); rascunho = []; abrirPainel('area'); } }, 'Fechar área'));
  if (ult) nos.push(el('p', { className: 'valor' }, area ? superficie(areaDe(ult.ps)) : comprimento(ult.ps[0].distanceTo(ult.ps[1]))));
  if (!espaco.escala) nos.push(el('p', { className: 'alerta' }, 'Este espaço ainda não tem escala: fotos sozinhas não dizem o tamanho real. Meça algo conhecido, como a largura de uma porta, e informe o valor.'));
  if (!area && ult) {
    const campo = el('input', { type: 'number', min: '0.01', step: '0.01', required: true, id: 'real', placeholder: 'ex.: 0,80' });
    nos.push(el('form', { className: 'linha', onsubmit: async e => { e.preventDefault(); if (await salvar({ escala: +campo.value / ult.ps[0].distanceTo(ult.ps[1]) })) { avisar('Escala definida.'); abrirPainel('medir'); } } },
      el('label', { htmlFor: 'real' }, 'Medida real desta linha (m)'), campo, el('button', {}, espaco.escala ? 'Corrigir escala' : 'Definir escala')));
  }
  if (medidas.length || rascunho.length) nos.push(el('button', { onclick: () => { medidas = []; rascunho = []; abrirPainel(painel); } }, 'Limpar medidas'));
  mostrar(...nos);
}
function painelNotas() {
  mostrar(el('h2', {}, 'Notas'), el('button', { className: 'cheio', onclick: () => { ferramenta = 'nota'; dom.style.cursor = 'crosshair'; avisar('Clique no lugar da nota.'); } }, 'Nova nota'),
    espaco.notas.length ? el('ul', { className: 'lista' }, ...espaco.notas.map(n => el('li', {}, el('button', { onclick: () => irNota(n) }, n.titulo)))) : el('p', {}, 'Nenhuma nota neste espaço.'));
}
function irNota(n) {
  const alvo = noMundo(n.pos);
  if (pontos.length) {
    const ve = p => corpo.forEachSplat || !tocar(p.mundo, alvo.clone().sub(p.mundo).normalize(), p.mundo.distanceTo(alvo) * .94);
    const ord = [...pontos].sort((a, b) => a.mundo.distanceTo(alvo) - b.mundo.distanceTo(alvo)), p = ord.find(ve) ?? ord[0], d = alvo.clone().sub(p.mundo);
    yaw = Math.atan2(-d.x, -d.z); pitch = Math.atan2(d.y, Math.hypot(d.x, d.z));
    if (modo === 'dentro') irPara(p); else mudarModo('dentro', { ponto: p });
  }
  verNota(n);
}
function verNota(n) {
  painel = 'notas'; ferramenta = null;
  mostrar(el('h2', {}, n.titulo), el('p', { className: 'texto' }, n.texto || 'Sem descrição.'), el('div', { className: 'linha' },
    el('button', { onclick: () => editarNota(n, false) }, 'Editar'),
    el('button', { onclick: async () => { if (confirm(`Apagar a nota "${n.titulo}"?`) && await salvar({ notas: espaco.notas.filter(o => o.id !== n.id) })) abrirPainel('notas'); } }, 'Apagar')));
}
function editarNota(n, nova) {
  dom.style.cursor = '';
  const t = el('input', { id: 'nt', required: true, maxLength: 120, value: n.titulo }), x = el('textarea', { id: 'nx', rows: 4, maxLength: 2000, value: n.texto }), c = el('input', { id: 'nc', type: 'color', value: n.cor });
  mostrar(el('h2', {}, nova ? 'Nova nota' : 'Editar nota'), el('form', { onsubmit: async e => {
    e.preventDefault(); const f = { ...n, titulo: t.value.trim(), texto: x.value, cor: c.value }; if (!f.titulo) return t.focus();
    if (await salvar({ notas: nova ? [...espaco.notas, f] : espaco.notas.map(o => o.id === n.id ? f : o) })) verNota(f);
  } }, el('label', { htmlFor: 'nt' }, 'Título'), t, el('label', { htmlFor: 'nx' }, 'Descrição'), x, el('label', { htmlFor: 'nc' }, 'Cor'), c, el('button', { className: 'cheio' }, 'Salvar nota')));
  t.focus();
}
function painelMais() {
  const nos = [el('h2', {}, 'Mais')];
  nos.push(el('button', { onclick: copiarLink }, 'Copiar link desta vista'));
  if (!noApp) nos.push(el('button', { onclick: () => { desenhar(); dom.toBlob(b => { const a = el('a', { href: URL.createObjectURL(b), download: `${espaco.nome}-${modo}.png` }); a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 5000); }); } }, 'Salvar imagem desta vista'));
  if (!noApp) nos.push(el('a', { className: 'botao', href: `/arquivos/${id}/${espaco.modelo.arquivo}`, download: `${espaco.nome}${espaco.modelo.arquivo.replace('modelo', '')}` }, 'Baixar modelo 3D'));
  if (!noApp) nos.push(el('button', { onclick: () => document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen() }, 'Tela cheia'));
  if (atual?.foto && espaco.tipo === 'fotos') nos.push(el('a', { className: 'botao', href: `/arquivos/${id}/${atual.foto}`, target: '_blank' }, 'Ver a foto deste ponto'));
  nos.push(el('h3', {}, 'Modelo torto ou deitado?'), el('div', { className: 'linha' }, ...[['Tombar', [1, 0, 0], 90], ['Virar de lado', [0, 0, 1], 90], ['Girar', [0, 1, 0], 15]].map(([nome, eixo, g]) => el('button', { onclick: () => girar(eixo, g) }, nome))));
  mostrar(...nos);
}
async function girar(eixo, graus) {
  const q = new THREE.Quaternion().setFromAxisAngle(V(...eixo), graus * Math.PI / 180).multiply(new THREE.Quaternion().fromArray(espaco.rotacao));
  if (!await salvar({ rotacao: q.toArray() })) return;
  medidas = []; atual = null; paredes = null; medirEspaco(); desenharDiscos(); const m = modo; modo = null; await mudarModo(m === 'dentro' ? 'casa' : m, { voar: false }); abrirPainel('mais');
}
async function copiarLink() {
  const h = new URLSearchParams({ modo }); if (modo === 'dentro') { if (atual) h.set('p', pontos.indexOf(atual)); h.set('y', yaw.toFixed(3)); h.set('v', pitch.toFixed(3)); }
  const url = `${location.origin}${location.pathname}?id=${id}#${h}`;
  try { await navigator.clipboard.writeText(url); avisar('Link copiado. Ele abre neste computador.'); } catch { prompt('Copie o link:', url); }
}

// ---------- quadro a quadro ----------
function desenhar() {
  if (modo === 'dentro') { persp.rotation.set(pitch, yaw, 0, 'YXZ'); ceu.position.copy(persp.position); ceu.scale.setScalar(persp.far * .5); }
  persp.updateMatrixWorld(); render.render(cena, cam);
}
let anterior = performance.now();
function quadro(agora) {
  const dt = Math.min(.05, (agora - anterior) / 1000); anterior = agora;
  if (teclas.has('arrowleft')) yaw += dt * 1.6; if (teclas.has('arrowright')) yaw -= dt * 1.6;
  if (modo === 'dentro' && !voo) for (const [ks, g] of [['w,arrowup', 0], ['s,arrowdown', Math.PI], ['a', Math.PI / 2], ['d', -Math.PI / 2]])
    if (ks.split(',').some(k => teclas.has(k))) persp.position.addScaledVector(direcao(g), dt * olho * 1.1);
  if (voo) {
    const v = voo, t = Math.min(1, (agora - v.t0) / v.dur), s = suave(t); persp.position.lerpVectors(v.de, v.ate, s);
    if (v.tipo === 'orbita') persp.lookAt(v.centro); else if (v.para?.foto && ceu.visible) matPano.uniforms.t.value = matPano.uniforms.B.value ? s : 0;
    if (t === 1) { voo = null; if (v.tipo === 'orbita') { orbita.enabled = modo === 'casa'; orbita.update(); } v.fim?.(); }
  } else if (modo === 'casa') orbita.update(); else if (modo === 'planta') mapa.update();
  for (const d of discos.children) d.visible = modo !== 'dentro' || d.userData.ponto !== atual;
  desenhar(); posicionarRotulos();
}
function redimensionar() {
  render.setSize(innerWidth, innerHeight); persp.aspect = innerWidth / innerHeight; persp.updateProjectionMatrix();
  const h = orto.userData.h; if (h) { orto.left = -h * persp.aspect; orto.right = h * persp.aspect; orto.updateProjectionMatrix(); }
}

// ---------- início ----------
addEventListener('resize', redimensionar);
$('altura').addEventListener('input', aplicarCorte);
$('paredes').addEventListener('change', desenharParedes);
document.querySelectorAll('[data-modo]').forEach(b => b.onclick = () => mudarModo(b.dataset.modo));
document.querySelectorAll('[data-painel]').forEach(b => b.onclick = () => abrirPainel(painel === b.dataset.painel ? null : b.dataset.painel));
try {
  espaco = await api(`/api/espacos/${id}`);
  document.title = `${espaco.nome} · Tour360`; $('nome').textContent = espaco.nome;
  if (!espaco.modelo) throw new Error('Este espaço ainda não tem modelo 3D.');
  const url = `/arquivos/${id}/${espaco.modelo.arquivo}`;
  corpo = espaco.modelo.formato === 'splat' ? await carregarSplat(url) : await carregarMalha(url);
  $('paredes').parentElement.hidden = !!corpo.forEachSplat; // splat não tem superfície para medir
  if (splat) $('altura').value = .85; // splat não tem "lado de trás": o corte é que tira o teto
  mundo.add(corpo); medirEspaco(); desenharDiscos(); redimensionar();
  const h = new URLSearchParams(location.hash.slice(1)), m = h.get('modo'), p = pontos[+(h.get('p') ?? NaN)];
  rotulos();
  if (m === 'dentro') { await mudarModo('dentro', { ponto: p, voar: false }); if (h.has('y')) { yaw = +h.get('y') || 0; pitch = +h.get('v') || 0; } }
  else await mudarModo(['casa', 'planta'].includes(m) ? m : 'casa', { voar: false });
  $('carregando').hidden = true; $('barra').hidden = false;
  render.setAnimationLoop(quadro);
  window.tour360 = { estado: () => ({ modo, voando: !!voo, ponto: pontos.indexOf(atual), pontos: pontos.length, piso, olho, tamanho, medidas: medidas.map(m => m.ps.map(p => p.toArray())), paredes: paredes?.duplas.map(p => p.espessura), yaw, pitch }), projetar: a => V(...a).project(cam).toArray(), pontos: () => pontos.map(p => p.mundo.toArray()) }; // usado nos testes
} catch (e) { console.error(e); $('carregando').replaceChildren(el('p', {}, e.message || 'Não consegui abrir o modelo.'), el('a', { href: '/', className: 'botao' }, 'Voltar aos espaços')); }
