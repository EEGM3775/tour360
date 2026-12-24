"""Lê as posições de câmera do OpenSfM/ODM e descobre para que lado é "cima"."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np


def matriz(rotvec) -> np.ndarray:
    """Eixo-ângulo -> matriz (mundo -> câmera, convenção do OpenSfM: x direita, y baixo, z frente)."""
    r = np.asarray(rotvec, float)
    t = np.linalg.norm(r)
    if t < 1e-12:
        return np.eye(3)
    x, y, z = r / t
    k = np.array([[0, -z, y], [z, 0, -x], [-y, x, 0]])
    return np.eye(3) + np.sin(t) * k + (1 - np.cos(t)) * k @ k


def quaternion_entre(a, b) -> list[float]:
    """Menor rotação que leva o vetor a até b, como [x, y, z, w]."""
    a, b = (np.asarray(v, float) / np.linalg.norm(v) for v in (a, b))
    w = 1 + a @ b
    if w < 1e-9:  # opostos: meia volta em torno de qualquer eixo perpendicular
        eixo = np.cross(a, [1, 0, 0] if abs(a[0]) < 0.9 else [0, 1, 0])
        q = np.append(eixo, 0)
    else:
        q = np.append(np.cross(a, b), w)
    return (q / np.linalg.norm(q)).tolist()


def direcao_cima(rotacoes: list[np.ndarray], tipo: str) -> np.ndarray:
    """O ODM supõe drone olhando para baixo e erra a vertical em interiores; aqui ela é refeita.

    360: a câmera fica de pé, então "cima" é a média do eixo -y.
    Fotos: quem segura o celular mira para cima e para baixo, mas o eixo x fica na horizontal;
    "cima" é a direção perpendicular a todos os eixos x.
    """
    y = np.array([r[1] for r in rotacoes])
    media = -y.mean(0)
    media = media / np.linalg.norm(media)
    if tipo == "360" or len(rotacoes) < 3:
        return media
    x = np.array([r[0] for r in rotacoes])
    _, s, vt = np.linalg.svd(x)
    if s[1] < 0.15 * s[0]:  # todas olham para o mesmo lado: a perpendicular é ambígua
        return media
    return vt[2] * (1 if vt[2] @ media >= 0 else -1)


def ler_reconstrucao(caminho: Path, tipo: str) -> dict:
    """Pontos de captura e rotação do espaço, a partir do reconstruction.json."""
    partes = json.loads(Path(caminho).read_text("utf-8"))
    if not partes:
        raise ValueError("O motor não conseguiu posicionar nenhuma foto.")
    shots = max(partes, key=lambda p: len(p["shots"]))["shots"]
    pontos, rotacoes = [], []
    for nome in sorted(shots):
        r = matriz(shots[nome]["rotation"])
        rotacoes.append(r)
        centro = -r.T @ np.asarray(shots[nome]["translation"], float)
        pontos.append({"foto": nome, "pos": centro.round(5).tolist(), "matriz": r.round(6).ravel().tolist()})
    cima = direcao_cima(rotacoes, tipo)
    return {"pontos": pontos if tipo == "360" else rarear(pontos), "cima": cima.tolist()}


def rarear(pontos: list[dict]) -> list[dict]:
    """Fotos comuns vêm às dezenas quase no mesmo lugar; mantém pontos com espaço entre si."""
    if not pontos:
        return []
    pos = np.array([p["pos"] for p in pontos])
    minimo = 0.07 * np.linalg.norm(pos.max(0) - pos.min(0))
    escolhidos: list[int] = []
    for i in range(len(pos)):
        if all(np.linalg.norm(pos[i] - pos[j]) >= minimo for j in escolhidos):
            escolhidos.append(i)
    return [pontos[i] for i in escolhidos]


# ---------- alinhamento fino pela malha ----------
def ler_faces(obj) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Normais, áreas e centros das faces triangulares de um OBJ aberto em modo binário."""
    v, f = [], []
    for linha in obj:
        if linha.startswith(b"v "):
            v.append(linha.split()[1:4])
        elif linha.startswith(b"f "):
            f.append([p.split(b"/", 1)[0] for p in linha.split()[1:4]])
    if not f:
        raise ValueError("OBJ sem faces")
    t = np.array(v, float)[np.array(f, int) - 1]
    n = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
    area = np.linalg.norm(n, axis=1)
    ok = area > 0
    return n[ok] / area[ok, None], area[ok], t[ok].mean(1)


def alinhar(normais: np.ndarray, areas: np.ndarray, cima) -> list[float]:
    """Refina a vertical com piso e teto e gira a planta para as paredes ficarem retas na tela."""
    cima = np.asarray(cima, float) / np.linalg.norm(cima)
    for abertura in (15, 8, 4):
        c = normais @ cima
        perto = np.abs(c) > np.cos(np.radians(abertura))
        if areas[perto].sum() < 0.05 * areas.sum():
            break
        s = ((normais[perto] * np.sign(c[perto])[:, None]) * areas[perto, None]).sum(0)
        cima = s / np.linalg.norm(s)
    q = np.array(quaternion_entre(cima, [0, 1, 0]))
    n = normais + 2 * np.cross(q[:3], np.cross(np.broadcast_to(q[:3], normais.shape), normais) + q[3] * normais)
    parede = np.abs(n[:, 1]) < 0.2
    # paredes a 90 graus se somam quando o ângulo é multiplicado por 4
    ang = np.arctan2(n[parede, 0], n[parede, 2])
    soma = (areas[parede] * np.exp(4j * ang)).sum()
    if not parede.any() or abs(soma) < 0.1 * areas[parede].sum():
        return q.tolist()
    g = -np.angle(soma) / 4 / 2
    y = np.array([0, np.sin(g), 0, np.cos(g)])
    r = np.append(y[3] * q[:3] + q[3] * y[:3] + np.cross(y[:3], q[:3]), y[3] * q[3] - y[:3] @ q[:3])
    return (r / np.linalg.norm(r)).tolist()
