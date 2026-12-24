"""Todos os tetos e padrões do aplicativo ficam aqui."""

MB = 1024 * 1024
TAMANHO_MAX_ARQUIVO = 8 * 1024 * MB  # vídeo 360 longo
MIN_IMAGENS = 5
MAX_QUADROS_VIDEO = 200
QUADROS_POR_SEGUNDO = 2.0
LARGURA_MAX_QUADRO = 3840
INTERVALO_CONSULTA_S = 3.0
TENTATIVAS_MOTOR = 40  # consultas seguidas sem resposta antes de desistir
LINHAS_REGISTRO = 400
MAX_NOTAS = 1000

FOTOS = {".jpg", ".jpeg", ".png", ".tif", ".tiff"}
VIDEOS = {".mp4", ".mov", ".m4v", ".mkv", ".webm"}
MALHAS = {".glb"}
SPLATS = {".ply", ".spz", ".splat", ".ksplat", ".sog"}

QUALIDADES = {
    "rapida": {"pc-quality": "low", "feature-quality": "medium", "mesh-size": 150000},
    "normal": {"pc-quality": "medium", "feature-quality": "high", "mesh-size": 300000},
    "alta": {"pc-quality": "high", "feature-quality": "ultra", "mesh-size": 600000},
}

# panorama maior que isto é reduzido antes do processamento (a X6 chega a 15520 px de largura)
LARGURA_MAX_PANORAMA = 5888

# celular na rede Wi-Fi
VALIDADE_CODIGO_S = 600
TENTATIVAS_CODIGO = 5
BLOQUEIO_CODIGO_S = 60

# tripé nos panoramas, em graus a partir da vertical para baixo (1,5 m de altura: 20 graus = 55 cm de raio)
TRIPE_MASCARA_GRAUS = 20  # escondido do motor 3D
TRIPE_MAX_GRAUS = 32  # maior remoção; além disso já não é tripé
TRIPE_RASANTE_GRAUS = 76  # vizinho que vê o piso mais deitado que isto não serve
TRIPE_VIZINHOS = 6
