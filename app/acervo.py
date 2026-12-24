"""Espaços em disco: uma pasta por espaço, com um espaco.json legível. Sem banco de dados."""

from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import threading
from datetime import datetime, timezone
from pathlib import Path

ID_VALIDO = re.compile(r"^[a-z0-9]{10}$")


class NaoEncontrado(Exception):
    pass


class Acervo:
    def __init__(self, raiz: Path):
        self.raiz = Path(raiz)
        self.raiz.mkdir(parents=True, exist_ok=True)
        self._trava = threading.RLock()

    def pasta(self, id_: str) -> Path:
        if not ID_VALIDO.match(id_) or not (self.raiz / id_ / "espaco.json").is_file():
            raise NaoEncontrado(id_)
        return self.raiz / id_

    def criar(self, nome: str) -> dict:
        id_ = secrets.token_hex(5)
        (self.raiz / id_ / "capturas").mkdir(parents=True)
        dados = {
            "id": id_,
            "nome": nome,
            "criado": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "estado": "vazio",  # vazio | processando | pronto | erro
            "progresso": 0,
            "mensagem": "",
            "tipo": None,  # fotos | 360 | importado
            "modelo": None,  # {"arquivo", "formato": "malha" | "splat"}
            "rotacao": [0, 0, 0, 1],  # quaternion modelo -> mundo (Y para cima)
            "escala": None,  # metros por unidade do modelo; None = ainda sem escala
            "pontos": [],
            "notas": [],
            "tarefa": None,
        }
        self._gravar(id_, dados)
        return dados

    def ler(self, id_: str) -> dict:
        with self._trava:
            return json.loads((self.pasta(id_) / "espaco.json").read_text("utf-8"))

    def listar(self) -> list[dict]:
        ids = [p.parent.name for p in self.raiz.glob("*/espaco.json")]
        return sorted((self.ler(i) for i in ids if ID_VALIDO.match(i)), key=lambda e: e["criado"], reverse=True)

    def mudar(self, id_: str, **campos) -> dict:
        with self._trava:
            dados = self.ler(id_)
            dados.update(campos)
            self._gravar(id_, dados)
            return dados

    def apagar(self, id_: str) -> None:
        with self._trava:
            shutil.rmtree(self.pasta(id_))

    def _gravar(self, id_: str, dados: dict) -> None:
        with self._trava:
            alvo = self.raiz / id_ / "espaco.json"
            tmp = alvo.with_suffix(".tmp")
            tmp.write_text(json.dumps(dados, ensure_ascii=False, indent=1), "utf-8")
            os.replace(tmp, alvo)


def nome_seguro(nome: str) -> str:
    """Só o nome do arquivo, sem caminho nem caracteres que confundam o motor."""
    base = nome.replace("\\", "/").rsplit("/", 1)[-1]
    base = re.sub(r"[^A-Za-z0-9._-]+", "_", base).lstrip("._")
    return base[-120:] or "arquivo"
