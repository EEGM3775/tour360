"""API do Tour360. Feito para rodar no computador da pessoa: sem login, só em localhost."""

from __future__ import annotations

import math
import os
import shutil
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, StringConstraints

from . import limites
from .acervo import Acervo, NaoEncontrado, nome_seguro
from .acesso import COOKIE, Acesso
from .motor import Motor

RAIZ = Path(__file__).resolve().parent.parent
Texto = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Numero = Annotated[float, Field(allow_inf_nan=False)]
Vetor = Annotated[list[Numero], Field(min_length=3, max_length=3)]


class NovoEspaco(BaseModel):
    nome: Texto


class Nota(BaseModel):
    id: Annotated[str, StringConstraints(max_length=40)]
    titulo: Texto
    texto: Annotated[str, StringConstraints(max_length=2000)] = ""
    cor: Annotated[str, StringConstraints(pattern=r"^#[0-9a-fA-F]{6}$")] = "#e8590c"
    pos: Vetor


class Mudanca(BaseModel):
    nome: Texto | None = None
    escala: Annotated[float, Field(gt=0, lt=1e6)] | None = None
    rotacao: Annotated[list[Numero], Field(min_length=4, max_length=4)] | None = None
    notas: Annotated[list[Nota], Field(max_length=limites.MAX_NOTAS)] | None = None


class Pedido(BaseModel):
    tipo: Literal["fotos", "360"]
    qualidade: Literal["rapida", "normal", "alta"] = "normal"


class Pareamento(BaseModel):
    codigo: Annotated[str, StringConstraints(pattern=r"^\d{6}$")]
    aparelho: Texto = "Celular"


def criar_app(dados: Path | None = None, motor_url: str | None = None, intervalo: float | None = None,
              porta_rede: int | None = None) -> FastAPI:
    acervo = Acervo(dados or Path(os.environ.get("TOUR360_DADOS", RAIZ / "dados")))
    motor = Motor(acervo, motor_url or os.environ.get("TOUR360_MOTOR", "http://localhost:3000"),
                  intervalo or limites.INTERVALO_CONSULTA_S)

    acesso = Acesso(acervo.raiz / "aparelhos.json")

    @asynccontextmanager
    async def vida(_app):
        motor.retomar()
        yield

    app = FastAPI(title="Tour360", lifespan=vida)
    app.state.acervo, app.state.motor = acervo, motor

    def pela_rede(req: Request) -> bool:
        # porta em que a conexão realmente chegou, não o que o cliente diz no cabeçalho Host
        return porta_rede is not None and (req.scope.get("server") or (None, None))[1] == porta_rede

    @app.middleware("http")
    async def so_pareados(req: Request, seguir):
        if pela_rede(req) and req.url.path not in ("/api/ola", "/api/parear"):
            _, _, chave = req.headers.get("authorization", "").partition("Bearer ")
            if req.url.path.startswith("/api/acesso") or not acesso.valido(chave or req.cookies.get(COOKIE)):
                return JSONResponse({"detail": "Celular não pareado."}, 401)
        return await seguir(req)

    @app.middleware("http")
    async def mesma_origem(req: Request, seguir):
        # sem login, então nenhuma outra página aberta no navegador pode mexer nos espaços
        origem = req.headers.get("origin")
        if req.method not in ("GET", "HEAD") and origem and urlsplit(origem).netloc != req.headers.get("host"):
            return JSONResponse({"detail": "Origem não permitida."}, 403)
        return await seguir(req)

    @app.exception_handler(NaoEncontrado)
    async def nao_encontrado(_req, _exc):
        return JSONResponse({"detail": "Espaço não encontrado."}, 404)

    def livre(id_: str) -> dict:
        espaco = acervo.ler(id_)
        if espaco["estado"] == "processando" or motor.ocupado(id_):
            raise HTTPException(409, "Este espaço está sendo processado.")
        return espaco

    def resumo(e: dict) -> dict:
        capturas = [p for p in (acervo.pasta(e["id"]) / "capturas").iterdir() if not p.name.startswith(".")]
        return {**e, "capturas": len(capturas)}

    @app.get("/api/ola")
    def ola():
        """O aplicativo do celular procura este endereço na rede para achar o computador."""
        return {"app": "tour360", "versao": 1}

    @app.post("/api/parear")
    def parear(p: Pareamento):
        chave = acesso.parear(p.codigo, p.aparelho)
        if chave is None:
            raise HTTPException(403, "Código errado ou vencido. Confira o código na tela do computador.")
        return {"chave": chave}

    @app.get("/api/acesso")
    def ver_acesso():
        return {**acesso.codigo(), "aparelhos": acesso.aparelhos(), "rede": porta_rede is not None}

    @app.delete("/api/acesso", status_code=204)
    def esquecer():
        acesso.esquecer()

    @app.get("/api/motor")
    def estado_motor():
        info = motor.info()
        return {"ligado": info is not None, "versao": (info or {}).get("engineVersion")}

    @app.get("/api/espacos")
    def listar():
        return [{k: v for k, v in resumo(e).items() if k not in ("pontos", "notas")} for e in acervo.listar()]

    @app.post("/api/espacos", status_code=201)
    def criar(novo: NovoEspaco):
        return resumo(acervo.criar(novo.nome))

    @app.get("/api/espacos/{id_}")
    def ler(id_: str):
        return resumo(acervo.ler(id_))

    @app.patch("/api/espacos/{id_}")
    def mudar(id_: str, m: Mudanca):
        campos = m.model_dump(exclude_unset=True)
        for obrigatorio in ("nome", "rotacao", "notas"):
            if campos.get(obrigatorio, 0) is None:
                raise HTTPException(422, f"{obrigatorio} não pode ser nulo.")
        if "rotacao" in campos:
            n = math.hypot(*campos["rotacao"])
            if n < 1e-6:
                raise HTTPException(422, "Rotação inválida.")
            campos["rotacao"] = [v / n for v in campos["rotacao"]]
        return resumo(acervo.mudar(id_, **campos))

    @app.delete("/api/espacos/{id_}", status_code=204)
    def apagar(id_: str):
        if acervo.ler(id_)["estado"] == "processando":
            motor.cancelar(id_)
        acervo.apagar(id_)

    def guardar(arq: UploadFile, destino: Path) -> None:
        tmp = destino.with_name(f".{destino.name}.parcial")
        total = 0
        try:
            with tmp.open("wb") as f:
                while bloco := arq.file.read(limites.MB):
                    total += len(bloco)
                    if total > limites.TAMANHO_MAX_ARQUIVO:
                        raise HTTPException(413, f"{destino.name} é grande demais.")
                    f.write(bloco)
            if not total:
                raise HTTPException(422, f"{destino.name} está vazio.")
            tmp.replace(destino)
        finally:
            tmp.unlink(missing_ok=True)

    @app.post("/api/espacos/{id_}/capturas")
    def enviar(id_: str, arquivos: list[UploadFile]):
        livre(id_)
        pasta = acervo.pasta(id_) / "capturas"
        aceitos = limites.FOTOS | limites.VIDEOS
        for a in arquivos:
            if Path(a.filename or "").suffix.lower() in (".insp", ".insv"):
                raise HTTPException(415, "Este arquivo da Insta360 ainda não foi costurado. Ligue a costura na câmera "
                                         "ou exporte como 360 (JPG ou MP4) no aplicativo da Insta360.")
            if Path(a.filename or "").suffix.lower() not in aceitos:
                raise HTTPException(415, f"Formato não aceito: {a.filename}. Use JPG, PNG, TIFF, MP4 ou MOV.")
        for a in arquivos:
            guardar(a, pasta / nome_seguro(a.filename))
        return resumo(acervo.ler(id_))

    @app.delete("/api/espacos/{id_}/capturas/{nome}", status_code=204)
    def apagar_captura(id_: str, nome: str):
        livre(id_)
        (acervo.pasta(id_) / "capturas" / nome_seguro(nome)).unlink(missing_ok=True)

    @app.delete("/api/espacos/{id_}/capturas")
    def limpar(id_: str):
        livre(id_)
        pasta = acervo.pasta(id_) / "capturas"
        shutil.rmtree(pasta)
        pasta.mkdir()
        return resumo(acervo.ler(id_))

    @app.post("/api/espacos/{id_}/modelo")
    def importar(id_: str, arquivo: UploadFile):
        """Modelo pronto, de Scaniverse, Polycam, RealityScan, Postshot, Brush..."""
        livre(id_)
        ext = Path(arquivo.filename or "").suffix.lower()
        if ext not in limites.MALHAS | limites.SPLATS:
            raise HTTPException(415, "Use um modelo GLB, PLY (splat), SPZ, SPLAT, KSPLAT ou SOG.")
        malha = ext in limites.MALHAS
        destino = acervo.pasta(id_) / f"modelo{ext}"
        guardar(arquivo, destino)
        # GLB é Y para cima e em metros por definição; splats treinados costumam vir de cabeça para baixo
        return resumo(acervo.mudar(
            id_, estado="pronto", progresso=100, mensagem="", tipo="importado", pontos=[], notas=[],
            modelo={"arquivo": destino.name, "formato": "malha" if malha else "splat"},
            rotacao=[0, 0, 0, 1] if malha else [1, 0, 0, 0], escala=1.0 if malha else None))

    @app.post("/api/espacos/{id_}/processar", status_code=202)
    def processar(id_: str, pedido: Pedido):
        if not resumo(livre(id_))["capturas"]:
            raise HTTPException(422, "Envie fotos ou vídeo antes de processar.")
        if motor.info() is None:
            raise HTTPException(503, "O motor 3D (NodeODM) está desligado. Rode: docker compose up -d")
        motor.iniciar(id_, pedido.tipo, pedido.qualidade)
        return resumo(acervo.ler(id_))

    @app.post("/api/espacos/{id_}/cancelar")
    def cancelar(id_: str):
        if acervo.ler(id_)["estado"] != "processando":
            raise HTTPException(409, "Este espaço não está sendo processado.")
        motor.cancelar(id_)
        return resumo(acervo.ler(id_))

    @app.get("/api/espacos/{id_}/registro", response_class=PlainTextResponse)
    def registro(id_: str):
        arq = acervo.pasta(id_) / "registro.txt"
        linhas = arq.read_text("utf-8").splitlines() if arq.is_file() else ["Sem registro ainda."]
        return "\n".join(linhas[-limites.LINHAS_REGISTRO:])

    @app.get("/arquivos/{id_}/{caminho:path}")
    def arquivo(id_: str, caminho: str):
        pasta = acervo.pasta(id_).resolve()
        alvo = (pasta / caminho).resolve()
        if not alvo.is_relative_to(pasta) or not alvo.is_file():
            raise HTTPException(404, "Arquivo não encontrado.")
        return FileResponse(alvo, headers={"Cache-Control": "no-cache"})

    libs = Path(os.environ.get("TOUR360_LIBS", RAIZ / "node_modules"))
    app.mount("/libs/three", StaticFiles(directory=libs / "three", check_dir=False))
    app.mount("/libs/spark", StaticFiles(directory=libs / "@sparkjsdev" / "spark" / "dist", check_dir=False))
    app.mount("/libs/bvh", StaticFiles(directory=libs / "three-mesh-bvh" / "build", check_dir=False))
    app.mount("/", StaticFiles(directory=RAIZ / "web", html=True))
    return app
