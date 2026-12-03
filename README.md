# Agente de análisis de sábanas de llamadas (CDR)

Proyecto de la Unidad 4 · Intel AI for Future Workforce – Agentic AI (INFOTEC).
Autor: Óscar Sánchez Belmont.

Un agente en **LangGraph** con un **modelo gratuito** (gpt-oss-120b en Groq; Gemini como alternativa) que analiza una sábana de llamadas,
ubica las antenas relevantes, consulta documentación técnica por **MCP** y, solo con
**aprobación humana**, registra el resultado en **Google Sheets**.

> ⚠️ Todos los datos de `datos/` son **sintéticos** (generados con `datos/generar_sabana_sintetica.py`).
> Nunca se usan sábanas reales: los servicios gratuitos de modelos pueden usar lo que se les envía.

## Herramientas

| Herramienta | Tipo | Nivel | Aprobación |
|---|---|---|---|
| `analizar_sabana` | Propia (pandas) | 1 | No |
| `geolocalizar_antena` | Servicio externo: OpenStreetMap Nominatim | 1 | No |
| `consultar_docs_langchain` | Servicio externo por **MCP** (`https://docs.langchain.com/mcp`) | 1 | No |
| `guardar_en_sheets` | Servicio externo: Google Sheets | 3 | **Sí** (`interrupt`) |

## Instalación paso a paso

Requisitos: Python 3.10 o superior.

```bash
git clone <URL-de-este-repositorio>
cd agente_sabanas
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env               # Windows: copy .env.example .env
```

Edita `.env` y llena:
1. `GROQ_API_KEY`: créala gratis en https://console.groq.com/keys (o usa `PROVEEDOR=gemini` con `GEMINI_API_KEY`)
2. `LANGSMITH_API_KEY`: créala en https://smith.langchain.com (Settings → API Keys)
3. Google Sheets (opcional para arrancar):
   - En Google Cloud crea una **cuenta de servicio**, activa la API de Google Sheets y descarga su JSON en `credenciales/cuenta_servicio.json`.
   - Crea una hoja, compártela **solo** con el correo de la cuenta de servicio (permiso de editor) y copia su ID (lo que va entre `/d/` y `/edit` en la URL) en `GOOGLE_SHEET_ID`.

## Uso

```bash
python main.py                  # chat con el agente
python main.py --hilo caso-42   # otro hilo de conversación (memoria separada)
python main.py --grafo          # imprime el grafo en Mermaid (no requiere llave)
python -m pruebas.correr_casos  # corre los 9 casos de prueba
```

Ejemplo de conversación:
```
Tú: Analiza la sábana sabana_sintetica_5500001234.xlsx
Tú: ¿En qué zona está la antena más frecuente de noche?
Tú: Guarda el resumen en Sheets      ← pedirá tu aprobación (s/n)
```

## Evaluación antes / después de los guardrails

```bash
GUARDRAILS=off python -m pruebas.correr_casos   # antes
GUARDRAILS=on  python -m pruebas.correr_casos   # después
```
En Windows (PowerShell): `$env:GUARDRAILS="off"; python -m pruebas.correr_casos`.
Cada corrida queda en LangSmith con la etiqueta `guardrails-off` o `guardrails-on`.

## Estructura

```
agente_sabanas/
├── main.py                  # chat por terminal, maneja la aprobación humana
├── src/
│   ├── config.py            # carga del .env (sin llaves en el código)
│   ├── herramientas.py      # 4 herramientas con validación de entradas
│   ├── guardrails.py        # entrada, política por herramienta, redacción de datos
│   └── grafo.py             # estado, nodos, aristas, checkpointer y store
├── pruebas/correr_casos.py  # 9 casos: 3 normales, 3 límite, 3 de error
├── datos/                   # sábanas SINTÉTICAS y su generador
├── .env.example
├── requirements.txt
└── .gitignore               # excluye .env, credenciales y memoria local
```
