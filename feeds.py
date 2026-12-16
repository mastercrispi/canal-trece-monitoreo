#!/usr/bin/env python3
"""Lee los feeds de medios y fuentes oficiales y arma el informe del monitoreo de Canal Trece.

Qué hace (sin gastar Claude):
  1. Lee cada feed y se queda con lo publicado en la ventana (--horas, 24 por defecto).
  2. Descarta lo ya visto en pasadas anteriores (vistos.json).
  3. Agrupa titulares que hablan de lo mismo y cuenta cuántos medios lo cubren.
  4. Propone un eje (orden de decisión de la guía de ejes) y el lugar de la cobertura.
  5. Revisa si canaltrece.com.co ya tiene algo parecido (últimas notas y buscador del sitio).
  6. Escribe informes/ultimo.md (y una copia con fecha).

El eje y el lugar son una primera clasificación por palabras: la pasada de monitoreo los confirma.

Uso:
  python feeds.py                 # corre y escribe el informe
  python feeds.py --horas 48      # ventana distinta
  python feeds.py --sin-estado    # no lee ni guarda vistos.json (pruebas)
"""
import argparse
import json
import re
import unicodedata
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

RAIZ = Path(__file__).parent
VISTOS = RAIZ / "vistos.json"
INFORMES = RAIZ / "informes"
SITIO = "https://canaltrece.com.co"
BOGOTA = timezone(timedelta(hours=-5))
UA = "Mozilla/5.0 (compatible; MonitoreoCanalTrece/1.0; +https://canaltrece.com.co)"

# (nombre, url, tipo) tipo: "medio" u "oficial". Comprobados el 16 dic 2026 con probar_feeds.py.
FUENTES = [
    ("El Tiempo", "https://www.eltiempo.com/rss/colombia.xml", "medio"),
    ("Infobae Colombia", "https://www.infobae.com/arc/outboundfeeds/rss/category/colombia/", "medio"),
    ("Publimetro", "https://www.publimetro.co/arc/outboundfeeds/rss/?outputType=xml", "medio"),
    ("La Silla Vacía", "https://www.lasillavacia.com/feed/", "medio"),
    ("Portafolio (Mis finanzas)", "https://www.portafolio.co/rss/mis-finanzas.xml", "medio"),
    ("Radio Nacional", "https://www.radionacional.co/rss.xml", "medio"),
    ("Radiónica", "https://www.radionica.rocks/rss.xml", "medio"),
    ("Win Sports", "https://www.winsports.co/rss", "medio"),
    ("El Tiempo Deportes", "https://www.eltiempo.com/rss/deportes.xml", "medio"),
    ("El Tiempo Cultura", "https://www.eltiempo.com/rss/cultura.xml", "medio"),
    ("Boyacá 7 Días", "https://boyaca7dias.com.co/feed/", "medio"),
    ("La Nación", "https://www.lanacion.com.co/feed/", "medio"),
    ("El Nuevo Día", "https://www.elnuevodia.com.co/nuevodia/feed", "medio"),
    ("MiPutumayo", "https://miputumayo.com.co/feed/", "medio"),
    ("Prensa Libre Casanare", "https://prensalibrecasanare.com/rss.xml", "medio"),
    ("Semana", "https://www.semana.com/arc/outboundfeeds/rss/?outputType=xml", "medio"),
    ("Los40 Colombia", "https://los40.com.co/arc/outboundfeeds/rss/?outputType=xml", "medio"),
    ("El Tiempo Educación", "https://www.eltiempo.com/rss/vida_educacion.xml", "medio"),
    ("Mutante", "https://mutante.org/feed/", "medio"),
    ("Mongabay Latam", "https://es.mongabay.com/feed/", "medio"),
    ("ICBF", "https://www.icbf.gov.co/rss.xml", "oficial"),
    ("ICFES", "https://www.icfes.gov.co/feed/", "oficial"),
    ("ONIC", "https://www.onic.org.co/feed/", "oficial"),
    ("Parques Nacionales", "https://www.parquesnacionales.gov.co/feed/", "oficial"),
    ("Colombia Travel", "https://colombia.travel/es/rss.xml", "oficial"),
    ("Bogotá.gov.co", "https://bogota.gov.co/rss.xml", "oficial"),
    # Sumados el 16 dic 2026 (tarde), probados con probar_feeds.py
    ("Canal Capital", "https://www.canalcapital.gov.co/feed/", "medio"),
    ("Telecaribe", "https://telecaribe.co/feed/", "medio"),
    ("Vive el Meta", "https://www.viveelmeta.com/feed/", "medio"),
    ("Terminal de Bogotá", "https://www.terminaldetransporte.gov.co/feed/", "oficial"),
    ("Tolima Turismo", "https://tolimaturismo.gov.co/feed/", "oficial"),
    ("95.6 FM Boyacá", "https://956fm.boyaca.gov.co/feed/", "oficial"),
    ("El Dorado Radio", "https://eldoradoradio.cundinamarca.gov.co/feed/", "oficial"),
    ("Corpoguavio", "https://www.corpoguavio.gov.co/feed/", "oficial"),
    ("Corfecali", "https://www.corfecali.com.co/feed/", "oficial"),
    ("Feria de Cali", "https://feriadecali.com.co/feed/", "oficial"),
    ("Carnaval de Barranquilla", "https://carnavaldebarranquilla.org/feed/", "oficial"),
    ("Carnaval de Pasto", "https://carnavaldepasto.org/feed/", "oficial"),
    ("Festival Vallenato", "https://festivalvallenato.com/feed/", "oficial"),
    ("Festival de Música de Cartagena", "https://cartagenamusicfestival.com/feed/", "oficial"),
    # Servicio ciudadano: cajas, víctimas, campo, becas (probados el 16 dic 2026)
    ("Comfacasanare", "https://comfacasanare.com.co/feed/", "oficial"),
    ("Comfamiliar Huila", "https://comfamiliarhuila.com/feed/", "oficial"),
    ("Comfatolima", "https://www.comfatolima.com.co/feed/", "oficial"),
    ("Cafamaz", "https://cafamaz.com/feed/", "oficial"),
    ("COMCAJA", "https://comcaja.gov.co/feed/", "oficial"),
    ("Unidad para las Víctimas", "https://www.unidadvictimas.gov.co/feed/", "oficial"),
    ("Finagro", "https://www.finagro.com.co/rss.xml", "oficial"),
    ("Colfuturo", "https://www.colfuturo.org/rss.xml", "oficial"),
    ("Estímulos Cultura Tolima", "https://estimulos.culturatolima.gov.co/feed/", "oficial"),
    # Naturaleza, animales y campo (probados el 16 dic 2026)
    ("CAM (Huila)", "https://www.cam.gov.co/prensa/blog/feed/", "oficial"),
    ("Corporinoquia", "http://www.corporinoquia.gov.co/la-corporacion/noticias.feed?type=rss", "oficial"),
    ("IDPYBA (animales Bogotá)", "https://www.animalesbog.gov.co/index.php/noticias-pyba?format=feed&type=rss", "oficial"),
    ("Fedearroz", "https://fedearroz.com.co/feed/", "oficial"),
    ("Contexto Ganadero", "https://www.contextoganadero.com/feed.xml", "medio"),
    ("Agronegocios", "https://www.agronegocios.co/rss", "medio"),
    ("El Tiempo Medio Ambiente", "https://www.eltiempo.com/rss/vida_medio-ambiente.xml", "medio"),
]

# Secciones sin feed que se leen desde la página (enlaces bajo un prefijo). Fecha: la del JSON-LD si
# la trae; si no, la hora de lectura (el estado vistos.json evita repetirlas).
PAGINAS = [
    ("La Kalle (servicio)", "https://lakalle.bluradio.com/sociedad/informacion-de-servicio",
     "https://lakalle.bluradio.com/sociedad/informacion-de-servicio/", "medio"),
]

MANUALES = ("Tropicana (servicio), Pulzo, Noticias Caracol, RCN Radio, La FM, Blu Radio por departamento, "
            "Diario del Huila, Llano 7 Días, Periódico del Meta, El Diario (Tunja), El Olfato, Futbolred, "
            "IDT, Gobernación de Arauca, Corpoturismo, Caldas es Natural, SGC (boletines volcánicos)")

# Orden de decisión de claude/guia-clasificacion-ejes-contenido.md. Gana el primero que coincida.
EJES = [
    ("Elecciones", ["candidato", "candidata", "candidatos", "registraduria", "electoral", "elecciones",
                    "inscripcion de cedulas", "consulta interpartidista", "votacion", "jurados de votacion",
                    "cne", "moe", "trashumancia", "ley de garantias", "encuesta electoral", "puesto de votacion",
                    "elecciones atipicas", "revocatoria"]),
    ("Servicio ciudadano", ["sisben", "subsidio", "subsidios", "renta ciudadana", "colombia mayor",
                            "devolucion del iva", "pago", "pagos", "giro", "tramite", "tramites", "requisitos",
                            "inscripciones", "como inscribirse", "convocatoria", "beca", "becas",
                            "fecha limite", "pico y placa", "cierre vial", "cierres viales", "movilidad",
                            "transmilenio", "corte de agua", "cortes de agua", "corte de luz",
                            "racionamiento", "cierre de la via", "cierre de via", "derrumbe", "paso restringido", "ideam", "alerta", "lluvias", "sismo", "temblor", "festivo",
                            "prima", "salario minimo", "dian", "declaracion de renta", "impuesto", "soat",
                            "licencia de conduccion", "dia sin carro", "a que hora", "donde ver",
                            "como ver", "plan retorno", "vacunacion", "hora y donde ver", "hora y canal", "por que canal",
                            "en que canal", "transmision en vivo", "ver en vivo",
                            "rui", "registro universal de ingresos", "ventanilla social", "predial", "impuesto vehicular",
                            "pasaporte", "pasaportes", "arriendo", "arriendos", "cesantias", "pension", "mesada",
                            "tecnomecanica", "simit", "eps", "factura de luz", "tarifa de energia", "ppt", "uvt",
                            "auxilio de transporte", "damnificados", "peaje", "peajes", "calidad del aire",
                            "incendio forestal", "incendios forestales", "fenomeno de el nino", "desabastecimiento",
                            "volcan", "epicentro", "fiebre amarilla", "calamidad publica", "alerta naranja",
                            "alerta amarilla", "un carril", "paso a un carril", "pare y siga",
                            "cuota monetaria", "subsidio familiar", "caja de compensacion", "proteccion al cesante",
                            "subsidio de desempleo", "subsidio al desempleo", "mi casa milagro", "mi casa ya",
                            "subsidio de vivienda", "reduce tu cuota", "mi casa en bogota", "icetex", "credito educativo",
                            "gente milagro", "matricula firme", "matricula cero", "gratuidad", "colfuturo", "credito beca",
                            "betowa", "formacion titulada", "fondo emprender", "capital semilla", "cnsc", "simo",
                            "concurso docente", "vacantes", "feria de empleo", "ferias de empleo", "trabajo si hay",
                            "jovenes en paz", "ruta milagro", "indemnizacion", "indemnizaciones", "prematricula",
                            "polvora", "ley de rescate", "casanare joven", "inscripciones abiertas",
                            "cierre de inscripciones", "portabilidad", "jornada laboral", "horario laboral",
                            "descanso remunerado", "edad de pension", "licencia de conduccion"]),
    ("Infancia", ["para ninos", "infantil", "infantiles", "la banda de andy", "kids", "cuentos para ninos",
                  "vacaciones recreativas", "planes para ninos", "bibliovacaciones"]),
    ("Deporte", ["futbol", "partido", "partidos", "liga betplay", "dimayor", "gol", "millonarios", "santa fe",
                 "patriotas", "boyaca chico", "real cundinamarca", "internacional de bogota", "inter bogota", "copa betplay",
                 "torneo betplay", "liga femenina", "fedetejo", "superliga de microfutbol", "llaneros", "deportes tolima", "atletico huila", "fortaleza",
                 "seleccion colombia", "ciclismo", "ciclista", "vuelta a colombia", "tour colombia",
                 "futbol de salon", "microfutbol", "futsal", "tejo", "atleta", "campeon", "juegos nacionales",
                 "mindeporte", "coleo", "superliga", "liga betplay futsal", "idrd", "indeportes", "idermeta",
                 "inderhuila", "imdri"]),
    ("Educación", ["colegio", "colegios", "universidad", "universidades", "docente", "docentes", "maestro",
                   "maestros", "icfes", "saber 11", "icetex", "sena", "matriculas", "biblioteca",
                   "estudiantes", "educacion", "jovenes a la e", "atenea", "admisiones", "cupos escolares", "saber 11",
                   "calendario escolar"]),
    ("Etnias y pueblos", ["indigena", "indigenas", "afrocolombiano", "afrocolombianos", "afro", "raizal",
                          "rrom", "resguardo", "cabildo", "pueblo indigena", "onic", "opiac", "muisca", "muiscas", "pijao", "crit",
                          "crihu", "comunidades negras", "palenquero"]),
    ("Música", ["concierto", "conciertos", "cantante", "cantantes", "orquesta", "salsa", "joropo", "bambuco",
                "musica", "album", "cancion", "rock al parque", "festival folclorico", "musico", "musicos",
                "salsa al parque", "joropo al parque", "estereo picnic", "gira", "tour", "preventa", "boletas", "bambuco",
                "vallenato", "leyenda vallenata", "petronio alvarez", "festival de musica"]),
    ("Cultura", ["cine", "pelicula", "teatro", "libro", "literatura", "museo", "exposicion", "patrimonio",
                 "artesania", "artesanos", "tradicion", "gastronomia", "danza", "carnaval", "aguinaldo",
                 "filbo", "novena", "cultura", "cultural", "feria", "ferias y fiestas", "fiestas patronales", "festival",
                 "negros y blancos", "feria de las flores", "silleteros", "feria de cali", "feria de manizales",
                 "noche de velitas", "dia de las velitas", "ano viejo", "reinado", "comparsas", "desfile"]),
    ("Turismo", ["turismo", "turistas", "turistico", "viajar", "viaje", "destino", "destinos", "que hacer",
                 "planes", "parque natural", "parques nacionales", "temporada", "hotel", "hoteles", "ruta",
                 "senderismo", "avistamiento", "cano cristales", "parque nacional natural", "temporada turistica",
                 "terminal de transporte", "planes cerca", "pueblos cerca", "puente festivo", "termales",
                 "alumbrado", "alumbrados", "pueblos patrimonio", "ecoturismo", "vacaciones", "tarifas parques",
                 "cormacarena", "laguna de guatavita", "chingaza", "el cocuy", "iguaque", "sumapaz", "tatacoa",
                 "villa de leyva", "guatavita", "cruceros", "glamping", "escapadas", "aviturismo", "ocupacion hotelera"]),
    # Línea de naturaleza visual y campo (16 dic 2026). En la web se publica según la guía de ejes
    # (Región/ambiente, Turismo o Educación); aquí es un eje de detección.
    ("Naturaleza y campo", ["naturaleza", "biodiversidad", "fauna", "fauna silvestre", "flora", "especies",
                            "endemica", "endemicas", "endemico", "aves", "avistamiento de aves", "pajareo",
                            "global big day", "october big day", "ebird", "migratorias", "jaguar", "oso de anteojos",
                            "oso andino", "danta", "delfin rosado", "condor", "frailejon", "frailejones", "paramo",
                            "paramos", "humedal", "humedales", "laguna", "lagunas", "cascada", "cascadas",
                            "deforestacion", "reserva natural", "area protegida", "rescate de fauna", "trafico de fauna",
                            "animales", "mascotas", "maltrato animal", "esterilizacion", "adopcion",
                            "ley angel", "campesinos", "agro", "agricultura", "cosecha", "cafe", "cafeteros",
                            "precio del cafe", "arroz", "ganaderia", "ganaderos", "aftosa", "ica", "aunap", "veda",
                            "subienda", "pesca", "sipsa", "corabastos", "precios de los alimentos", "agroexpo",
                            "idpyba", "humboldt", "sinchi", "ideam", "orquideas", "palma de cera", "guayacanes"]),
]

LUGARES = {
    "Bogotá": ["bogota", "bogotanos", "millonarios", "santa fe", "inter bogota", "el campin", "usaquen", "suba", "kennedy", "engativa", "bosa", "ciudad bolivar",
               "chapinero", "fontibon", "teusaquillo", "usme", "sumapaz"],
    "Cundinamarca": ["cundinamarca", "soacha", "zipaquira", "fusagasuga", "girardot", "facatativa", "chia",
                     "mosquera", "madrid cundinamarca", "funza", "la calera", "guatavita", "villeta", "tocancipa", "chingaza", "sumapaz"],
    "Boyacá": ["boyaca", "boyacense", "tunja", "duitama", "sogamoso", "chiquinquira", "villa de leyva", "paipa",
               "nobsa", "raquira", "sutamarchan", "mongui", "aquitania", "el cocuy", "chita", "iguaque", "comfaboy", "irdet"],
    "Meta": ["del meta", "el meta", "llaneros", "sikuani", "villavicencio", "acacias", "puerto lopez", "puerto gaitan", "granada meta",
             "la macarena", "cano cristales", "restrepo meta", "cumaral", "via al llano", "cofrem", "idermeta"],
    "Casanare": ["casanare", "yopal", "aguazul", "paz de ariporo", "tauramena", "villanueva casanare", "orocue", "comfacasanare", "indercas", "casanare joven"],
    "Arauca": ["arauca", "tame", "saravena", "arauquita", "fortul", "cravo norte", "comfiar"],
    "Vichada": ["vichada", "puerto carreno", "cumaribo"],
    "Guainía": ["guainia", "inirida"],
    "Guaviare": ["guaviare", "san jose del guaviare"],
    "Vaupés": ["vaupes", "mitu"],
    "Amazonas": ["amazonas", "leticia", "puerto narino", "cafamaz"],
    "Putumayo": ["putumayo", "mocoa", "puerto asis", "orito", "sibundoy", "leguizamo"],
    "Caquetá": ["caqueta", "florencia caqueta", "san vicente del caguan", "cartagena del chaira"],
    "Huila": ["huila", "huilense", "neiva", "pitalito", "garzon", "san agustin", "la plata huila", "tatacoa", "villavieja", "comfamiliar huila", "inderhuila"],
    "Tolima": ["tolima", "tolimense", "ibague", "espinal", "melgar", "mariquita", "chaparral", "libano",
               "honda tolima", "herveo", "carmen de apicala", "la linea", "cajamarca", "comfatolima", "indeportes tolima"],
}

PATROCINADO = ["patrocinado", "publirreportaje", "contenido de marca", "en alianza con"]

PARADAS = set("""de la el los las un una unos unas y o a en con por para del al se su sus lo le les que como
mas pero sin sobre entre este esta estos estas ya ha han es son fue ser tiene tienen hasta desde
cuando donde cual cuales nuevo nueva nuevos nuevas hoy este asi esto""".split())


def norm(t):
    t = unicodedata.normalize("NFKD", t.lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9 ]+", " ", t)


def contiene(texto_norm, claves):
    n = " " + " ".join(texto_norm.split()) + " "
    return any(f" {k} " in n for k in claves)


def tokens(t):
    """Palabras propias del titular, cortadas a 5 letras para juntar pago/pagos, subsidio/subsidios."""
    return {w[:5] for w in norm(t).split() if len(w) >= 4 and w not in PARADAS}


# Consultas de plan que contienen palabras de servicio ("puente festivo") pero son turismo.
TURISMO_PRIMERO = ["planes cerca", "pueblos cerca", "que hacer en", "planes para el puente", "escapadas",
                   "pueblos bonitos", "destinos para"]


def eje_de(titulo):
    n = norm(titulo)
    if contiene(n, TURISMO_PRIMERO) and not contiene(n, dict(EJES)["Elecciones"]):
        return "Turismo"
    for eje, claves in EJES:
        if contiene(n, claves):
            return eje
    return None


def lugares_de(titulo):
    n = norm(titulo)
    return [lugar for lugar, claves in LUGARES.items() if contiene(n, claves)]


def similares(a, b, minimo=0.0):
    """Dos titulares hablan de lo mismo si comparten varias palabras propias."""
    comun = len(a & b)
    if comun < 2:
        return False
    j = comun / len(a | b)
    if comun == 2:
        return j >= max(minimo, 0.5)
    if comun == 3:
        return j >= max(minimo, 0.25)
    return j >= minimo


def descargar(url, timeout=40):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


MESES_ES = {"ene": "Jan", "feb": "Feb", "mar": "Mar", "abr": "Apr", "may": "May", "jun": "Jun", "jul": "Jul",
            "ago": "Aug", "sep": "Sep", "oct": "Oct", "nov": "Nov", "dic": "Dec"}
DIAS_ES = {"lun": "Mon", "mar": "Tue", "mié": "Wed", "mie": "Wed", "jue": "Thu", "vie": "Fri", "sáb": "Sat",
           "sab": "Sat", "dom": "Sun"}


def fecha(texto):
    if not texto:
        return None
    texto = texto.strip()
    # Algunos feeds traen meses y días en español ("16 Dic 2026"): se pasan a inglés.
    partes = texto.replace(",", " , ").split()
    partes = [MESES_ES.get(w.lower()[:3], w) if w[:1].isalpha() and i > 0 else DIAS_ES.get(w.lower()[:3], w)
              for i, w in enumerate(partes)]
    texto = " ".join(partes).replace(" , ", ", ")
    try:
        d = parsedate_to_datetime(texto)
    except (TypeError, ValueError):
        try:
            d = datetime.fromisoformat(texto.replace("Z", "+00:00"))
        except ValueError:
            return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d


def leer_feed(datos):
    """Devuelve [(titulo, url, datetime_o_None, categorias)] de un RSS o Atom."""
    try:
        raiz = ET.fromstring(datos)
    except ET.ParseError:
        # Algunos feeds traen "&" sin escapar: se corrige y se intenta otra vez.
        texto = datos.decode("utf-8", "replace")
        texto = re.sub(r"&(?!(?:[a-zA-Z]+|#\d+|#x[0-9a-fA-F]+);)", "&amp;", texto)
        raiz = ET.fromstring(texto.encode("utf-8"))
    salida = []
    for it in raiz.iter():
        if it.tag.split("}")[-1] not in ("item", "entry"):
            continue
        titulo = url = f = None
        cats = []
        for h in it:
            e = h.tag.split("}")[-1]
            if e == "title":
                titulo = (h.text or "").strip()
            elif e == "link":
                url = (h.text or "").strip() or h.attrib.get("href")
            elif e in ("pubDate", "published", "updated", "date") and f is None:
                f = fecha(h.text)
            elif e == "category":
                cats.append((h.text or h.attrib.get("term") or "").strip())
        if titulo and url:
            salida.append((titulo, url, f, cats))
    return salida


def json_get(url):
    return json.loads(descargar(url).decode("utf-8"))


def notas_del_sitio():
    desde = (datetime.now(timezone.utc) - timedelta(days=14)).strftime("%Y-%m-%dT%H:%M:%S")
    url = f"{SITIO}/wp-json/wp/v2/posts?per_page=100&after={desde}&_fields=id,link,title,date&orderby=date"
    try:
        return [(re.sub("<[^>]+>", "", p["title"]["rendered"]), p["link"], p["date"]) for p in json_get(url)]
    except Exception as e:  # noqa: BLE001
        print(f"No se pudieron leer las notas del sitio: {e}")
        return None


def buscar_en_sitio(titulo):
    t = sorted(tokens(titulo), key=len, reverse=True)[:4]
    if not t:
        return []
    q = urllib.parse.quote(" ".join(t))
    try:
        datos = json_get(f"{SITIO}/wp-json/wp/v2/posts?search={q}&per_page=5&_fields=id,link,title,date")
    except Exception:  # noqa: BLE001
        return []
    return [(re.sub("<[^>]+>", "", p["title"]["rendered"]), p["link"], p["date"][:10]) for p in datos]


def agrupar(entradas):
    temas = []
    for e in sorted(entradas, key=lambda x: x["fecha"]):
        e["tokens"] = tokens(e["titulo"])
        for t in temas:
            if any(similares(e["tokens"], o["tokens"], 0.7 if o["medio"] == e["medio"] else 0.0)
                   for o in t["entradas"]):
                t["entradas"].append(e)
                break
        else:
            temas.append({"entradas": [e]})
    for t in temas:
        titulos = [e["titulo"] for e in t["entradas"]]
        ejes = [x for x in (eje_de(x) for x in titulos) if x]
        t["eje"] = min(ejes, key=[n for n, _ in EJES].index) if ejes else None
        t["lugares"] = sorted({lg for x in titulos for lg in lugares_de(x)})
        t["medios"] = sorted({e["medio"] for e in t["entradas"]})
        t["oficial"] = any(e["tipo"] == "oficial" for e in t["entradas"])
        t["patrocinado"] = any(contiene(norm(" ".join(e["cats"]) + " " + e["titulo"]), PATROCINADO)
                               for e in t["entradas"])
        t["titulo"] = t["entradas"][0]["titulo"]
    return temas


# Turismo y ferias y fiestas están abiertos a todo el país (decisión del 16 de diciembre de 2026):
# el Carnaval de Barranquilla o el de Negros y Blancos entran aunque estén fuera de la cobertura.
EJES_PAIS = ("Turismo", "Cultura", "Música")
FIESTAS_PAIS = ["carnaval", "feria", "festival", "fiestas", "negros y blancos", "silleteros", "reinado",
                "noche de velitas", "dia de las velitas", "ano viejo", "novena", "semana santa", "leyenda vallenata",
                "petronio alvarez", "desfile", "comparsas", "alumbrado"]


def relevante(t):
    """Entra lo que tiene lugar de la cobertura, el servicio nacional y lo que cubren varios medios."""
    if t["patrocinado"]:
        return False
    if t["lugares"]:
        return True
    if t["eje"] in ("Servicio ciudadano", "Elecciones"):
        return True
    if t["eje"] in ("Turismo", "Naturaleza y campo"):
        return True
    if t["eje"] in EJES_PAIS and contiene(norm(t["titulo"]), FIESTAS_PAIS):
        return True
    return t["eje"] is not None and len(t["medios"]) >= 2


def leer_pagina(url, prefijo):
    """Titulares de una sección sin feed: enlaces que empiezan por el prefijo, con fecha si la hay."""
    import html as _html
    h = descargar(url).decode("utf-8", "replace")
    fechas = {}
    for bloque in re.findall(r"<script[^>]+ld\+json[^>]*>(.*?)</script>", h, re.S):
        for u, f in re.findall(r'"url"\s*:\s*"([^"]+)"[^{}]*?"datePublished"\s*:\s*"([^"]+)"', bloque):
            fechas[u] = f
        for f, u in re.findall(r'"datePublished"\s*:\s*"([^"]+)"[^{}]*?"url"\s*:\s*"([^"]+)"', bloque):
            fechas.setdefault(u, f)
    textos = {}
    for u, t in re.findall(r'<a[^>]+href="(%s[^"#?]+)"[^>]*>(.*?)</a>' % re.escape(prefijo), h, re.S):
        t = " ".join(_html.unescape(re.sub(r"<[^>]+>", " ", t)).split())
        if len(t) > len(textos.get(u, "")):
            textos[u] = t
    salida, vistos_url = [], set()
    for u, titulo in textos.items():
        if len(titulo) < 15:
            slug = u.rstrip("/").rsplit("/", 1)[-1]
            slug = re.sub(r"-[a-z]{2}\d{2}$", "", slug)
            titulo = slug.replace("-", " ").capitalize()
        vistos_url.add(u)
        f = fecha(fechas[u]) if u in fechas else datetime.now(timezone.utc)
        salida.append((titulo, u, f, []))
    return salida


TENDENCIAS_URL = "https://trends.google.com/trending/rss?geo=CO"
HT = "{https://trends.google.com/trending/rss}"


def leer_tendencias():
    """Búsquedas en tendencia en Colombia (Google Trends, últimas horas): término, tráfico y noticias."""
    raiz = ET.fromstring(descargar(TENDENCIAS_URL))
    salida = []
    for it in raiz.iter("item"):
        noticias = [((n.findtext(f"{HT}news_item_title") or "").strip(),
                     (n.findtext(f"{HT}news_item_url") or "").strip(),
                     (n.findtext(f"{HT}news_item_source") or "").strip())
                    for n in it.findall(f"{HT}news_item")]
        salida.append({"termino": (it.findtext("title") or "").strip(),
                       "trafico": (it.findtext(f"{HT}approx_traffic") or "").strip(),
                       "fecha": fecha(it.findtext("pubDate") or ""),
                       "noticias": noticias})
    return salida


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--horas", type=int, default=24)
    ap.add_argument("--sin-estado", action="store_true")
    args = ap.parse_args()

    ahora = datetime.now(timezone.utc)
    limite = ahora - timedelta(hours=args.horas)
    vistos = {} if args.sin_estado or not VISTOS.exists() else json.loads(VISTOS.read_text(encoding="utf-8"))

    entradas, fallos = [], []
    for nombre, url, tipo in FUENTES:
        try:
            datos = leer_feed(descargar(url))
        except Exception as e:  # noqa: BLE001
            fallos.append(f"{nombre}: {type(e).__name__} {str(e)[:80]}")
            continue
        n = 0
        for titulo, enlace, f, cats in datos:
            if f is None or f < limite or enlace in vistos:
                continue
            entradas.append({"medio": nombre, "tipo": tipo, "titulo": titulo, "url": enlace, "fecha": f,
                             "cats": cats})
            n += 1
        print(f"{nombre}: {len(datos)} en el feed, {n} nuevas en la ventana")

    for nombre, url, prefijo, tipo in PAGINAS:
        try:
            datos = leer_pagina(url, prefijo)
        except Exception as e:  # noqa: BLE001
            fallos.append(f"{nombre}: {type(e).__name__} {str(e)[:80]}")
            continue
        n = 0
        for titulo, enlace, f, cats in datos:
            if f is None or f < limite or enlace in vistos:
                continue
            entradas.append({"medio": nombre, "tipo": tipo, "titulo": titulo, "url": enlace, "fecha": f, "cats": cats})
            n += 1
        print(f"{nombre}: {len(datos)} en la página, {n} nuevas en la ventana")

    try:
        tendencias = leer_tendencias()
    except Exception as e:  # noqa: BLE001
        tendencias = []
        fallos.append(f"Google Trends: {type(e).__name__} {str(e)[:80]}")

    temas = agrupar(entradas)
    candidatos = [t for t in temas if relevante(t)]
    orden_eje = {n: i for i, (n, _) in enumerate(EJES)}
    candidatos.sort(key=lambda t: (orden_eje.get(t["eje"], 99) if t["eje"] in ("Servicio ciudadano", "Elecciones") else 50,
                                   -len(t["medios"]),
                                   -max(e["fecha"] for e in t["entradas"]).timestamp()))

    # ¿Ya está en canaltrece.com.co?
    propias = notas_del_sitio()
    for t in candidatos:
        t["existe"] = []
        if propias:
            for titulo, link, f in propias:
                if any(similares(e["tokens"], tokens(titulo)) for e in t["entradas"]):
                    t["existe"].append((titulo, link, f[:10]))
    for t in candidatos[:25]:
        if not t["existe"]:
            t["existe"] = [x for x in buscar_en_sitio(t["titulo"])
                           if similares(t["entradas"][0]["tokens"], tokens(x[0]))]
            t["por_busqueda"] = True

    hora = ahora.astimezone(BOGOTA)
    L = [f"# Feeds Canal Trece · {hora:%Y-%m-%d %H:%M} (hora Bogotá)", ""]
    L.append(f"Ventana: últimas {args.horas} h. Entradas nuevas: {len(entradas)}. Temas: {len(temas)} "
             f"({len(candidatos)} relevantes para la cobertura). Solo titulares y enlaces: los datos se "
             "verifican en la fuente primaria al producir. Eje y lugar son una propuesta por palabras.")
    L += ["", "## Tendencias de búsqueda en Colombia (Google Trends)", "",
          "Lo que la gente está buscando ahora. Tráfico aproximado de Google; el eje y el lugar son una propuesta.", "",
          "| Búsqueda | Tráfico | Eje probable | Lugar | ¿Ya en canaltrece.com.co? | Noticia de referencia |",
          "|---|---|---|---|---|---|"]
    for tr in tendencias:
        texto_tr = tr["termino"] + " " + " ".join(n[0] for n in tr["noticias"][:3])
        eje_tr = eje_de(texto_tr) or "—"
        lug_tr = ", ".join(sorted(set(lugares_de(texto_tr)))) or "—"
        tt = set(tokens(tr["termino"]))
        hallado = [x for x in buscar_en_sitio(tr["termino"])
                   if tt and len(tt & set(tokens(x[0]))) >= min(2, len(tt))][:1]
        marca_tr = f"Parecida: [{hallado[0][0][:45]}]({hallado[0][1]}) {hallado[0][2]}" if hallado else "No encontrado"
        ref = f"[{tr['noticias'][0][0][:70].replace('|', '/')}]({tr['noticias'][0][1]}) ({tr['noticias'][0][2]})" if tr["noticias"] else "—"
        L.append(f"| {tr['termino'].replace('|', '/')} | {tr['trafico']} | {eje_tr} | {lug_tr} | {marca_tr} | {ref} |")
    if not tendencias:
        L.append("| (no se pudo leer Google Trends en esta corrida) | | | | | |")
    L += ["", "## Radar", "", "| Tema | Eje probable | Lugar | Medios | Oficial | ¿Ya en canaltrece.com.co? | Enlaces |",
          "|---|---|---|---|---|---|---|"]
    for t in candidatos[:45]:
        if t["existe"]:
            marca = "; ".join(f"[{x[0][:50]}]({x[1]}) {x[2]}" for x in t["existe"][:2])
            marca = ("Parecida (buscador): " if t.get("por_busqueda") else "Parecida: ") + marca
        else:
            marca = "No encontrado"
        enl = " · ".join(f"[{e['medio']}]({e['url']}) {e['fecha'].astimezone(BOGOTA):%H:%M}" for e in t["entradas"][:4])
        L.append(f"| {t['titulo'][:90].replace('|', '/')} | {t['eje'] or ('Región' if t['lugares'] else 'Nacional')} | "
                 f"{', '.join(t['lugares']) or '—'} | {len(t['medios'])} | {'sí' if t['oficial'] else 'no'} | "
                 f"{marca} | {enl} |")
    patro = sum(1 for t in temas if t["patrocinado"])
    L += ["", f"Fuera de la cobertura o sin eje (no listados): {len(temas) - len(candidatos) - patro} temas. "
          f"Patrocinados descartados: {patro}.", "", "## No se pudo leer", ""]
    L += [f"- {f}" for f in fallos] or ["- Nada: todos los feeds abrieron."]
    L += ["", f"Lectura manual (sin feed o bloqueados): {MANUALES}.", ""]
    texto = "\n".join(L)

    INFORMES.mkdir(exist_ok=True)
    salud = INFORMES / "salud-fuentes.log"
    previas = salud.read_text(encoding="utf-8").splitlines() if salud.exists() else []
    nuevas = [f"{hora:%Y-%m-%d %H:%M} | {f}" for f in fallos] or [f"{hora:%Y-%m-%d %H:%M} | todas las fuentes abrieron"]
    salud.write_text("\n".join((previas + nuevas)[-600:]) + "\n", encoding="utf-8")
    (INFORMES / "ultimo.md").write_text(texto, encoding="utf-8")
    (INFORMES / f"{hora:%Y-%m-%d_%H%M}.md").write_text(texto, encoding="utf-8")
    for p in sorted(INFORMES.glob("20*.md"))[:-20]:
        p.unlink()

    if not args.sin_estado:
        for e in entradas:
            vistos[e["url"]] = e["fecha"].strftime("%Y-%m-%d")
        corte = (ahora - timedelta(days=10)).strftime("%Y-%m-%d")
        vistos = {u: d for u, d in vistos.items() if d >= corte}
        VISTOS.write_text(json.dumps(vistos, ensure_ascii=False, indent=0), encoding="utf-8")
    print(f"Informe: informes/ultimo.md · {len(candidatos)} temas relevantes · fallos: {len(fallos)}")


if __name__ == "__main__":
    main()
