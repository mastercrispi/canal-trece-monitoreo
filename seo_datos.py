"""Lleva datos de Search Console y GA4 de canaltrece.com.co a una hoja de Google.

Corre en GitHub Actions con una cuenta de servicio de solo lectura
(monitoreo-lectura@canal-trece-monitoreo.iam.gserviceaccount.com), autenticada
con Workload Identity Federation: no hay llaves guardadas en el repositorio.

Pestañas que escribe en la hoja:
  resumen          totales de los últimos 28 días frente a los 28 anteriores
  paginas_28d      páginas de búsqueda web: clics, impresiones, CTR, posición y variación
  consultas_28d    consultas de búsqueda web
  oportunidades    consultas con muchas impresiones, posición 3 a 15 y CTR bajo
  caidas           páginas que más clics perdieron frente al periodo anterior
  discover_28d     páginas en Discover
  news_28d         páginas en Google News
  ga4_ciudades     usuarios activos por ciudad (28 días)
  ga4_entradas     páginas de entrada con sesiones y fuente principal (28 días)
"""
import datetime as dt
import os
import sys

import google.auth
from google.auth.transport.requests import AuthorizedSession, Request
from google.oauth2.credentials import Credentials

SITIO = "https://canaltrece.com.co/"
GA4 = os.environ.get("GA4_PROPIEDAD", "318164191")
HOJA = os.environ["HOJA_ID"]
SCOPES = [
    "https://www.googleapis.com/auth/webmasters.readonly",
    "https://www.googleapis.com/auth/analytics.readonly",
    "https://www.googleapis.com/auth/spreadsheets",
]

if os.environ.get("OAUTH_REFRESH_TOKEN"):
    # Cuenta del canal (canaltrececo@gmail.com), solo lectura en GSC y GA4.
    cred = Credentials(
        None,
        refresh_token=os.environ["OAUTH_REFRESH_TOKEN"],
        client_id=os.environ["OAUTH_CLIENT_ID"],
        client_secret=os.environ["OAUTH_CLIENT_SECRET"],
        token_uri="https://oauth2.googleapis.com/token",
        scopes=SCOPES,
    )
    cred.refresh(Request())
else:
    cred, _ = google.auth.default(scopes=SCOPES)
s = AuthorizedSession(cred)

hoy = dt.date.today()
fin = hoy - dt.timedelta(days=3)  # Search Console tarda unos días en consolidar
ini = fin - dt.timedelta(days=27)
fin_ant = ini - dt.timedelta(days=1)
ini_ant = fin_ant - dt.timedelta(days=27)


def gsc(dims, tipo="web", a=ini, b=fin, filas=1000):
    url = ("https://searchconsole.googleapis.com/webmasters/v3/sites/"
           + requests_quote(SITIO) + "/searchAnalytics/query")
    cuerpo = {"startDate": str(a), "endDate": str(b), "dimensions": dims,
              "type": tipo, "rowLimit": filas, "dataState": "final"}
    r = s.post(url, json=cuerpo, timeout=120)
    r.raise_for_status()
    return r.json().get("rows", [])


def requests_quote(x):
    from urllib.parse import quote
    return quote(x, safe="")


def ga4(dims, mets, filas=500, orden=None):
    url = f"https://analyticsdata.googleapis.com/v1beta/properties/{GA4}:runReport"
    cuerpo = {"dateRanges": [{"startDate": "28daysAgo", "endDate": "yesterday"}],
              "dimensions": [{"name": d} for d in dims],
              "metrics": [{"name": m} for m in mets], "limit": filas}
    if orden:
        cuerpo["orderBys"] = [{"metric": {"metricName": orden}, "desc": True}]
    r = s.post(url, json=cuerpo, timeout=120)
    r.raise_for_status()
    out = []
    for row in r.json().get("rows", []):
        out.append([v["value"] for v in row["dimensionValues"]]
                   + [v["value"] for v in row["metricValues"]])
    return out


def escribir(pestana, encabezado, filas):
    base = f"https://sheets.googleapis.com/v4/spreadsheets/{HOJA}"
    meta = s.get(base, params={"fields": "sheets.properties.title"}, timeout=60).json()
    titulos = [x["properties"]["title"] for x in meta.get("sheets", [])]
    if pestana not in titulos:
        s.post(base + ":batchUpdate", json={"requests": [
            {"addSheet": {"properties": {"title": pestana}}}]}, timeout=60).raise_for_status()
    s.post(f"{base}/values/{pestana}:clear", json={}, timeout=60).raise_for_status()
    valores = [encabezado] + [[c for c in f] for f in filas]
    s.put(f"{base}/values/{pestana}!A1", params={"valueInputOption": "RAW"},
          json={"values": valores}, timeout=120).raise_for_status()


def pct(x):
    return round(100 * x, 2)


def main():
    periodo = f"{ini} a {fin} (anterior: {ini_ant} a {fin_ant})"
    actual = {r["keys"][0]: r for r in gsc(["page"])}
    previo = {r["keys"][0]: r for r in gsc(["page"], a=ini_ant, b=fin_ant)}

    paginas = []
    for url, r in actual.items():
        p = previo.get(url, {})
        paginas.append([url, r["clicks"], r["impressions"], pct(r["ctr"]), round(r["position"], 1),
                        p.get("clicks", 0), r["clicks"] - p.get("clicks", 0)])
    paginas.sort(key=lambda x: -x[1])
    escribir("paginas_28d", ["url", "clics", "impresiones", "ctr_%", "posicion",
                             "clics_periodo_anterior", "variacion_clics"], paginas)

    caidas = []
    for url, p in previo.items():
        a = actual.get(url, {"clicks": 0, "impressions": 0})
        if p["clicks"] >= 50:
            caidas.append([url, p["clicks"], a["clicks"], a["clicks"] - p["clicks"], a["impressions"]])
    caidas.sort(key=lambda x: x[3])
    escribir("caidas", ["url", "clics_anterior", "clics_actual", "variacion", "impresiones_actual"], caidas[:200])

    consultas = gsc(["query"])
    filas_c = [[r["keys"][0], r["clicks"], r["impressions"], pct(r["ctr"]), round(r["position"], 1)]
               for r in consultas]
    escribir("consultas_28d", ["consulta", "clics", "impresiones", "ctr_%", "posicion"], filas_c)

    oportunidades = [f for f in filas_c if 3 <= f[4] <= 15 and f[2] >= 1000 and f[3] < 3]
    oportunidades.sort(key=lambda x: -x[2])
    escribir("oportunidades", ["consulta", "clics", "impresiones", "ctr_%", "posicion"], oportunidades[:200])

    for tipo, pestana in (("discover", "discover_28d"), ("googleNews", "news_28d")):
        try:
            filas = [[r["keys"][0], r["clicks"], r["impressions"], pct(r["ctr"])]
                     for r in gsc(["page"], tipo=tipo, filas=300)]
            escribir(pestana, ["url", "clics", "impresiones", "ctr_%"], filas)
        except Exception as e:  # noqa: BLE001
            print(f"aviso {tipo}: {e}", file=sys.stderr)

    ciudades = ga4(["city"], ["activeUsers"], filas=200, orden="activeUsers")
    escribir("ga4_ciudades", ["ciudad", "usuarios_activos"], ciudades)
    entradas = ga4(["landingPage", "sessionSourceMedium"], ["sessions", "engagedSessions"],
                   filas=500, orden="sessions")
    escribir("ga4_entradas", ["pagina_de_entrada", "fuente_medio", "sesiones", "sesiones_con_interaccion"], entradas)

    tot = lambda rows: (sum(r["clicks"] for r in rows), sum(r["impressions"] for r in rows))
    ca, ia = tot(actual.values())
    cp, ip = tot(previo.values())
    escribir("resumen", ["dato", "valor"], [
        ["actualizado", dt.datetime.now(dt.timezone(dt.timedelta(hours=-5))).strftime("%Y-%m-%d %H:%M (Bogotá)")],
        ["periodo", periodo],
        ["clics web (1.000 páginas principales)", ca], ["clics periodo anterior", cp],
        ["impresiones web", ia], ["impresiones periodo anterior", ip],
        ["consultas con oportunidad de CTR", len(oportunidades)],
        ["páginas con caída de clics (>= 50 antes)", sum(1 for c in caidas if c[3] < 0)],
    ])
    print("listo:", periodo)


if __name__ == "__main__":
    main()
