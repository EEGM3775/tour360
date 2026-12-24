export function el(tag, props = {}, ...filhos) { const n = Object.assign(document.createElement(tag), props); n.append(...filhos.filter(f => f != null)); return n; }
export async function api(url, metodo = 'GET', corpo) {
  let r;
  try { r = await fetch(url, { method: metodo, headers: corpo ? { 'content-type': 'application/json' } : {}, body: corpo && JSON.stringify(corpo) }); }
  catch { throw new Error('O aplicativo não respondeu. Ele ainda está aberto?'); }
  if (!r.ok) { const d = (await r.json().catch(() => ({}))).detail; throw new Error(typeof d === 'string' ? d : 'Confira os dados informados.'); }
  return r.status === 204 ? null : r.json();
}
export function enviar(url, campo, arquivos, progresso) { // fetch não informa o andamento do envio
  return new Promise((ok, erro) => {
    const f = new FormData(); for (const a of arquivos) f.append(campo, a);
    const x = new XMLHttpRequest(); x.open('POST', url); x.responseType = 'json';
    x.upload.onprogress = e => e.lengthComputable && progresso(e.loaded / e.total);
    x.onload = () => x.status < 300 ? ok(x.response) : erro(new Error(typeof x.response?.detail === 'string' ? x.response.detail : 'O envio falhou.'));
    x.onerror = () => erro(new Error('O envio foi interrompido.')); x.send(f);
  });
}
let relogio;
export function avisar(texto) { const a = document.getElementById('aviso'); a.textContent = texto; a.hidden = false; clearTimeout(relogio); relogio = setTimeout(() => { a.hidden = true; }, 4500); }
