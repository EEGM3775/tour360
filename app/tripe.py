"""Tira o tripé dos panoramas.

O piso escondido num ponto foi fotografado pelos pontos vizinhos. Com a posição de cada câmera e a altura do
piso, cada pixel de baixo da câmera é buscado na foto de quem o enxergou: é o piso real, não um piso inventado.
Só o que nenhum vizinho viu é completado a partir da borda.
"""

from __future__ import annotations

import logging
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np

from . import limites

log = logging.getLogger("tour360.tripe")


def ler(caminho: Path) -> np.ndarray:
    img = cv2.imdecode(np.fromfile(caminho, np.uint8), cv2.IMREAD_COLOR)  # aceita acento no caminho
    if img is None:
        raise ValueError(f"imagem ilegível: {caminho.name}")
    return img


def _linhas(h: int, graus: float) -> int:
    return int(np.ceil(h * graus / 180))


# ---------- antes do 3D ----------
def esconder(img: np.ndarray, graus: float = limites.TRIPE_MASCARA_GRAUS) -> tuple[np.ndarray, np.ndarray]:
    """Cópia para o motor com a parte de baixo desfocada, e a máscara que manda ignorá-la.

    A máscara vale para posicionar câmeras e gerar pontos. A textura do motor ignora máscara, mas
    prefere a foto com mais detalhe; desfocada, a região perde para a dos vizinhos.
    """
    h, w = img.shape[:2]
    n = _linhas(h, graus)
    mascara = np.full((h, w), 255, np.uint8)
    mascara[h - n:] = 0
    saida = img.copy()
    borda = cv2.blur(img[h - n - 4 : h - n].mean(0, keepdims=True).astype(np.float32), (w // 12 | 1, 1), borderType=cv2.BORDER_REPLICATE)
    media = borda.mean(1, keepdims=True)
    peso = np.linspace(0, 1, n, dtype=np.float32)[:, None, None]
    saida[h - n:] = np.clip(borda * (1 - peso) + media * peso, 0, 255).astype(np.uint8)
    return saida, mascara


# ---------- depois do 3D ----------
class _Camera:
    def __init__(self, ponto: dict, giro: np.ndarray, caminho: Path):
        self.pos = giro @ np.asarray(ponto["pos"], float)
        self.m = np.asarray(ponto["matriz"], float).reshape(3, 3) @ giro.T  # mundo (Y para cima) -> câmera
        self.caminho, self.piso = caminho, 0.0

    def raios(self, w: int, h: int, n: int) -> np.ndarray:
        """Direções no mundo das n últimas linhas do panorama."""
        lon = ((np.arange(w) + 0.5) / w - 0.5) * 2 * np.pi
        lat = ((np.arange(h - n, h) + 0.5) / h - 0.5) * np.pi  # positivo = para baixo
        d = np.empty((n, w, 3), np.float32)
        d[..., 0] = np.cos(lat)[:, None] * np.sin(lon)
        d[..., 1] = np.sin(lat)[:, None]
        d[..., 2] = np.cos(lat)[:, None] * np.cos(lon)
        return d @ self.m.astype(np.float32)

    def onde(self, p: np.ndarray, w: int, h: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Coluna, linha e ângulo a partir de baixo em que esta câmera vê cada ponto."""
        v = (p - self.pos.astype(np.float32)) @ self.m.T.astype(np.float32)
        seno = np.clip(v[..., 1] / np.linalg.norm(v, axis=-1), -1, 1)
        u = (np.arctan2(v[..., 0], v[..., 2]) / (2 * np.pi) + 0.5) * w - 0.5
        lat = np.arcsin(seno)
        return u, (lat / np.pi + 0.5) * h - 0.5, 90 - np.degrees(lat)


def _no_piso(cam: _Camera, w: int, h: int, n: int) -> np.ndarray:
    d = cam.raios(w, h, n)
    t = (cam.piso - cam.pos[1]) / np.minimum(d[..., 1], -0.05)
    return cam.pos.astype(np.float32) + d * t[..., None].astype(np.float32)


def _amostrar(cam: _Camera, img: np.ndarray, p: np.ndarray, cone: float) -> tuple[np.ndarray, np.ndarray]:
    h, w = img.shape[:2]
    u, v, ang = cam.onde(p, w, h)
    cor = cv2.remap(img, u.astype(np.float32), v.astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_WRAP)
    return cor, (ang > cone) & (ang < limites.TRIPE_RASANTE_GRAUS)


def _alturas_do_piso(cams: list[_Camera], centros: np.ndarray, areas: np.ndarray) -> None:
    """Altura do piso sob cada câmera, pelas faces que olham para cima perto dela."""
    abaixo = []
    for c in cams:
        dist = np.hypot(centros[:, 0] - c.pos[0], centros[:, 2] - c.pos[2])
        alt = c.pos[1] - centros[:, 1]
        abaixo.append((dist, alt))
    def mediana(v, a):
        o = np.argsort(v)
        return float(v[o][np.searchsorted(np.cumsum(a[o]), a.sum() / 2)])
    perto = [(d < np.percentile(d, 5)) & (a > 0) for d, a in abaixo]
    tipica = float(np.median([mediana(a[k], areas[k]) for (_, a), k in zip(abaixo, perto) if k.any()]))
    for c, (d, a) in zip(cams, abaixo):
        k = (d < 0.45 * tipica) & (np.abs(a - tipica) < 0.3 * tipica)
        c.piso = c.pos[1] - (mediana(a[k], areas[k]) if k.sum() >= 5 else tipica)


def _vizinhos(cams: list[_Camera], i: int) -> list[int]:
    alt = cams[i].pos[1] - cams[i].piso
    d = [np.hypot(*(c.pos - cams[i].pos)[[0, 2]]) for c in cams]
    return [j for j in np.argsort(d) if j != i and 0.2 * alt < d[j] < 3 * alt][: limites.TRIPE_VIZINHOS]


def _comparar(cams, i, viz, pequenas, n, cone, anel):
    """Em baixa resolução: o piso visto por cada vizinho, já com a cor igualada, e a nota de cada um."""
    h, w = pequenas[i].shape[:2]
    p, meu = _no_piso(cams[i], w, h, n), pequenas[i][h - n:].astype(np.float32)
    ang = (np.arange(n)[::-1] + 0.5) * 180 / h
    no_anel = ((ang > anel[0]) & (ang < anel[1]))[:, None]
    cores, validos, ganhos, notas = [], [], [], []
    for j in viz:
        cor, ok = _amostrar(cams[j], pequenas[j], p, cone)
        k = ok & no_anel
        if k.sum() < 0.15 * no_anel.sum() * w:
            continue
        cor = cor.astype(np.float32)
        g = np.clip(np.median(meu[k], 0) / np.maximum(np.median(cor[k], 0), 1), 0.6, 1.6)
        cor *= g
        cores.append(cor); validos.append(ok); ganhos.append((j, g))
        notas.append(float(np.abs(cor[k] - meu[k]).mean()))
    return meu, cores, validos, ganhos, notas


def _mediana(cores, validos) -> np.ndarray:
    pilha = np.where(np.stack(validos)[..., None], np.stack(cores), np.nan)
    with np.errstate(all="ignore"):
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)  # pixel que ninguém viu
            return np.nanmedian(pilha, 0)


def medir_tripe(cams: list[_Camera], viz: list[list[int]], pequenas: list[np.ndarray]) -> float:
    """Até que ângulo, a partir de baixo, a foto difere do piso que os vizinhos veem, na maioria dos pontos."""
    h = pequenas[0].shape[0]
    n = _linhas(h, 45)
    perfis = []
    for i, vs in enumerate(viz):
        meu, cores, validos, _, _ = _comparar(cams, i, vs, pequenas, n, 24, (34, 44))
        if len(cores) < 2:
            continue
        ref = _mediana(cores, validos)
        dif = np.abs(cv2.blur(meu, (5, 3)) - cv2.blur(ref, (5, 3))).max(2)
        ang = (np.arange(n)[::-1] + 0.5) * 180 / h
        fora = dif[ang > 34]
        corte = max(18.0, 3 * float(np.nanmedian(fora)) if np.isfinite(fora).any() else 18.0)
        visto = np.isfinite(dif)
        perfis.append(np.where(visto.mean(1) > 0.3, (dif > corte).sum(1) / np.maximum(visto.sum(1), 1), np.nan))
    if len(perfis) < 3:
        return 0.0
    f = np.nanmedian(np.array(perfis), 0)[::-1]  # do centro para fora
    ang = (np.arange(n) + 0.5) * 180 / h
    log.debug("perfil do tripé: %s", dict(zip(ang[::8].round(1), np.round(f[::8], 3))))
    # móvel perto da câmera também difere, mas só em alguns pontos; a referência é o anel mais limpo
    limpo = float(np.nanmin(np.convolve(np.nan_to_num(f, nan=1), np.ones(9) / 9, 'same')[(ang > 8) & (ang < 40)]))
    marca = f > 2 * limpo + 0.015
    raio = 0.0
    for a, m in zip(ang, marca):
        if a - max(raio, 6) > 3:
            break
        if m:
            raio = float(a)
    return 0.0 if raio < 2 else min(raio + 2, limites.TRIPE_MAX_GRAUS)


def limpar(pasta: Path, pontos: list[dict], rotacao: list[float], malha: tuple[np.ndarray, np.ndarray, np.ndarray]) -> dict | None:
    """Grava os panoramas sem tripé em limpas/ e aponta os pontos para eles. None = não havia tripé."""
    normais, areas, centros = malha
    x, y, z, w = rotacao
    giro = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])
    uteis = [p for p in pontos if p["foto"]]
    if len(uteis) < 3:
        return None
    cams = [_Camera(p, giro, pasta / p["foto"]) for p in uteis]
    deitada = normais @ giro.T[:, 1] > 0.85
    if deitada.sum() < 20:
        return None
    _alturas_do_piso(cams, centros[deitada] @ giro.T, areas[deitada])
    viz = [_vizinhos(cams, i) for i in range(len(cams))]
    pequenas = [cv2.resize(ler(c.caminho), (1440, 720), interpolation=cv2.INTER_AREA) for c in cams]
    raio = medir_tripe(cams, viz, pequenas)
    if not raio:
        return None
    inteira = lru_cache(maxsize=limites.TRIPE_VIZINHOS + 2)(lambda i: ler(cams[i].caminho))
    destino = pasta / "limpas"
    destino.mkdir(exist_ok=True)
    sem_fonte = []
    for i, cam in enumerate(cams):
        nova, falta = _refazer(cams, i, viz[i], pequenas, inteira, raio)
        sem_fonte.append(falta)
        nome = f"{Path(uteis[i]['foto']).name.replace('.', '_')}.jpg"
        cv2.imencode(".jpg", nova, [cv2.IMWRITE_JPEG_QUALITY, 93])[1].tofile(destino / nome)
        uteis[i]["foto"] = f"limpas/{nome}"
    return {"graus": round(raio, 1), "sem_fonte": round(float(np.mean(sem_fonte)), 3)}


def _refazer(cams, i, viz, pequenas, inteira, raio) -> tuple[np.ndarray, float]:
    img = inteira(i).copy()
    h, w = img.shape[:2]
    pluma = 2.0
    hp, wp = pequenas[i].shape[:2]
    np_ = _linhas(hp, raio + 10)
    _, cores, validos, ganhos, notas = _comparar(cams, i, viz, pequenas, np_, raio + 1, (raio + 1, raio + 9))
    n = _linhas(h, raio + pluma)
    novo = np.zeros((n, w, 3), np.float32)
    achou = np.zeros((n, w), bool)
    if cores:
        ref = _mediana(cores, validos)
        melhor = np.full((n, w), np.inf, np.float32)
        p = _no_piso(cams[i], w, h, n)
        for cor, ok, (j, g), nota in zip(cores, validos, ganhos, notas):
            # quem discorda dos outros ali provavelmente tem um móvel na frente
            desvio = np.nan_to_num(np.abs(cor - ref).mean(2), nan=0) if len(cores) > 2 else np.zeros(ok.shape, np.float32)
            custo = cv2.blur(desvio.astype(np.float32), (31, 9)) + nota
            custo = cv2.resize(custo, (w, _linhas(h, raio + 10)), interpolation=cv2.INTER_LINEAR)[-n:]
            grande, visto = _amostrar(cams[j], inteira(j), p, raio + 1)
            troca = visto & (custo < melhor)
            novo[troca] = grande[troca] * g
            melhor[troca] = custo[troca]
            achou |= visto
    ang = (np.arange(n)[::-1] + 0.5) * 180 / h
    dentro = (ang < raio)[:, None]
    falta = float((~achou & dentro).sum() / max(1, dentro.sum() * w))
    novo = np.clip(novo, 0, 255).astype(np.uint8)
    if falta:
        novo = _completar(img[h - n:], novo, achou, ang, raio)
    peso = np.clip((raio + pluma - ang) / pluma, 0, 1).astype(np.float32)[:, None, None]
    if not falta:
        peso = peso * np.ones((n, w, 1), np.float32)
    else:  # fora do raio a própria foto é boa; não precisa do vizinho
        peso = np.where((achou | dentro)[..., None], peso, 0)
    img[h - n:] = (novo * peso + img[h - n:] * (1 - peso)).round().astype(np.uint8)
    return img, falta


def _completar(original, novo, achou, ang, raio) -> np.ndarray:
    """Vista de cima da região, onde completar pela borda faz sentido; no panorama ela aparece esticada."""
    n, w = achou.shape
    lado = 512
    escala = lado / 2 / np.tan(np.radians(ang[0]))
    gy, gx = np.mgrid[0:lado, 0:lado].astype(np.float32) - lado / 2 + 0.5
    a = np.degrees(np.arctan(np.hypot(gx, gy) / escala))
    linha = np.interp(a, ang[::-1], np.arange(n)[::-1]).astype(np.float32)
    coluna = ((np.arctan2(gx, gy) / (2 * np.pi) + 0.5) * w - 0.5).astype(np.float32)
    base = np.where((achou | (ang >= raio)[:, None])[..., None], np.where(achou[..., None], novo, original), 0).astype(np.uint8)
    bom = (achou | (ang >= raio)[:, None]).astype(np.uint8) * 255
    topo = cv2.remap(base, coluna, linha, cv2.INTER_LINEAR, borderMode=cv2.BORDER_WRAP)
    buraco = (cv2.remap(bom, coluna, linha, cv2.INTER_NEAREST, borderMode=cv2.BORDER_WRAP) < 128).astype(np.uint8)
    topo = cv2.inpaint(topo, cv2.dilate(buraco, np.ones((5, 5), np.uint8)), 5, cv2.INPAINT_TELEA)
    lon = ((np.arange(w) + 0.5) / w - 0.5) * 2 * np.pi
    r = escala * np.tan(np.radians(ang))[:, None]
    volta = cv2.remap(topo, (r * np.sin(lon) + lado / 2 - 0.5).astype(np.float32), (r * np.cos(lon) + lado / 2 - 0.5).astype(np.float32),
                      cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    return np.where(achou[..., None], novo, volta)
