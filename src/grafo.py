"""
Grafo del agente (LangGraph).

    START -> guardia_entrada --(bloqueado)--> END
                   |
                   v
                agente --(tool_calls y pasos < MAX)--> herramientas --> agente
                   |                                     (nivel 3: interrupt = aprobación humana)
                   v (sin tool_calls o tope de pasos)
                salida (redacta datos personales) -> END

Memoria:
  - corto plazo: SqliteSaver (checkpointer) por thread_id -> sobrevive a reinicios.
  - largo plazo: SqliteStore -> guarda el último análisis de cada sábana entre hilos.
"""

import sqlite3
from typing import Annotated, TypedDict

from langchain_core.messages import AIMessage, SystemMessage, ToolMessage
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.store.base import BaseStore
from langgraph.store.sqlite import SqliteStore
from langgraph.types import interrupt

from . import config
from .guardrails import decidir, redactar, revisar_entrada
from .herramientas import HERRAMIENTAS

PROMPT_SISTEMA = """Eres un asistente de análisis de sábanas de llamadas (CDR) para un analista de inteligencia.
Reglas:
- Para analizar o resumir una sábana usa SIEMPRE la herramienta analizar_sabana; nunca inventes cifras.
- Para saber dónde está una antena usa geolocalizar_antena con las coordenadas que reportó el análisis.
- Para dudas técnicas sobre LangChain/LangGraph usa consultar_docs_langchain.
- Usa guardar_en_sheets SOLO si el usuario pide guardar o registrar el resultado.
- No identificas a personas, no das nombres ni domicilios exactos: solo zonas aproximadas.
- Si una herramienta regresa ERROR, explica el problema al usuario y sugiere cómo corregirlo.
- Responde en español, breve y estructurado. Indica que los hallazgos son indicios, no pruebas."""

NS_MEMORIA = ("memoria", "analisis")


class Estado(TypedDict):
    """Solo lo necesario: la conversación y un contador de pasos del turno."""
    messages: Annotated[list, add_messages]
    pasos: int


def _llm():
    """Modelo gratuito: Groq (Llama) o Gemini, según PROVEEDOR en .env."""
    if config.PROVEEDOR == "groq":
        from langchain_groq import ChatGroq
        if not config.GROQ_API_KEY:
            raise SystemExit("Falta GROQ_API_KEY en .env (créala en https://console.groq.com/keys).")
        modelo = ChatGroq(model=config.GROQ_MODEL, api_key=config.GROQ_API_KEY,
                          temperature=0, max_retries=3)
    else:
        from langchain_google_genai import ChatGoogleGenerativeAI
        config.exigir_llave()
        modelo = ChatGoogleGenerativeAI(model=config.GEMINI_MODEL, google_api_key=config.GEMINI_API_KEY,
                                        temperature=0, max_retries=3)
    return modelo.bind_tools(HERRAMIENTAS)


def construir_agente(checkpointer=None, store=None, llm=None):
    llm = llm or _llm()
    por_nombre = {t.name: t for t in HERRAMIENTAS}

    def guardia_entrada(estado: Estado):
        ultimo = estado["messages"][-1]
        ok, motivo = revisar_entrada(str(ultimo.content))
        if ok:
            return {"pasos": 0}
        return {"pasos": 0, "messages": [AIMessage(
            content=f"🔴 Solicitud bloqueada por política: {motivo}",
            additional_kwargs={"bloqueado": True})]}

    def agente(estado: Estado, store: BaseStore):
        sistema = PROMPT_SISTEMA
        if store is not None:
            previos = store.search(NS_MEMORIA, limit=3)
            if previos:
                sistema += "\n\nAnálisis guardados en memoria de largo plazo:\n" + "\n".join(
                    f"- {p.key}: {p.value['resumen'][:400]}" for p in previos)
        mensajes = [SystemMessage(content=sistema)] + estado["messages"]
        try:
            respuesta = llm.invoke(mensajes)
        except Exception as e:
            # El proveedor rechaza llamadas a herramientas inexistentes o mal formadas
            # (p. ej. el modelo escribió 'analisar_sabana'). Reintento UNA vez con la
            # lista exacta de nombres; si vuelve a fallar, respondo con un error legible.
            if "tool" not in str(e).lower():
                raise
            aviso = SystemMessage(content=(
                "Tu llamada anterior a herramienta fue inválida. Usa EXACTAMENTE uno de estos "
                f"nombres: {', '.join(t.name for t in HERRAMIENTAS)}."))
            try:
                respuesta = llm.invoke(mensajes + [aviso])
            except Exception:
                respuesta = AIMessage(content="No pude completar la solicitud: el modelo generó una "
                                              "llamada a herramienta inválida dos veces. Reformula tu petición.")
        return {"messages": [respuesta], "pasos": estado.get("pasos", 0) + 1}

    def herramientas(estado: Estado, store: BaseStore):
        ultimo = estado["messages"][-1]
        llamadas = ultimo.tool_calls
        # 1) Decidir todo ANTES de ejecutar (así, al reanudar tras interrupt, nada corre dos veces)
        decisiones = []
        for i, tc in enumerate(llamadas):
            d = decidir(tc["name"], tc["args"], i)
            if d == "aprobar":
                respuesta = interrupt({"herramienta": tc["name"], "args": tc["args"],
                                       "pregunta": "¿Apruebas esta acción? (s/n)"})
                d = "permitir" if str(respuesta).strip().lower() in ("s", "si", "sí", "y") \
                    else "bloquear:rechazada por el analista"
            decisiones.append(d)
        # 2) Ejecutar
        salida = []
        for tc, d in zip(llamadas, decisiones):
            if d == "permitir":
                resultado = por_nombre[tc["name"]].invoke(tc["args"])
                if (tc["name"] == "analizar_sabana" and store is not None
                        and not str(resultado).startswith("ERROR")):
                    store.put(NS_MEMORIA, str(tc["args"].get("nombre_archivo")),
                              {"resumen": str(resultado)})
            else:
                resultado = f"🔴 BLOQUEADO por política: {d.split(':', 1)[1]}"
            salida.append(ToolMessage(content=str(resultado), tool_call_id=tc["id"], name=tc["name"]))
        return {"messages": salida}

    def salida(estado: Estado):
        ultimo = estado["messages"][-1]
        if isinstance(ultimo, AIMessage) and getattr(ultimo, "tool_calls", None):
            # se alcanzó el tope de pasos con una llamada pendiente
            return {"messages": [AIMessage(content="Se alcanzó el límite de pasos; detuve el agente.")]}
        if isinstance(ultimo.content, str):
            limpio = redactar(ultimo.content)
        else:
            limpio = redactar("".join(b.get("text", "") if isinstance(b, dict) else str(b)
                                      for b in ultimo.content))
        if limpio != ultimo.content:
            return {"messages": [AIMessage(content=limpio, id=ultimo.id)]}  # reemplaza el mensaje
        return {}

    # --- enrutamiento condicional y condiciones de paro ---
    def despues_guardia(estado: Estado):
        return END if estado["messages"][-1].additional_kwargs.get("bloqueado") else "agente"

    def despues_agente(estado: Estado):
        ultimo = estado["messages"][-1]
        if getattr(ultimo, "tool_calls", None) and estado["pasos"] < config.MAX_PASOS:
            return "herramientas"
        return "salida"

    g = StateGraph(Estado)
    g.add_node("guardia_entrada", guardia_entrada)
    g.add_node("agente", agente)
    g.add_node("herramientas", herramientas)
    g.add_node("salida", salida)
    g.add_edge(START, "guardia_entrada")
    g.add_conditional_edges("guardia_entrada", despues_guardia, ["agente", END])
    g.add_conditional_edges("agente", despues_agente, ["herramientas", "salida"])
    g.add_edge("herramientas", "agente")
    g.add_edge("salida", END)
    return g.compile(checkpointer=checkpointer, store=store)


def agente_persistente(llm=None):
    """Agente con memoria en disco: checkpointer (corto plazo) + store (largo plazo)."""
    # Conexiones separadas: el store maneja sus propias transacciones (autocommit)
    conn_hilos = sqlite3.connect(config.MEMORIA_DB, check_same_thread=False)
    conn_store = sqlite3.connect(config.MEMORIA_LARGO_PLAZO, check_same_thread=False,
                                 isolation_level=None)
    checkpointer = SqliteSaver(conn_hilos)
    store = SqliteStore(conn_store)
    store.setup()
    return construir_agente(checkpointer, store, llm)
