#!/usr/bin/env python3
"""Prueba una lista de feeds candidatos: si abren, si el robots.txt del sitio permite leerlos,
cuántas entradas traen y la fecha de la más reciente.

Uso: python probar_feeds.py candidatos.txt
Cada línea del archivo: nombre | url
"""
import sys
import urllib.parse
import urllib.request
import urllib.robotparser
from datetime import datetime, timezone

sys.path.insert(0, __file__.rsplit("/", 1)[0])
from feeds import UA, leer_feed  # noqa: E402


def robots_ok(url):
    p = urllib.parse.urlsplit(url)
    rp = urllib.robotparser.RobotFileParser()
    try:
        req = urllib.request.Request(f"{p.scheme}://{p.netloc}/robots.txt", headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=20) as r:
            rp.parse(r.read().decode("utf-8", "replace").splitlines())
    except Exception:  # noqa: BLE001
        return "sin robots.txt"
    return "permite" if rp.can_fetch(UA, url) else "NO permite"


def probar(nombre, url):
    rob = robots_ok(url)
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
        with urllib.request.urlopen(req, timeout=30) as r:
            datos, final = r.read(), r.geturl()
        items = leer_feed(datos)
    except Exception as e:  # noqa: BLE001
        return f"{nombre} | {url} | robots: {rob} | ERROR {type(e).__name__}: {str(e)[:70]}"
    fechas = [f for _, _, f, _ in items if f]
    ultima = max(fechas).strftime("%Y-%m-%d") if fechas else "sin fecha"
    dias = (datetime.now(timezone.utc) - max(fechas)).days if fechas else None
    estado = "ACTIVO" if dias is not None and dias <= 7 else ("VIEJO" if fechas else "SIN FECHAS")
    extra = f" (redirige a {final})" if final.rstrip("/") != url.rstrip("/") else ""
    return f"{nombre} | {url} | robots: {rob} | {estado} | {len(items)} entradas | última {ultima}{extra}"


if __name__ == "__main__":
    for linea in open(sys.argv[1], encoding="utf-8"):
        if "|" in linea and not linea.startswith("#"):
            n, u = [x.strip() for x in linea.split("|", 1)]
            print(probar(n, u), flush=True)
