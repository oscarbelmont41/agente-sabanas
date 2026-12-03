"""
Agente de análisis de sábanas de llamadas.

Uso:
    python main.py                    # chat (hilo "analista-1")
    python main.py --hilo caso-42     # otro hilo de conversación
    python main.py --grafo            # imprime el grafo en Mermaid
"""

import argparse
import sys
import uuid

from langgraph.types import Command

from src import config
from src.grafo import agente_persistente, construir_agente
from src.guardrails import redactar


def texto(msg):
    c = msg.content
    return c if isinstance(c, str) else "".join(b.get("text", "") for b in c if isinstance(b, dict))


def imprimir_traza(mensajes):
    for m in mensajes:
        for tc in getattr(m, "tool_calls", None) or []:
            print(f"  🔧 el modelo pidió: {tc['name']}({redactar(str(tc['args']))})")
        if m.type == "tool":
            print(f"  ↳ resultado: {redactar(str(m.content))[:300]}")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--hilo", default="analista-1")
    p.add_argument("--grafo", action="store_true")
    a = p.parse_args()

    if a.grafo:
        class _Falso:  # no hace falta llave para dibujar el grafo
            def invoke(self, *_):
                raise RuntimeError
        print(construir_agente(llm=_Falso()).get_graph().draw_mermaid())
        return

    agente = agente_persistente()
    cfg = {"configurable": {"thread_id": a.hilo},
           "tags": ["chat", "guardrails-on" if config.GUARDRAILS else "guardrails-off"],
           "metadata": {"hilo": a.hilo, "modelo": config.MODELO},
           "run_name": "agente_sabanas"}
    print(f"Agente de sábanas · modelo {config.MODELO} · hilo '{a.hilo}' · "
          f"guardrails {'ON' if config.GUARDRAILS else 'OFF'}\nEscribe 'salir' para terminar.\n")

    while True:
        try:
            entrada = input("Tú: ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if entrada.lower() in ("salir", "exit", "quit"):
            break
        visto = len(agente.get_state(cfg).values.get("messages", []))
        resultado = agente.invoke({"messages": [("user", entrada)]}, cfg)
        while "__interrupt__" in resultado:                      # aprobación humana
            info = resultado["__interrupt__"][0].value
            print(f"\n⚠️  El agente quiere ejecutar {info['herramienta']} con {redactar(str(info['args']))}")
            resp = input(info["pregunta"] + " ").strip()
            resultado = agente.invoke(Command(resume=resp), cfg)
        imprimir_traza(resultado["messages"][visto:])
        print(f"\nAgente: {texto(resultado['messages'][-1])}\n")


if __name__ == "__main__":
    sys.exit(main())
