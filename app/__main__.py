"""python -m app: porta local sem senha (8090) e porta da rede, só para celulares pareados (8091)."""

import asyncio
import os
import socket

import uvicorn

from .main import criar_app


def abrir(host: str, porta: int) -> socket.socket:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind((host, porta))
    return s


def main() -> None:
    local, rede = int(os.environ.get("TOUR360_PORTA", 8090)), int(os.environ.get("TOUR360_PORTA_REDE", 8091))
    # no Docker quem limita a porta local a este computador é o docker-compose.yml
    soquetes = [abrir(os.environ.get("TOUR360_HOST", "127.0.0.1"), local), abrir("0.0.0.0", rede)]
    servidor = uvicorn.Server(uvicorn.Config(criar_app(porta_rede=rede), proxy_headers=False))
    asyncio.run(servidor.serve(sockets=soquetes))


if __name__ == "__main__":
    main()
