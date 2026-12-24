import io
import json
import threading
import time
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient

from app import limites
from app.acervo import nome_seguro
from app.geometria import alinhar, direcao_cima, matriz, quaternion_entre
from app.imagem import sem_gps
from app.main import criar_app
from app.motor import extrair_quadros, opcoes


def girar(q, v):
    q, v = np.array(q), np.array(v, float)
    return v + 2 * np.cross(q[:3], np.cross(q[:3], v) + q[3] * v)


class MotorFalso(BaseHTTPRequestHandler):
    """Imita as rotas do NodeODM que o aplicativo usa."""

    def log_message(self, *a): ...

    def _json(self, d):
        b = json.dumps(d).encode()
        self.send_response(200); self.send_header("content-length", str(len(b))); self.end_headers(); self.wfile.write(b)

    def do_POST(self):
        corpo = self.rfile.read(int(self.headers.get("content-length", 0)))
        self.server.chamadas.append((self.path, corpo))
        if self.path.endswith("init") and not self.headers["content-type"].startswith("multipart/"):
            corpo = b""  # o NodeODM real descarta em silêncio o que não vier em multipart
        if self.path.endswith("init"):
            self.server.opcoes = corpo
        self._json({"uuid": "t1"} if self.path.endswith("init") else {"success": True})

    def do_GET(self):
        if self.path == "/info":
            return self._json({"engineVersion": "3.6.2"})
        if self.path.endswith("/info"):
            return self._json({"status": {"code": self.server.codigo}, "progress": 50})
        if "/output" in self.path:
            return self._json(["linha 1", "linha 2"])
        b = self.server.zip
        self.send_response(200); self.send_header("content-length", str(len(b))); self.end_headers(); self.wfile.write(b)


@pytest.fixture
def motor():
    s = ThreadingHTTPServer(("127.0.0.1", 0), MotorFalso)
    shots = {f"f{i}.jpg": {"rotation": [np.pi / 2, 0, 0], "translation": [-float(i), 0, 0]} for i in range(6)}
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("odm_texturing/odm_textured_model_geo.glb", b"glb")
        z.writestr("odm_texturing/odm_textured_model_geo.obj", "v 0 0 0\nv 1 0 0\nv 0 0 1\nf 1/1 3/1 2/1\n")
        z.writestr("opensfm/reconstruction.json", json.dumps([{"shots": {}}, {"shots": shots}]))
    s.chamadas, s.codigo, s.zip = [], 40, b.getvalue()
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield s
    s.shutdown()


@pytest.fixture
def cli(tmp_path, motor):
    app = criar_app(tmp_path / "dados", f"http://127.0.0.1:{motor.server_port}", 0.02)
    with TestClient(app) as c:
        yield c


def novo(c):
    return c.post("/api/espacos", json={"nome": "Sala"}).json()["id"]


JPG = cv2.imencode(".jpg", np.full((64, 128, 3), 120, np.uint8))[1].tobytes()


def fotos(c, id_, n=6):
    return c.post(f"/api/espacos/{id_}/capturas", files=[("arquivos", (f"f{i}.jpg", JPG, "image/jpeg")) for i in range(n)])


def esperar(c, id_, *estados):
    for _ in range(200):
        e = c.get(f"/api/espacos/{id_}").json()
        if e["estado"] in estados:
            return e
        time.sleep(0.02)
    pytest.fail(f"parou em {e}")


def test_fluxo_completo(cli, motor):
    id_ = novo(cli)
    assert fotos(cli, id_).json()["capturas"] == 6
    assert cli.post(f"/api/espacos/{id_}/processar", json={"tipo": "360"}).status_code == 202
    e = esperar(cli, id_, "pronto", "erro")
    assert e["estado"] == "pronto", e["mensagem"]
    assert len(e["pontos"]) == 6 and e["pontos"][3]["foto"] == "capturas/f3.jpg"  # usou a maior reconstrução
    assert np.allclose(e["pontos"][3]["pos"], [3, 0, 0])
    assert e["escala"] is None  # nunca inventa escala
    assert cli.get(f"/arquivos/{id_}/modelo.glb").content == b"glb"
    assert b"equirectangular" in motor.opcoes and b"reconstruction.json" in motor.opcoes
    envios = b"".join(c for p, c in motor.chamadas if "/upload/" in p)
    assert envios.count(b"_mask.png") == 6  # o tripé fica escondido do motor


def test_motor_falha_vira_mensagem_e_registro(cli, motor):
    motor.codigo = 30
    id_ = novo(cli); fotos(cli, id_)
    cli.post(f"/api/espacos/{id_}/processar", json={"tipo": "fotos"})
    e = esperar(cli, id_, "erro")
    assert "sobreposição" in e["mensagem"]
    assert "linha 2" in cli.get(f"/api/espacos/{id_}/registro").text


def test_cancelar_remove_do_motor(cli, motor):
    motor.codigo = 20
    id_ = novo(cli); fotos(cli, id_)
    cli.post(f"/api/espacos/{id_}/processar", json={"tipo": "fotos"})
    for _ in range(200):
        if cli.get(f"/api/espacos/{id_}").json()["tarefa"]:
            break
        time.sleep(0.02)
    assert fotos(cli, id_).status_code == 409
    assert cli.post(f"/api/espacos/{id_}/cancelar").json()["mensagem"] == "Cancelado."
    assert any(p == "/task/remove" for p, _ in motor.chamadas)
    time.sleep(0.1)
    assert cli.get(f"/api/espacos/{id_}").json()["estado"] == "erro"


def test_poucas_imagens(cli):
    id_ = novo(cli); fotos(cli, id_, 2)
    cli.post(f"/api/espacos/{id_}/processar", json={"tipo": "fotos"})
    assert "pelo menos" in esperar(cli, id_, "erro")["mensagem"]


def test_importar_notas_e_escala(cli):
    id_ = novo(cli)
    e = cli.post(f"/api/espacos/{id_}/modelo", files={"arquivo": ("casa.glb", b"glb")}).json()
    assert e["estado"] == "pronto" and e["escala"] == 1.0
    nota = {"id": "a", "titulo": "Quadro de luz", "pos": [1, 2, 3]}
    assert cli.patch(f"/api/espacos/{id_}", json={"escala": 0.5, "notas": [nota]}).json()["notas"][0]["titulo"] == "Quadro de luz"
    for ruim in ({"escala": 0}, {"notas": [{**nota, "cor": "red;x"}]}, {"rotacao": [0, 0, 0, 0]}, {"notas": None}):
        assert cli.patch(f"/api/espacos/{id_}", json=ruim).status_code == 422
    splat = cli.post(f"/api/espacos/{id_}/modelo", files={"arquivo": ("casa.spz", b"s")}).json()
    assert splat["modelo"]["formato"] == "splat" and splat["escala"] is None


def test_formatos_e_caminhos(cli, tmp_path):
    id_ = novo(cli)
    assert cli.post(f"/api/espacos/{id_}/capturas", files={"arquivos": ("x.exe", b"x")}).status_code == 415
    assert cli.post(f"/api/espacos/{id_}/capturas", files={"arquivos": ("../../fora.jpg", b"x")}).status_code == 200
    assert (tmp_path / "dados" / id_ / "capturas" / "fora.jpg").is_file()
    (tmp_path / "segredo").write_text("x")
    assert cli.get(f"/arquivos/{id_}/%2e%2e/%2e%2e/segredo").status_code == 404
    assert cli.get("/api/espacos/zzzzzzzzzz").status_code == 404


def test_outra_origem_nao_altera(cli):
    assert cli.post("/api/espacos", json={"nome": "x"}, headers={"origin": "http://mal.example"}).status_code == 403
    assert cli.post("/api/espacos", json={"nome": "x"}, headers={"origin": "http://testserver"}).status_code == 201


def test_apagar(cli, tmp_path):
    id_ = novo(cli)
    assert cli.delete(f"/api/espacos/{id_}").status_code == 204
    assert not (tmp_path / "dados" / id_).exists()


def test_vertical_com_celular_apontando_para_todo_lado():
    rng, certo = np.random.default_rng(1), np.array([0.2, -0.3, 0.9]); certo /= np.linalg.norm(certo)
    base = np.linalg.svd(certo[None])[2][1:]
    rs = []
    for _ in range(40):
        a, inclina = rng.uniform(0, 2 * np.pi), rng.uniform(-0.9, 0.2)
        h = np.cos(a) * base[0] + np.sin(a) * base[1]
        z = np.cos(inclina) * h + np.sin(inclina) * certo
        x = np.cross(z, certo); x /= np.linalg.norm(x)
        rs.append(np.array([x, np.cross(z, x), z]))
    assert direcao_cima(rs, "fotos") @ certo > 0.9999


def test_rotacoes():
    for a in ([0, 0, 1], [0, -1, 0], [0.3, 0.2, -0.8]):
        assert np.allclose(girar(quaternion_entre(a, [0, 1, 0]), np.array(a) / np.linalg.norm(a)), [0, 1, 0])
    assert np.allclose(matriz([0, 0, np.pi / 2]) @ [1, 0, 0], [0, 1, 0])


def test_nome_seguro_e_opcoes():
    assert nome_seguro("C:\\x\\..\\minha foto ç.jpg") == "minha_foto_.jpg"
    assert {o["name"]: o["value"] for o in opcoes("360", "rapida")}["feature-quality"] == "ultra"


def test_quadros_de_video(tmp_path):
    import shutil, subprocess
    if not shutil.which("ffmpeg"):
        pytest.skip("sem ffmpeg")
    v = tmp_path / "a.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=320x240:rate=10:duration=4", str(v)], check=True)
    (tmp_path / "q").mkdir()
    assert abs(extrair_quadros(v, tmp_path / "q") - 4 * limites.QUADROS_POR_SEGUNDO) <= 1


def test_alinha_piso_e_paredes():
    c, s = np.cos(0.4), np.sin(0.4)
    torto = matriz([0.08, 0, 0.05])  # câmeras erraram a vertical em alguns graus
    real = np.array([[0, 1, 0], [0, -1, 0], [c, 0, s], [-c, 0, -s], [-s, 0, c], [s, 0, -c]])
    q = alinhar(real @ torto.T, np.array([5, 5, 3, 3, 3, 3.0]), [0, 1, 0])
    n = np.array([girar(q, v) for v in real @ torto.T])
    assert np.allclose(n[0], [0, 1, 0], atol=1e-6)
    assert np.allclose(np.sort(np.abs(n), axis=1)[:, :2], 0, atol=1e-6)  # tudo paralelo aos eixos


def test_gps_sai_e_o_resto_da_foto_fica():
    from PIL import Image
    ex = Image.Exif(); ex[0x0110] = "Celular"; ex[0x0112] = 6; ex.get_ifd(0x8825)[2] = (23.0, 30.0, 0.0)
    b = io.BytesIO(); Image.new("RGB", (32, 24), "red").save(b, "JPEG", exif=ex)
    antes, depois = (Image.open(io.BytesIO(x)) for x in (b.getvalue(), sem_gps(b.getvalue())))
    assert dict(antes.getexif().get_ifd(0x8825)) and not dict(depois.getexif().get_ifd(0x8825))
    assert depois.getexif()[0x0110] == "Celular" and depois.getexif()[0x0112] == 6
    assert antes.tobytes() == depois.tobytes()
    assert sem_gps(b"x") == b"x"


# ---------- celular na rede ----------
def test_apagar_uma_captura(cli):
    id_ = novo(cli); fotos(cli, id_)
    for nome in ("f2.jpg", "f2.jpg", "..%2Fespaco.json"):  # repetir não é erro, e nada fora da pasta é tocado
        assert cli.delete(f"/api/espacos/{id_}/capturas/{nome}").status_code in (204, 404, 405)
    assert cli.get(f"/api/espacos/{id_}").json()["capturas"] == 5
    assert cli.delete("/api/espacos/zzzzzzzzzz/capturas/f1.jpg").status_code == 404


@pytest.fixture
def rede(tmp_path):
    """Mesmo aplicativo visto pelas duas portas."""
    app = criar_app(tmp_path / "dados", "http://127.0.0.1:9", 0.02, porta_rede=8091)
    with TestClient(app, base_url="http://localhost:8090") as pc, TestClient(app, base_url="http://192.168.0.5:8091") as fone:
        yield pc, fone


def test_celular_so_entra_pareado(rede):
    pc, fone = rede
    assert fone.get("/api/ola").json()["app"] == "tour360"
    for rota in ("/", "/api/espacos", "/api/acesso", "/arquivos/aaaaaaaaaa/modelo.glb"):
        assert fone.get(rota).status_code == 401, rota
    codigo = pc.get("/api/acesso").json()["codigo"]
    chave = fone.post("/api/parear", json={"codigo": codigo, "aparelho": "Galaxy"}).json()["chave"]
    c = {"authorization": f"Bearer {chave}"}
    assert fone.get("/api/espacos", headers=c).status_code == 200
    assert fone.get("/", headers={"cookie": f"tour360={chave}"}).status_code == 200
    assert fone.get("/api/acesso", headers=c).status_code == 401  # celular não vê o código de outro celular
    assert fone.post("/api/parear", json={"codigo": codigo}).status_code == 403  # código vale uma vez
    assert pc.get("/api/acesso").json()["aparelhos"] == ["Galaxy"]
    assert chave not in (pc.app.state.acervo.raiz / "aparelhos.json").read_text()
    pc.delete("/api/acesso")
    assert fone.get("/api/espacos", headers=c).status_code == 401


def test_adivinhar_codigo_trava(rede):
    pc, fone = rede
    codigo = pc.get("/api/acesso").json()["codigo"]
    errado = f"{(int(codigo) + 1) % 10**6:06d}"
    for _ in range(limites.TENTATIVAS_CODIGO):
        assert fone.post("/api/parear", json={"codigo": errado}).status_code == 403
    novo_codigo = pc.get("/api/acesso").json()["codigo"]
    assert fone.post("/api/parear", json={"codigo": novo_codigo}).status_code == 403  # travado por um tempo


def test_cabecalho_host_nao_engana(rede):
    _, fone = rede
    assert fone.get("/api/espacos", headers={"host": "localhost:8090"}).status_code == 401


def test_insp_orienta(cli):
    r = cli.post(f"/api/espacos/{novo(cli)}/capturas", files={"arquivos": ("IMG.insp", b"x")})
    assert r.status_code == 415 and "costura" in r.json()["detail"]


def test_panorama_gigante_e_reduzido(tmp_path):
    from PIL import Image

    from app.motor import largura, reduzir_panorama
    g, p = tmp_path / "g.jpg", tmp_path / "p.jpg"
    Image.new("RGB", (8000, 4000), "gray").save(g); Image.new("RGB", (400, 200)).save(p)
    (tmp_path / "q").mkdir()
    menor = reduzir_panorama(g, tmp_path / "q")
    assert menor.parent.name == "q" and largura(menor) == limites.LARGURA_MAX_PANORAMA
    assert reduzir_panorama(p, tmp_path / "q") == p


# ---------- tripé ----------
def _sala_com_piso(tmp_path, com_tripe):
    """Panoramas de um piso pintado, a 1,5 m, com ou sem um disco preto preso à câmera."""
    g = np.random.default_rng(3)
    piso = cv2.resize(g.integers(40, 220, (60, 60, 3), np.uint8), (1200, 1200), interpolation=cv2.INTER_CUBIC)  # 6 x 6 m
    h, w = 360, 720
    lon = ((np.arange(w) + 0.5) / w - 0.5) * 2 * np.pi
    lat = (((np.arange(h) + 0.5) / h - 0.5) * np.pi)[:, None]
    d = np.stack(np.broadcast_arrays(np.cos(lat) * np.sin(lon), np.sin(lat), np.cos(lat) * np.cos(lon)), -1)  # y para baixo
    (tmp_path / "capturas").mkdir()
    pontos, limpas = [], []
    for i, (x, z) in enumerate([(-1, -1), (0, -1), (1, -1), (-1, 0), (0, 0), (1, 0), (-1, 1), (0, 1), (1, 1)]):
        t = 1.5 / np.maximum(d[..., 1], 1e-3)
        u, v = (x + d[..., 0] * t + 3) * 200, (3 - (z - d[..., 2] * t)) * 200  # câmera olha para -Z do mundo
        img = cv2.remap(piso, u.astype(np.float32), v.astype(np.float32), cv2.INTER_LINEAR, borderValue=(200, 200, 200))
        img[d[..., 1] < 0.05] = 200
        limpas.append(img.copy())
        if com_tripe:
            img[h - 24:] = 15  # 12 graus
            img[h - 36 : h - 24, ::120] = img[h - 36 : h - 24, 1::120] = img[h - 36 : h - 24, 2::120] = 15
        cv2.imwrite(str(tmp_path / "capturas" / f"p{i}.png"), img)
        pontos.append({"foto": f"capturas/p{i}.png", "pos": [x, 1.5, z], "matriz": [1, 0, 0, 0, -1, 0, 0, 0, -1]})
    c = np.stack(np.meshgrid(np.linspace(-3, 3, 60), [0.0], np.linspace(-3, 3, 60)), -1).reshape(-1, 3)
    return pontos, limpas, (np.tile([0.0, 1, 0], (len(c), 1)), np.ones(len(c)), c)


def test_tripe_sai_e_o_piso_real_aparece(tmp_path):
    from app import tripe
    pontos, limpas, malha = _sala_com_piso(tmp_path, True)
    r = tripe.limpar(tmp_path, pontos, [0, 0, 0, 1], malha)
    assert 12 <= r["graus"] <= 24
    meio = pontos[4]
    assert meio["foto"] == "limpas/p4_png.jpg"
    nova, antiga = tripe.ler(tmp_path / meio["foto"]), tripe.ler(tmp_path / "capturas/p4.png")
    erro = lambda a: np.abs(a[-24:].astype(int) - limpas[4][-24:]).mean()
    assert erro(nova) < 0.15 * erro(antiga)
    assert np.abs(nova[:250].astype(int) - limpas[4][:250]).mean() < 2  # o resto da foto fica como estava


def test_sem_tripe_nao_mexe(tmp_path):
    from app import tripe
    pontos, _, malha = _sala_com_piso(tmp_path, False)
    assert tripe.limpar(tmp_path, pontos, [0, 0, 0, 1], malha) is None
    assert pontos[0]["foto"] == "capturas/p0.png" and not (tmp_path / "limpas").exists()
