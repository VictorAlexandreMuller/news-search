"""Verificações rápidas de segurança do cliente HTTP (anti-SSRF / robots). Uso: python -m tools.security_check"""
import asyncio

from app.net import Blocked, Fetcher


async def main():
    f = Fetcher()
    cases = ["http://127.0.0.1:8000/api/health", "http://localhost/", "http://169.254.169.254/latest/meta-data/",
             "file:///C:/Windows/win.ini", "https://evil.example.com/", "https://user:pw@g1.globo.com/",
             "https://g1.globo.com:8443/", "https://www.cnnbrasil.com.br/wp-json/wp/v2/posts"]
    for u in cases:
        try:
            await f.get(u)
            print("PERMITIDO (falha!)", u)
        except Blocked as e:
            print("bloqueado:", u, "->", str(e)[:70])
    await f.aclose()


asyncio.run(main())
