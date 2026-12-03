"""Carga de configuración desde .env. Ninguna llave vive en el código."""

import os
from pathlib import Path

from dotenv import load_dotenv

RAIZ = Path(__file__).resolve().parent.parent
load_dotenv(RAIZ / ".env")

DATOS_DIR = RAIZ / "datos"
MEMORIA_DB = RAIZ / "memoria_agente.sqlite"            # corto plazo: checkpointer (en .gitignore)
MEMORIA_LARGO_PLAZO = RAIZ / "memoria_largo_plazo.sqlite"  # largo plazo: store (en .gitignore)

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.1-flash-lite")

# Proveedor del modelo gratuito: "groq" o "gemini"
PROVEEDOR = os.getenv("PROVEEDOR", "groq").lower()
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
GROQ_MODEL = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")
MODELO = GROQ_MODEL if PROVEEDOR == "groq" else GEMINI_MODEL

# Google Sheets (cuenta de servicio con permiso SOLO sobre la hoja del proyecto)
GOOGLE_SA_JSON = os.getenv("GOOGLE_SERVICE_ACCOUNT_JSON", "")
SHEET_ID = os.getenv("GOOGLE_SHEET_ID", "")

# Servidor MCP en línea (público, sin llave)
MCP_URL = os.getenv("MCP_URL", "https://docs.langchain.com/mcp")

# Guardrails: "on" (por defecto) u "off" para la evaluación antes/después
GUARDRAILS = os.getenv("GUARDRAILS", "on").lower() != "off"

# Límite de pasos del agente por turno (condición de paro dura)
MAX_PASOS = int(os.getenv("MAX_PASOS", "6"))


def exigir_llave():
    if not GEMINI_API_KEY:
        raise SystemExit(
            "Falta GEMINI_API_KEY. Copia .env.example como .env y pega tu llave ahí."
        )
