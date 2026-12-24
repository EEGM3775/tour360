"""Acesso pela rede Wi-Fi. O computador entra sem senha por localhost; o celular entra por outra porta, pareado."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import threading
import time
from pathlib import Path

from . import limites

COOKIE = "tour360"


class Acesso:
    def __init__(self, arquivo: Path):
        self.arquivo = arquivo
        self._trava = threading.Lock()
        self._codigo, self._vence, self._erros = "", 0.0, 0
        self._bloqueado_ate = 0.0

    def codigo(self) -> dict:
        """Código de 6 dígitos mostrado na tela do computador."""
        with self._trava:
            agora = time.monotonic()
            if not self._codigo or agora >= self._vence:
                self._codigo = f"{secrets.randbelow(10**6):06d}"
                self._vence, self._erros = agora + limites.VALIDADE_CODIGO_S, 0
            return {"codigo": self._codigo, "segundos": round(self._vence - agora)}

    def parear(self, codigo: str, aparelho: str) -> str | None:
        """Troca o código por uma chave do aparelho. Errar várias vezes invalida o código e trava por um tempo."""
        with self._trava:
            agora = time.monotonic()
            if agora < self._bloqueado_ate or not self._codigo or agora >= self._vence:
                return None
            if not hmac.compare_digest(self._codigo.encode(), codigo.encode()):
                self._erros += 1
                if self._erros >= limites.TENTATIVAS_CODIGO:
                    self._codigo, self._bloqueado_ate = "", agora + limites.BLOQUEIO_CODIGO_S
                return None
            self._codigo = ""
            chave = secrets.token_urlsafe(32)
            self._gravar([*self._ler(), {"nome": aparelho, "resumo": _resumo(chave)}])
            return chave

    def valido(self, chave: str | None) -> bool:
        if not chave:
            return False
        r = _resumo(chave)
        return any(hmac.compare_digest(a["resumo"], r) for a in self._ler())

    def aparelhos(self) -> list[str]:
        return [a["nome"] for a in self._ler()]

    def esquecer(self) -> None:
        with self._trava:
            self._gravar([])

    def _ler(self) -> list[dict]:
        return json.loads(self.arquivo.read_text("utf-8")) if self.arquivo.is_file() else []

    def _gravar(self, lista: list[dict]) -> None:
        tmp = self.arquivo.with_suffix(".tmp")
        tmp.write_text(json.dumps(lista, ensure_ascii=False), "utf-8")
        os.replace(tmp, self.arquivo)


def _resumo(chave: str) -> str:
    return hashlib.sha256(chave.encode()).hexdigest()
