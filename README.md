# Tour360

Tour virtual 3D de ambientes, no estilo do Matterport, processado inteiramente no seu computador.
Você envia fotos 360°, fotos comuns ou vídeo e recebe um espaço navegável no navegador.

- **Dentro:** ande de um ponto de captura a outro, com o panorama projetado sobre o modelo 3D.
- **Maquete:** o ambiente inteiro visto de fora, com as paredes da frente abertas.
- **Planta:** vista de cima, sem perspectiva.
- **Medir:** distâncias e áreas, em metros depois de definir a escala.
- **Sem tripé:** no 360°, o piso escondido pelo tripé é refeito com as fotos dos pontos vizinhos. É o piso real, sem IA.
- **Espessura das paredes:** aparece na planta quando os dois lados da parede foram fotografados.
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

## Aplicativo Android com câmera Insta360

O aplicativo dispara a câmera pelo Wi-Fi, copia cada panorama já costurado e manda tudo para o computador.
Usa o controle aberto OSC, que a Insta360 documenta para X6, X5, X4, X4 Air, X3, X2, ONE X e ONE RS.

1. Baixe o `app-debug.apk` em **Actions → aplicativo Android → tour360-apk** e abra no celular. O Android pede
   permissão para instalar de fora da loja.
   Cada APK do GitHub sai com uma assinatura diferente: para trocar um pelo outro é preciso desinstalar antes, e isso
   apaga as fotos que ainda não foram enviadas.
2. Ative a câmera uma vez no aplicativo oficial da Insta360. Na X6, ligue a costura na câmera (*In-camera Stitching*).
3. Conecte o celular ao Wi-Fi da câmera. Se o Android avisar que a rede não tem internet, escolha continuar conectado.
4. No Tour360, dê um nome ao ambiente e toque em **Fotografar aqui** em cada ponto.
5. Volte ao Wi-Fi de casa e toque em **Enviar ao computador**. Na primeira vez, no computador, clique em
   **Conectar celular** e digite o código no aplicativo.

Fotos feitas pelo aplicativo da Insta360 também servem: exporte em **360, JPG** e use **Adicionar da galeria**.
Panoramas maiores que 5888 px são reduzidos no computador; a resolução de 18 MP da X6 já é suficiente e copia mais rápido.

Se o celular não achar o computador, libere a porta **8091** no firewall do computador para redes privadas.

## Como capturar bem

| | Câmera 360° | Celular ou câmera comum |
|---|---|---|
| Quantas | um panorama a cada 1 m, mais um em cada porta | 60 a 200 fotos, ou vídeo andando devagar |
| Como | tripé ou bastão, sempre na mesma altura | cada foto repete uns 70% da anterior |
| Formato | JPG equirretangular (já costurado, 2:1) | JPG, PNG ou MP4/MOV |

- Acenda as luzes e deixe as portas abertas.
- Passe de um cômodo a outro devagar: é ali que a reconstrução costuma se perder.
- Parede lisa, vidro e espelho não têm textura para o motor casar e saem com buracos.

O tripé só some se outro ponto enxergar o piso embaixo dele: mantenha cerca de 1 metro entre os pontos. O que nenhuma
foto mostrou é completado a partir da borda. Câmera refletida em espelho continua aparecendo. As fotos originais ficam
guardadas em `dados/<espaço>/capturas`.

## Escala

Fotos não dizem o tamanho real das coisas. Até você definir a escala, as medidas aparecem em "un.".
Para medir a espessura de uma parede, fotografe os dois cômodos e também o vão da porta entre eles. Parede externa
vista só por dentro aparece em cinza na planta, sem medida: nenhuma câmera enxerga o outro lado.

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
android/  aplicativo de captura (Kotlin, sem bibliotecas)
web/      páginas e visualizador, sem etapa de compilação
demo/     gera capturas de um apartamento sintético de medidas conhecidas
testes/   pytest, com um NodeODM falso
```

## Desenvolver

```bash
npm install && pip install -r requirements.txt pytest pillow
docker run -d -p 127.0.0.1:3000:3000 opendronemap/nodeodm
python -m app
python -m pytest testes
```

Capturas de teste, sem câmera (precisa do Playwright com Chromium):

```bash
node demo/gerar.mjs 360 demo/capturas     # ou: node demo/gerar.mjs fotos demo/capturas-fotos
```

## Limites conhecidos

- No computador não há login: a porta 8090 só atende ele mesmo. A porta 8091 atende a rede Wi-Fi e exige celular
  pareado, mas sem criptografia; use em rede de confiança e nunca exponha nenhuma das duas na internet.
- O link de uma vista abre neste computador, não é um link público.
- O próprio aplicativo gera malha com textura. Splats são só importados.
