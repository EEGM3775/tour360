"""Fala com o NodeODM: envia as capturas, acompanha e busca o resultado."""

from __future__ import annotations

import json
import logging
import shutil
import subprocess
import threading
import time
import zipfile
from pathlib import Path

import cv2
import httpx

from . import limites, tripe
from .acervo import Acervo, NaoEncontrado
from .geometria import alinhar, ler_faces, ler_reconstrucao, quaternion_entre
from .imagem import sem_gps

log = logging.getLogger("tour360.motor")
SAIDAS = ["odm_texturing", "opensfm/reconstruction.json"]
FALHOU, CONCLUIDO, CANCELADO = 30, 40, 50


class ErroMotor(Exception):
    """Erro com mensagem pronta para a tela."""


def opcoes(tipo: str, qualidade: str) -> list[dict]:
    base = {
        "gltf": True,
        "use-3dmesh": True,
        "skip-orthophoto": True,
        "skip-report": True,
        "min-num-features": 12000,
        **limites.QUALIDADES[qualidade],
    }
    if tipo == "360":
        base["camera-lens"] = "equirectangular"
        # o motor mede a qualidade pela largura; num panorama ela cobre 360 graus
        base["feature-quality"] = "ultra"
    return [{"name": k, "value": v} for k, v in base.items()]


def extrair_quadros(video: Path, destino: Path) -> int:
    dur = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(video)],
        capture_output=True, text=True,
    )
    try:
        segundos = max(float(dur.stdout.strip()), 0.1)
    except ValueError:
        raise ErroMotor(f"Não consegui ler o vídeo {video.name}.") from None
    fps = min(limites.QUADROS_POR_SEGUNDO, limites.MAX_QUADROS_VIDEO / segundos)
    prefixo = video.name.replace(".", "_")
    padrao = destino / f"{prefixo}_%04d.jpg"
    feito = subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-i", str(video), "-vf",
         f"fps={fps:.4f},scale='min({limites.LARGURA_MAX_QUADRO},iw)':-2", "-q:v", "2", str(padrao)],
        capture_output=True, text=True,
    )
    n = len(list(destino.glob(f"{prefixo}_[0-9][0-9][0-9][0-9].jpg")))
    if feito.returncode or not n:
        raise ErroMotor(f"Não consegui extrair imagens do vídeo {video.name}.")
    return n


def largura(img: Path) -> int:
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width",
                        "-of", "csv=p=0", str(img)], capture_output=True, text=True)
    try:
        return int(r.stdout.strip().strip(","))
    except ValueError:
        raise ErroMotor(f"Não consegui ler a imagem {img.name}.") from None


def reduzir_panorama(img: Path, destino: Path) -> Path:
    """Cópia menor para o motor e o visualizador; a original fica guardada em capturas/."""
    if largura(img) <= limites.LARGURA_MAX_PANORAMA:
        return img
    menor = destino / f"{img.name.replace('.', '_')}.jpg"
    r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(img), "-vf",
                        f"scale={limites.LARGURA_MAX_PANORAMA}:-2:flags=lanczos", "-q:v", "2", str(menor)],
                       capture_output=True, text=True)
    if r.returncode:
        raise ErroMotor(f"Não consegui reduzir a imagem {img.name}.")
    return menor


def arquivos_do_motor(img: Path, tipo: str) -> list[tuple[str, bytes]]:
    """O que segue para o motor: a foto sem GPS e, no 360, a máscara que esconde o tripé."""
    if tipo != "360":
        return [(img.name, sem_gps(img.read_bytes()))]
    try:
        foto, mascara = tripe.esconder(tripe.ler(img))
    except ValueError:
        raise ErroMotor(f"Não consegui ler a imagem {img.name}.") from None
    extra = [cv2.IMWRITE_JPEG_QUALITY, 95] if img.suffix.lower() in (".jpg", ".jpeg") else []
    return [(img.name, cv2.imencode(img.suffix, foto, extra)[1].tobytes()),
            (f"{img.stem}_mask.png", cv2.imencode(".png", mascara)[1].tobytes())]


class Motor:
    def __init__(self, acervo: Acervo, url: str, intervalo: float = limites.INTERVALO_CONSULTA_S):
        self.acervo, self.url, self.intervalo = acervo, url.rstrip("/"), intervalo
        self._ativos: set[str] = set()
        self._trava = threading.Lock()

    def _cliente(self) -> httpx.Client:
        return httpx.Client(base_url=self.url, timeout=httpx.Timeout(30, read=600, write=600))

    def info(self) -> dict | None:
        try:
            return httpx.get(f"{self.url}/info", timeout=3).raise_for_status().json()
        except (httpx.HTTPError, ValueError):
            return None

    # ---- ciclo de vida -------------------------------------------------
    def iniciar(self, id_: str, tipo: str, qualidade: str) -> None:
        self.acervo.mudar(id_, estado="processando", progresso=0, mensagem="Preparando as imagens", tipo=tipo, tarefa=None)
        self._disparar(id_, lambda: self._processar(id_, tipo, qualidade))

    def retomar(self) -> None:
        """Depois de reiniciar o aplicativo, volta a acompanhar o que o motor ainda está fazendo."""
        for e in self.acervo.listar():
            if e["estado"] != "processando":
                continue
            if e["tarefa"]:
                self._disparar(e["id"], lambda e=e: self._acompanhar(e["id"], e["tarefa"], e["tipo"]))
            else:
                self.acervo.mudar(e["id"], estado="erro", mensagem="O aplicativo foi fechado durante o envio. Processe de novo.")

    def cancelar(self, id_: str) -> None:
        tarefa = self.acervo.ler(id_)["tarefa"]
        self.acervo.mudar(id_, estado="erro", mensagem="Cancelado.", tarefa=None)
        if tarefa:
            self._descartar(tarefa)

    def ocupado(self, id_: str) -> bool:
        with self._trava:
            return id_ in self._ativos

    def _disparar(self, id_: str, alvo) -> None:
        def rodar():
            try:
                alvo()
            except NaoEncontrado:
                pass  # espaço apagado no meio do caminho
            except ErroMotor as e:
                self._falhar(id_, str(e))
            except httpx.HTTPError:
                log.exception("motor indisponível")
                self._falhar(id_, "O motor 3D não respondeu. Confira se o NodeODM está ligado.")
            except Exception:
                log.exception("falha ao processar %s", id_)
                self._falhar(id_, "Falha inesperada. Veja o registro do aplicativo.")
            finally:
                with self._trava:
                    self._ativos.discard(id_)

        with self._trava:
            self._ativos.add(id_)
        threading.Thread(target=rodar, daemon=True, name=f"motor-{id_}").start()

    def _falhar(self, id_: str, mensagem: str) -> None:
        try:
            if self._vivo(id_):
                self.acervo.mudar(id_, estado="erro", mensagem=mensagem, tarefa=None)
        except NaoEncontrado:
            pass

    def _vivo(self, id_: str) -> bool:
        return self.acervo.ler(id_)["estado"] == "processando"

    def _descartar(self, tarefa: str) -> None:
        try:
            with self._cliente() as c:
                c.post("/task/cancel", json={"uuid": tarefa})
                c.post("/task/remove", json={"uuid": tarefa})
        except httpx.HTTPError:
            log.warning("não consegui remover a tarefa %s do motor", tarefa)

    # ---- etapas ----------------------------------------------------------
    def _processar(self, id_: str, tipo: str, qualidade: str) -> None:
        pasta = self.acervo.pasta(id_) / "capturas"
        quadros = self.acervo.pasta(id_) / "quadros"
        shutil.rmtree(quadros, ignore_errors=True)
        quadros.mkdir()
        for video in [p for p in sorted(pasta.iterdir()) if p.suffix.lower() in limites.VIDEOS]:
            self.acervo.mudar(id_, mensagem=f"Extraindo imagens de {video.name}")
            extrair_quadros(video, quadros)
        imagens = [p for d in (pasta, quadros) for p in sorted(d.iterdir()) if p.suffix.lower() in limites.FOTOS]
        if len(imagens) < limites.MIN_IMAGENS:
            raise ErroMotor(f"São necessárias pelo menos {limites.MIN_IMAGENS} imagens; há {len(imagens)}.")

        if tipo == "360":
            self.acervo.mudar(id_, mensagem="Ajustando o tamanho dos panoramas")
            imagens = [reduzir_panorama(i, quadros) for i in imagens]

        with self._cliente() as c:
            # multipart obrigatório: em urlencoded o NodeODM ignora todas as opções sem avisar
            r = c.post("/task/new/init", files={k: (None, v) for k, v in {
                "name": id_, "options": json.dumps(opcoes(tipo, qualidade)), "outputs": json.dumps(SAIDAS),
                "skipPostProcessing": "true"}.items()})
            r.raise_for_status()
            if "uuid" not in r.json():
                raise ErroMotor(f"O motor recusou o pedido: {r.json().get('error', 'sem detalhe')}")
            tarefa = r.json()["uuid"]
            for i, img in enumerate(imagens, 1):
                if not self._vivo(id_):
                    return self._descartar(tarefa)
                for nome, dados in arquivos_do_motor(img, tipo):
                    r = c.post(f"/task/new/upload/{tarefa}", files={"images": (nome, dados)})
                    r.raise_for_status()
                    if r.json().get("error"):
                        raise ErroMotor(f"O motor recusou {nome}: {r.json()['error']}")
                self.acervo.mudar(id_, mensagem=f"Enviando imagens ({i}/{len(imagens)})", progresso=round(5 * i / len(imagens)))
            r = c.post(f"/task/new/commit/{tarefa}")
            r.raise_for_status()
            if r.json().get("error"):
                raise ErroMotor(f"O motor recusou o pedido: {r.json()['error']}")
        if not self._vivo(id_):
            return self._descartar(tarefa)
        self.acervo.mudar(id_, tarefa=tarefa, mensagem="Reconstruindo em 3D")
        self._acompanhar(id_, tarefa, tipo)

    def _acompanhar(self, id_: str, tarefa: str, tipo: str) -> None:
        falhas = 0
        with self._cliente() as c:
            while True:
                if not self._vivo(id_):
                    return
                try:
                    r = c.get(f"/task/{tarefa}/info", timeout=30)
                    r.raise_for_status()
                    dados, falhas = r.json(), 0
                except (httpx.HTTPError, ValueError):
                    falhas += 1
                    if falhas >= limites.TENTATIVAS_MOTOR:
                        raise
                    time.sleep(self.intervalo)
                    continue
                if "status" not in dados:
                    raise ErroMotor("O motor não conhece mais esta tarefa. Processe de novo.")
                codigo = dados["status"]["code"]
                if codigo in (FALHOU, CANCELADO, CONCLUIDO):
                    break
                if self._vivo(id_):
                    self.acervo.mudar(id_, progresso=max(5, min(95, round(5 + 0.9 * dados.get("progress", 0)))),
                                      mensagem="Na fila do motor" if codigo == 10 else "Reconstruindo em 3D")
                time.sleep(self.intervalo)
            registro = c.get(f"/task/{tarefa}/output", params={"line": 0}).json()
            pasta = self.acervo.pasta(id_)
            if isinstance(registro, list):
                (pasta / "registro.txt").write_text("\n".join(map(str, registro)), "utf-8")
            if codigo != CONCLUIDO:
                self._descartar(tarefa)
                raise ErroMotor("O motor não conseguiu reconstruir. Em geral faltou sobreposição entre as "
                                "imagens ou havia paredes lisas demais. Veja o registro.")
            self.acervo.mudar(id_, progresso=96, mensagem="Buscando o resultado")
            zip_ = pasta / "resultado.zip"
            with c.stream("GET", f"/task/{tarefa}/download/all.zip") as r:
                r.raise_for_status()
                with zip_.open("wb") as f:
                    for bloco in r.iter_bytes(1 << 20):
                        f.write(bloco)
        self.acervo.mudar(id_, progresso=97, mensagem="Montando o tour" + (" e apagando o tripé" if tipo == "360" else ""))
        campos = instalar_resultado(zip_, pasta, tipo)
        zip_.unlink()
        if not self._vivo(id_):  # cancelado enquanto montava
            return self._descartar(tarefa)
        self.acervo.mudar(id_, estado="pronto", progresso=100, mensagem="", tarefa=None, escala=None, notas=[], **campos)
        self._descartar(tarefa)


def instalar_resultado(zip_: Path, pasta: Path, tipo: str) -> dict:
    """Tira do pacote do ODM só o que o visualizador usa."""
    with zipfile.ZipFile(zip_) as z:
        def achar(fim: str) -> str | None:
            return next((n for n in z.namelist() if n.endswith(fim)), None)

        glb, obj, poses = achar("odm_textured_model_geo.glb"), achar("odm_textured_model_geo.obj"), achar("reconstruction.json")
        if not glb or not poses:
            raise ErroMotor("O motor terminou sem gerar o modelo 3D. Veja o registro.")
        for origem, destino in ((glb, "modelo.glb"), (poses, "poses.json")):
            with z.open(origem) as a, (pasta / destino).open("wb") as b:
                shutil.copyfileobj(a, b)
        try:
            campos = ler_reconstrucao(pasta / "poses.json", tipo)
        except ValueError as e:
            raise ErroMotor(str(e)) from None
        cima = campos.pop("cima")
        campos["rotacao"] = quaternion_entre(cima, [0, 1, 0])
        malha = None
        if obj:  # o GLB vem comprimido; o OBJ traz a mesma malha em texto
            try:
                with z.open(obj) as f:
                    malha = ler_faces(f)
                campos["rotacao"] = alinhar(*malha[:2], cima)
            except (ValueError, IndexError):
                log.exception("não alinhei pela malha; fica só a vertical das câmeras")
    for p in campos["pontos"]:
        p["foto"] = next((f"{d}/{p['foto']}" for d in ("capturas", "quadros") if (pasta / d / p["foto"]).is_file()), None)
    shutil.rmtree(pasta / "limpas", ignore_errors=True)
    if tipo == "360" and malha:
        fotos = [p["foto"] for p in campos["pontos"]]
        try:
            feito = tripe.limpar(pasta, campos["pontos"], campos["rotacao"], malha)
            log.info("tripé: %s", feito or "nenhum encontrado")
        except Exception:  # o tour vale mesmo com o tripé aparecendo
            log.exception("não apaguei o tripé")
            for p, foto in zip(campos["pontos"], fotos):
                p["foto"] = foto
    return {**campos, "modelo": {"arquivo": "modelo.glb", "formato": "malha"}}
