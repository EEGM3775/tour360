# Tour360

Tour virtual 3D de ambientes, no estilo do Matterport, processado inteiramente no seu computador.
Você envia fotos 360°, fotos comuns ou vídeo e recebe um espaço navegável no navegador.

- **Dentro:** ande de um ponto de captura a outro, com o panorama projetado sobre o modelo 3D.
- **Maquete:** o ambiente inteiro visto de fora, com as paredes da frente abertas.
- **Planta:** vista de cima, sem perspectiva.
- **Medir:** distâncias e áreas, em metros depois de definir a escala.
- **Notas:** etiquetas presas a um lugar do ambiente.
- **Importar:** abre modelos prontos em GLB, PLY (splat), SPZ, SPLAT, KSPLAT e SOG, de aplicativos como Scaniverse, Polycam ou RealityScan.

## Rodar

Precisa do [Docker](https://docs.docker.com/get-docker/). A primeira vez baixa cerca de 1 GB.

```bash
docker compose up -d --build
```

Abra <http://localhost:8090>. Os espaços ficam na pasta `dados/`; para fazer cópia de segurança, copie essa pasta.

Com placa NVIDIA e o NVIDIA Container Toolkit instalado:

```bash
docker compose -f docker-compose.yml -f docker-compose.gpu.yml up -d --build
```

## Como capturar bem

| | Câmera 360° | Celular ou câmera comum |
|---|---|---|
| Quantas | um panorama a cada 1 m, mais um em cada porta | 60 a 200 fotos, ou vídeo andando devagar |
| Como | tripé ou bastão, sempre na mesma altura | cada foto repete uns 70% da anterior |
| Formato | JPG equirretangular (já costurado, 2:1) | JPG, PNG ou MP4/MOV |

- Acenda as luzes e deixe as portas abertas.
- Passe de um cômodo a outro devagar: é ali que a reconstrução costuma se perder.
- Parede lisa, vidro e espelho não têm textura para o motor casar e saem com buracos.

## Escala

Fotos não dizem o tamanho real das coisas. Até você definir a escala, as medidas aparecem em "un.".
Em **Medir**, marque algo que você conhece, como a largura de uma porta, e informe o valor em metros.
GLB importado é tratado como metros, que é o padrão do formato; confira com uma medida conhecida.

## De que é feito

| Peça | Projeto usado como base | Licença |
|---|---|---|
| Reconstrução 3D (posição das câmeras, malha, textura) | [NodeODM](https://github.com/OpenDroneMap/NodeODM) / [ODM](https://github.com/OpenDroneMap/ODM) | AGPL-3.0, em contêiner separado |
| Renderização 3D | [three.js](https://threejs.org) | MIT |
| Gaussian splats | [Spark](https://github.com/sparkjsdev/spark) | MIT |
| Cliques e medidas rápidos na malha | [three-mesh-bvh](https://github.com/gkjohnson/three-mesh-bvh) | MIT |
| Quadros de vídeo | [FFmpeg](https://ffmpeg.org) | LGPL/GPL |

O que é próprio deste projeto: a ligação entre as peças, o alinhamento para interiores (o ODM foi feito
para drones e erra a vertical dentro de casa), a navegação e as ferramentas.

```
app/      API (FastAPI), fila do motor, geometria, tetos em limites.py
web/      páginas e visualizador, sem etapa de compilação
demo/     gera capturas de um apartamento sintético de medidas conhecidas
testes/   pytest, com um NodeODM falso
```

## Desenvolver

```bash
npm install && pip install -r requirements.txt pytest pillow
docker run -d -p 127.0.0.1:3000:3000 opendronemap/nodeodm
uvicorn --factory app.main:criar_app --port 8090 --reload
python -m pytest testes
```

Capturas de teste, sem câmera (precisa do Playwright com Chromium):

```bash
node demo/gerar.mjs 360 demo/capturas     # ou: node demo/gerar.mjs fotos demo/capturas-fotos
```

## Limites conhecidos

- Não há login. O aplicativo só atende este computador; não o exponha na internet.
- O link de uma vista abre neste computador, não é um link público.
- O próprio aplicativo gera malha com textura. Splats são só importados.
