import { api, avisar, el, enviar } from './comum.js';
const lista = document.getElementById('espacos'), enviando = new Map(), opcoes = new Map();
let espacos = [], assinatura = '';
const ESTADO = { vazio: 'Sem modelo', processando: 'Processando', pronto: 'Pronto', erro: 'Parou' };
const tentar = async f => { try { await f(); } catch (e) { avisar(e.message); } await atualizar(true); };

async function atualizar(forcar) {
  try { espacos = await api('/api/espacos'); } catch (e) { return avisar(e.message); }
  const a = JSON.stringify([espacos, [...enviando]]); if (a === assinatura && !forcar) return; assinatura = a;
  if (!forcar && lista.contains(document.activeElement) && document.activeElement.matches('select')) return; // não fecha um menu aberto
  lista.replaceChildren(...(espacos.length ? espacos.map(cartao) : [el('p', { className: 'sem-espacos' }, 'Crie um espaço, envie as fotos ou o vídeo do ambiente e processe. Já tem um modelo pronto de outro aplicativo? Importe direto.')]));
}
const escolher = (accept, multiple, f) => { const i = el('input', { type: 'file', accept, multiple }); i.onchange = () => i.files.length && f([...i.files]); i.click(); };
async function subir(e, rota, campo, arquivos) {
  enviando.set(e.id, 0);
  await tentar(async () => {
    try { // em lotes, para centenas de fotos não virarem um único envio gigante
      const total = arquivos.reduce((s, a) => s + a.size, 0) || 1; let feito = 0;
      for (let i = 0; i < arquivos.length; i += 20) {
        const lote = arquivos.slice(i, i + 20), peso = lote.reduce((s, a) => s + a.size, 0);
        await enviar(`/api/espacos/${e.id}/${rota}`, campo, lote, p => { enviando.set(e.id, (feito + p * peso) / total); const b = document.getElementById(`b-${e.id}`); if (b) b.value = enviando.get(e.id); });
        feito += peso;
      }
    } finally { enviando.delete(e.id); }
  });
}
function cartao(e) {
  const op = opcoes.get(e.id) ?? { tipo: e.tipo === 'fotos' ? 'fotos' : '360', qualidade: 'normal' }; opcoes.set(e.id, op);
  const sel = (rot, k, itens) => { const s = el('select', { id: `${k}-${e.id}`, onchange: () => { op[k] = s.value; } }, ...itens.map(([v, t]) => el('option', { value: v, selected: v === op[k] }, t))); return el('div', { className: 'campo' }, el('label', { htmlFor: s.id }, rot), s); };
  const c = el('article', { className: `cartao ${e.estado}` });
  c.append(el('header', {}, el('h2', {}, e.nome), el('span', { className: `selo ${e.estado}` }, ESTADO[e.estado])));
  if (e.estado === 'processando' || enviando.has(e.id)) {
    const env = enviando.has(e.id);
    c.append(el('p', {}, env ? 'Enviando arquivos' : `${e.mensagem} · ${e.progresso}%`), el('progress', { id: `b-${e.id}`, max: env ? 1 : 100, value: env ? enviando.get(e.id) : e.progresso }));
    if (!env) c.append(el('div', { className: 'acoes' }, el('button', { onclick: () => confirm('Cancelar o processamento?') && tentar(() => api(`/api/espacos/${e.id}/cancelar`, 'POST')) }, 'Cancelar')));
    return c;
  }
  if (e.estado === 'erro') c.append(el('p', { className: 'alerta' }, e.mensagem, ' ', el('a', { href: `/api/espacos/${e.id}/registro`, target: '_blank' }, 'Abrir registro')));
  if (e.modelo) c.append(el('a', { className: 'botao cheio', href: `espaco.html?id=${e.id}` }, 'Abrir espaço'));
  c.append(el('p', {}, e.capturas ? `${e.capturas} arquivo(s) de captura` : 'Nenhuma captura enviada'));
  c.append(el('div', { className: 'acoes' },
    el('button', { onclick: () => escolher('.jpg,.jpeg,.png,.tif,.tiff,.mp4,.mov,.m4v,.mkv,.webm', true, a => subir(e, 'capturas', 'arquivos', a)) }, 'Enviar fotos ou vídeo'),
    el('button', { onclick: () => (!e.modelo || confirm('Isto substitui o modelo atual e apaga as notas. Continuar?')) && escolher('.glb,.ply,.spz,.splat,.ksplat,.sog', false, a => subir(e, 'modelo', 'arquivo', a)) }, 'Importar modelo pronto')));
  if (e.capturas) c.append(el('div', { className: 'processar' }, sel('Captura', 'tipo', [['360', 'Câmera 360°'], ['fotos', 'Celular ou câmera comum']]), sel('Qualidade', 'qualidade', [['rapida', 'Rápida'], ['normal', 'Normal'], ['alta', 'Alta (demora mais)']]),
    el('button', { className: e.modelo ? '' : 'cheio', onclick: () => (!e.modelo || confirm('Processar de novo substitui o modelo atual e apaga as notas. Continuar?')) && tentar(() => api(`/api/espacos/${e.id}/processar`, 'POST', op)) }, e.modelo ? 'Processar de novo' : 'Processar em 3D')));
  c.append(el('div', { className: 'acoes discretas' },
    e.capturas ? el('button', { onclick: () => confirm('Remover todas as fotos e vídeos deste espaço?') && tentar(() => api(`/api/espacos/${e.id}/capturas`, 'DELETE')) }, 'Remover capturas') : null,
    el('button', { onclick: () => confirm(`Apagar o espaço "${e.nome}" com fotos, modelo e notas?`) && tentar(() => api(`/api/espacos/${e.id}`, 'DELETE')) }, 'Apagar espaço')));
  return c;
}
async function verMotor() {
  const s = document.getElementById('motor');
  try { const m = await api('/api/motor'); s.textContent = m.ligado ? `Motor 3D ligado (ODM ${m.versao ?? ''})` : 'Motor 3D desligado'; s.className = `selo ${m.ligado ? 'pronto' : 'erro'}`; } catch { s.textContent = 'Sem conexão'; s.className = 'selo erro'; }
}
document.getElementById('novo').onsubmit = e => { e.preventDefault(); const n = document.getElementById('nome'); tentar(async () => { await api('/api/espacos', 'POST', { nome: n.value }); n.value = ''; }); };
// ---------- celular ----------
const janela = document.getElementById('celular'), botaoCelular = document.getElementById('conectar'); let relogioCodigo;
async function verCodigo() {
  try {
    const a = await api('/api/acesso');
    document.getElementById('codigo').textContent = a.rede ? `${a.codigo.slice(0, 3)} ${a.codigo.slice(3)}` : '—';
    document.getElementById('validade').textContent = a.rede ? `Vale por mais ${Math.max(1, Math.ceil(a.segundos / 60))} min e serve para um celular.` : 'O acesso pela rede está desligado. Inicie com: python -m app';
    document.getElementById('aparelhos').textContent = a.aparelhos.length ? `Conectados: ${a.aparelhos.join(', ')}` : 'Nenhum celular conectado ainda.';
    document.getElementById('esquecer').hidden = !a.aparelhos.length;
  } catch (e) { avisar(e.message); }
}
botaoCelular.onclick = () => { verCodigo(); janela.showModal(); relogioCodigo = setInterval(verCodigo, 3000); };
janela.onclose = () => clearInterval(relogioCodigo);
document.getElementById('esquecer').onclick = async () => { if (confirm('Desconectar todos os celulares? Eles vão precisar de um código novo.')) { try { await api('/api/acesso', 'DELETE'); } catch (e) { avisar(e.message); } verCodigo(); } };
if (!['localhost', '127.0.0.1'].includes(location.hostname)) botaoCelular.hidden = true; // o próprio celular não pareia outro
atualizar(true); verMotor(); setInterval(atualizar, 3000); setInterval(verMotor, 15000);
