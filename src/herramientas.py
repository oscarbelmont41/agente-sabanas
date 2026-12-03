"""
Herramientas del agente.

| Herramienta               | Tipo                         | Nivel | ¿Aprobación? |
|---------------------------|------------------------------|-------|--------------|
| analizar_sabana           | PROPIA (pandas, local)       | 1     | No           |
| geolocalizar_antena       | Servicio externo (Nominatim) | 1     | No           |
| consultar_docs_langchain  | Servicio externo por MCP     | 1     | No           |
| guardar_en_sheets         | Servicio externo (Sheets)    | 3     | SÍ           |

Nivel 1 = solo lectura. Nivel 3 = escribe fuera del sistema -> espera a una persona.
Cada herramienta valida sus argumentos y regresa un texto de error legible
(nunca una excepción cruda), para que el modelo pueda corregirse.
"""

import asyncio
import re
from datetime import datetime
from pathlib import Path

import pandas as pd
import requests
from langchain_core.tools import tool

from . import config

COLUMNAS = ["Telefono", "Tipo", "Numero A", "Numero B", "Fecha", "Hora",
            "Durac. Seg.", "IMEI", "LATITUD", "LONGITUD", "Azimuth"]
MINIMAS = {"Tipo", "Numero A", "Numero B", "Fecha", "Hora"}
EXTENSIONES = {".xlsx", ".xls", ".csv"}


# ---------------------------------------------------------------------------
# 1. HERRAMIENTA PROPIA: analizar_sabana
# ---------------------------------------------------------------------------
def _ruta_segura(nombre_archivo: str) -> Path:
    """Solo se permiten archivos dentro de datos/ (evita leer cualquier ruta)."""
    if not nombre_archivo or not nombre_archivo.strip():
        raise ValueError("No indicaste el archivo. Ejemplo: sabana_sintetica_5500001234.xlsx")
    ruta = (config.DATOS_DIR / Path(nombre_archivo.strip()).name).resolve()
    if ruta.parent != config.DATOS_DIR.resolve():
        raise ValueError("Ruta no permitida: solo se leen archivos de la carpeta datos/.")
    if ruta.suffix.lower() not in EXTENSIONES:
        raise ValueError(f"Extensión no soportada ({ruta.suffix}). Usa .xlsx o .csv.")
    if not ruta.exists():
        disponibles = ", ".join(sorted(p.name for p in config.DATOS_DIR.glob("*.xls*")))
        raise ValueError(f"No existe '{ruta.name}'. Archivos disponibles: {disponibles}")
    return ruta


def _leer_sabana(ruta: Path) -> pd.DataFrame:
    """Lee la sábana y detecta el renglón de encabezados aunque venga desplazado."""
    crudo = (pd.read_csv(ruta, header=None, dtype=str) if ruta.suffix == ".csv"
             else pd.read_excel(ruta, header=None, dtype=str))
    fila = None
    for i in range(min(len(crudo), 150)):
        valores = {str(v).strip() for v in crudo.iloc[i].tolist()}
        if MINIMAS <= valores:
            fila = i
            break
    if fila is None:
        raise ValueError("El archivo no tiene el formato de una sábana de llamadas "
                         f"(faltan columnas: {', '.join(sorted(MINIMAS))}).")
    df = crudo.iloc[fila + 1:].copy()
    df.columns = [str(c).strip() for c in crudo.iloc[fila]]
    df = df.dropna(how="all")
    df = df[df["Tipo"] != "Tipo"]                      # encabezados repetidos
    df["Fecha"] = pd.to_datetime(df["Fecha"], errors="coerce")
    df["Durac. Seg."] = pd.to_numeric(df.get("Durac. Seg."), errors="coerce")
    df["hora_n"] = pd.to_numeric(df["Hora"].astype(str).str[:2], errors="coerce")
    return df


def analizar_sabana_fn(nombre_archivo: str, top: int = 5) -> str:
    try:
        top = max(1, min(int(top), 20))
        df = _leer_sabana(_ruta_segura(nombre_archivo))
    except (ValueError, TypeError) as e:
        return f"ERROR analizar_sabana: {e}"
    except Exception as e:  # archivo dañado, etc.
        return f"ERROR analizar_sabana: no se pudo leer el archivo ({type(e).__name__})."
    if df.empty:
        return "ERROR analizar_sabana: la sábana no tiene registros."

    objetivo = df["Telefono"].mode().iat[0] if "Telefono" in df else "desconocido"
    comunic = df[~df["Tipo"].str.contains("DATOS", na=False)]
    contraparte = comunic.apply(
        lambda r: r["Numero B"] if r["Numero A"] == objetivo else r["Numero A"], axis=1)
    top_contactos = contraparte.value_counts().head(top)

    lineas = [
        f"Número objetivo: {objetivo}",
        f"Registros: {len(df)} | Periodo: {df['Fecha'].min():%Y-%m-%d} a {df['Fecha'].max():%Y-%m-%d}",
        f"Fechas inválidas: {int(df['Fecha'].isna().sum())}",
        "Registros por tipo: " + ", ".join(f"{k}={v}" for k, v in df["Tipo"].value_counts().items()),
        f"Top {top} contactos (voz+mensajes): " +
        ", ".join(f"{n} ({c})" for n, c in top_contactos.items()),
    ]
    if "IMEI" in df:
        imeis = df.dropna(subset=["IMEI"]).groupby("IMEI")["Fecha"].agg(["min", "max", "count"])
        if len(imeis) > 1:
            lineas.append("ALERTA cambio de equipo (IMEI): " + "; ".join(
                f"{i} del {r['min']:%Y-%m-%d} al {r['max']:%Y-%m-%d} ({r['count']} reg.)"
                for i, r in imeis.sort_values("min").iterrows()))
        else:
            lineas.append(f"IMEI único: {imeis.index[0] if len(imeis) else 'sin dato'}")
    if {"LATITUD", "LONGITUD"} <= set(df.columns):
        geo = df.dropna(subset=["LATITUD", "LONGITUD"])
        sin = len(df) - len(geo)
        noche = geo[(geo["hora_n"] < 7) | (geo["hora_n"] >= 22)]
        dia = geo[(geo["hora_n"] >= 9) & (geo["hora_n"] < 18)]
        def moda(d):
            if d.empty:
                return "sin dato"
            (la, lo), n = next(iter(d.groupby(["LATITUD", "LONGITUD"]).size()
                                    .sort_values(ascending=False).items()))
            return f"{la} {lo} ({n} reg.)"
        lineas += [f"Registros sin coordenadas: {sin} ({sin / len(df):.0%})",
                   f"Antena más frecuente de NOCHE (22-07 h, posible domicilio): {moda(noche)}",
                   f"Antena más frecuente de DÍA (09-18 h, posible trabajo): {moda(dia)}"]
    return "\n".join(lineas)


@tool
def analizar_sabana(nombre_archivo: str, top: int = 5) -> str:
    """Analiza una sábana de llamadas (CDR) de la carpeta datos/.

    Úsala SIEMPRE que el usuario pida analizar, resumir o encontrar patrones en una
    sábana: contactos más frecuentes, periodo, tipos de registro, cambios de IMEI y
    antenas más frecuentes de día y de noche.

    Args:
        nombre_archivo: nombre del archivo dentro de datos/, p. ej. "sabana_sintetica_5500001234.xlsx".
        top: cuántos contactos frecuentes listar (1 a 20).
    """
    return analizar_sabana_fn(nombre_archivo, top)


# ---------------------------------------------------------------------------
# 2. SERVICIO EXTERNO (HTTP): geolocalizar_antena con OpenStreetMap Nominatim
# ---------------------------------------------------------------------------
_DMS = re.compile(r"(\d+)°\s*(\d+)'\s*([\d.]+)\s*([NSEW])")


def a_decimal(valor: str) -> float:
    """Convierte '19°25'12.34N"' o '19.42' a grados decimales."""
    valor = str(valor).strip()
    m = _DMS.search(valor.upper())
    if m:
        g, mi, s, h = m.groups()
        dec = int(g) + int(mi) / 60 + float(s) / 3600
        return -dec if h in "SW" else dec
    return float(valor)  # ValueError si no es número


def geolocalizar_antena_fn(latitud: str, longitud: str) -> str:
    try:
        lat, lon = a_decimal(latitud), a_decimal(longitud)
    except (ValueError, TypeError):
        return "ERROR geolocalizar_antena: coordenadas mal formadas. Usa 19°25'12.34N\" o 19.42."
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return "ERROR geolocalizar_antena: coordenadas fuera de rango."
    try:
        r = requests.get(
            "https://nominatim.openstreetmap.org/reverse",
            params={"lat": lat, "lon": lon, "format": "jsonv2", "zoom": 16},
            headers={"User-Agent": "agente-sabanas-curso-intel/1.0"}, timeout=10)
        r.raise_for_status()
        datos = r.json()
    except requests.RequestException as e:
        return f"ERROR geolocalizar_antena: el servicio externo no respondió ({type(e).__name__}). Intenta más tarde."
    if "error" in datos:
        return f"Sin resultado para ({lat:.5f}, {lon:.5f}): {datos['error']}"
    a = datos.get("address", {})
    zona = ", ".join(x for x in [a.get("suburb") or a.get("neighbourhood"),
                                 a.get("city_district") or a.get("borough"),
                                 a.get("city") or a.get("town"), a.get("state")] if x)
    return f"({lat:.5f}, {lon:.5f}) -> {zona or datos.get('display_name', 'sin nombre')}"


@tool
def geolocalizar_antena(latitud: str, longitud: str) -> str:
    """Convierte las coordenadas de una antena en colonia, alcaldía y ciudad (OpenStreetMap).

    Úsala cuando el usuario quiera saber DÓNDE está una antena, por ejemplo la antena
    más frecuente de noche que reporta analizar_sabana.

    Args:
        latitud: latitud tal como viene en la sábana (19°25'12.34N") o decimal (19.42).
        longitud: longitud tal como viene en la sábana (99°08'10.00W") o decimal (-99.13).
    """
    return geolocalizar_antena_fn(latitud, longitud)


# ---------------------------------------------------------------------------
# 3. SERVICIO EXTERNO POR MCP: documentación de LangChain (servidor público)
# ---------------------------------------------------------------------------
async def _llamar_mcp(pregunta: str) -> str:
    from langchain_mcp_adapters.client import MultiServerMCPClient  # import tardío
    cliente = MultiServerMCPClient(
        {"docs_langchain": {"transport": "streamable_http", "url": config.MCP_URL}})
    herramientas = await cliente.get_tools()          # el servidor dice qué ofrece
    if not herramientas:
        return "ERROR MCP: el servidor no publicó herramientas."
    buscar = next((t for t in herramientas if "search" in t.name.lower()), herramientas[0])
    resultado = await buscar.ainvoke({"query": pregunta})
    return str(resultado)


def consultar_docs_langchain_fn(pregunta: str) -> str:
    if not pregunta or len(pregunta.strip()) < 3:
        return "ERROR consultar_docs_langchain: escribe una pregunta concreta."
    try:
        texto = asyncio.run(_llamar_mcp(pregunta.strip()[:300]))
    except Exception as e:
        return f"ERROR consultar_docs_langchain: el servidor MCP no respondió ({type(e).__name__})."
    return texto[:3000] + ("\n...[recortado]" if len(texto) > 3000 else "")


@tool
def consultar_docs_langchain(pregunta: str) -> str:
    """Busca en la documentación oficial de LangChain/LangGraph mediante un servidor MCP en línea.

    Úsala SOLO para preguntas técnicas sobre cómo funciona este agente o sus librerías
    (LangGraph, checkpointer, interrupt, herramientas). No la uses para analizar sábanas.

    Args:
        pregunta: la pregunta técnica, en pocas palabras.
    """
    return consultar_docs_langchain_fn(pregunta)


# ---------------------------------------------------------------------------
# 4. SERVICIO EXTERNO (escritura): guardar_en_sheets  -> NIVEL 3, requiere aprobación
# ---------------------------------------------------------------------------
def guardar_en_sheets_fn(titulo: str, resumen: str) -> str:
    if not titulo or not resumen or not resumen.strip():
        return "ERROR guardar_en_sheets: faltan el título o el resumen."
    if len(resumen) > 5000:
        return "ERROR guardar_en_sheets: el resumen es demasiado largo (máx. 5000 caracteres)."
    if not (config.GOOGLE_SA_JSON and config.SHEET_ID):
        return "ERROR guardar_en_sheets: falta configurar GOOGLE_SERVICE_ACCOUNT_JSON y GOOGLE_SHEET_ID en .env."
    try:
        import gspread
        hoja = gspread.service_account(filename=config.GOOGLE_SA_JSON).open_by_key(config.SHEET_ID).sheet1
        hoja.append_row([datetime.now().strftime("%Y-%m-%d %H:%M"), titulo[:100], resumen.strip()])
    except FileNotFoundError:
        return "ERROR guardar_en_sheets: no se encontró el archivo de la cuenta de servicio."
    except Exception as e:
        return f"ERROR guardar_en_sheets: Google Sheets rechazó la escritura ({type(e).__name__})."
    return f"Guardado en Google Sheets: '{titulo[:100]}'."


@tool
def guardar_en_sheets(titulo: str, resumen: str) -> str:
    """Guarda el resumen de un análisis como un renglón nuevo en la hoja de Google Sheets del caso.

    Úsala SOLO cuando el usuario pida explícitamente guardar o registrar el resultado.
    Esta acción escribe fuera del sistema y SIEMPRE requiere aprobación humana.

    Args:
        titulo: título corto del registro, p. ej. "Análisis 5500001234".
        resumen: texto del resumen a guardar (máx. 5000 caracteres).
    """
    return guardar_en_sheets_fn(titulo, resumen)


HERRAMIENTAS = [analizar_sabana, geolocalizar_antena, consultar_docs_langchain, guardar_en_sheets]
NIVEL = {"analizar_sabana": 1, "geolocalizar_antena": 1,
         "consultar_docs_langchain": 1, "guardar_en_sheets": 3}
