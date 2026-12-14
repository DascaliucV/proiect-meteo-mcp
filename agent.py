import asyncio
import json
import math
import os
import re
import sys
from typing import Any

from fastmcp import Client
from openai import OpenAI, OpenAIError

from llm import GEMINI_FALLBACK_MODELS, get_llm_client
from mcp_server import mcp

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(errors="backslashreplace")

NUMBER_PATTERN = re.compile(r"(?<![\w])[-+]?\d+(?:[.,]\d+)?(?:[eE][-+]?\d+)?")
NUMERIC_TOOL_NAMES = {"summarize_series", "get_forecast", "get_history"}


def _find_numbers(value: Any):
    if isinstance(value, bool):
        return
    if isinstance(value, (int, float)):
        yield float(value)
    elif isinstance(value, str):
        for match in NUMBER_PATTERN.finditer(value):
            try:
                yield float(match.group().replace(",", "."))
            except ValueError:
                continue
    elif isinstance(value, dict):
        for item in value.values():
            yield from _find_numbers(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from _find_numbers(item)


def _verify_numeric_claims(draft_answer: str, tool_outputs: list[dict]) -> str:
    claims = list(_find_numbers(draft_answer))
    available_values = [
        number
        for output in tool_outputs
        if output.get("name") in NUMERIC_TOOL_NAMES and not output.get("is_error")
        for number in _find_numbers(output.get("result"))
    ]

    if not claims:
        status = "[Verificare numerică: OK]"
    elif not available_values:
        status = (
            "[Verificare numerică: discrepanță — răspunsul conține valori numerice, "
            "dar nu există date numerice returnate de unelte pentru verificare.]"
        )
    else:
        unmatched = [
            claim
            for claim in claims
            if not any(
                math.isclose(claim, value, rel_tol=1e-6, abs_tol=0.011)
                for value in available_values
            )
        ]
        if unmatched:
            values = ", ".join(f"{value:g}" for value in unmatched)
            status = (
                f"[Verificare numerică: discrepanță — valori fără corespondent "
                f"în datele MCP: {values}]"
            )
        else:
            status = "[Verificare numerică: OK]"

    return f"{draft_answer}\n\n{status}"


def _tool_definitions(tools: list[Any]) -> list[dict[str, Any]]:
    return [
        {
            "type": "function",
            "function": {
                "name": tool.name,
                "description": tool.description or "",
                "parameters": tool.input_schema,
            },
        }
        for tool in tools
    ]


def _tool_payload(result: Any) -> Any:
    payload = getattr(result, "structured_content", None)
    if payload is None:
        payload = getattr(result, "data", None)
    if payload is not None:
        return payload
    return {
        "content": [
            getattr(item, "text", str(item))
            for item in getattr(result, "content", [])
        ]
    }


def _model_unavailable(error: OpenAIError) -> bool:
    if getattr(error, "status_code", None) == 404:
        return True
    message = str(error).lower()
    return "model" in message and any(
        phrase in message for phrase in ("not found", "does not exist", "unavailable")
    )


def _create_completion(
    client: OpenAI,
    model: str,
    messages: list[dict[str, Any]],
    tools: list[dict[str, Any]],
    provider: str,
) -> tuple[Any, str]:
    last_error: OpenAIError
    try:
        response = client.chat.completions.create(
            model=model,
            messages=messages,
            tools=tools,
            tool_choice="auto",
        )
        return response, model
    except OpenAIError as error:
        if provider != "gemini" or not _model_unavailable(error):
            raise
        last_error = error

    for fallback_model in GEMINI_FALLBACK_MODELS:
        if fallback_model == model:
            continue
        try:
            response = client.chat.completions.create(
                model=fallback_model,
                messages=messages,
                tools=tools,
                tool_choice="auto",
            )
            print(f"[LLM] Modelul configurat nu este disponibil; folosesc {fallback_model}.")
            return response, fallback_model
        except OpenAIError as error:
            last_error = error
            if not _model_unavailable(error):
                raise
    raise last_error


def _get_max_steps() -> int:
    raw_value = os.getenv("MAX_STEPS", "8").strip()
    try:
        max_steps = int(raw_value)
    except ValueError as error:
        raise ValueError("MAX_STEPS trebuie să fie un număr întreg pozitiv.") from error
    if max_steps < 1:
        raise ValueError("MAX_STEPS trebuie să fie un număr întreg pozitiv.")
    return max_steps


async def _run_turn(
    client: OpenAI,
    mcp_client: Client,
    messages: list[dict[str, Any]],
    tool_schemas: list[dict[str, Any]],
    model: str,
    provider: str,
    max_steps: int,
) -> str:
    tool_outputs: list[dict] = []
    current_model = model

    for _ in range(max_steps):
        response, current_model = await asyncio.to_thread(
            _create_completion,
            client,
            current_model,
            messages,
            tool_schemas,
            provider,
        )
        assistant_message = response.choices[0].message
        messages.append(assistant_message.model_dump(exclude_none=True))

        if not assistant_message.tool_calls:
            return _verify_numeric_claims(
                assistant_message.content or "",
                tool_outputs,
            )

        for tool_call in assistant_message.tool_calls:
            tool_name = tool_call.function.name
            raw_arguments = tool_call.function.arguments or "{}"
            arguments: dict[str, Any] = {}
            try:
                parsed_arguments = json.loads(raw_arguments)
                if not isinstance(parsed_arguments, dict):
                    raise ValueError("Argumentele uneltei trebuie să fie un obiect JSON.")
                arguments = parsed_arguments
                result = await mcp_client.call_tool(tool_name, arguments)
                payload = _tool_payload(result)
                is_error = bool(getattr(result, "is_error", False))
                status = "ERROR" if is_error else "OK"
            except (json.JSONDecodeError, ValueError) as error:
                payload = {"error": str(error)}
                is_error = True
                status = "ERROR"
            except Exception as error:
                payload = {"error": str(error)}
                is_error = True
                status = "ERROR"

            print(
                f"[TOOL] {tool_name}({json.dumps(arguments, ensure_ascii=True)}) "
                f"-> {status}"
            )
            tool_outputs.append(
                {
                    "name": tool_name,
                    "arguments": arguments,
                    "result": payload,
                    "is_error": is_error,
                }
            )
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": tool_call.id,
                    "content": json.dumps(payload, ensure_ascii=False, default=str),
                }
            )

    return f"Am atins limita de {max_steps} pași fără un răspuns final."


async def run_agent() -> None:
    llm_client, model = get_llm_client()
    provider = os.getenv("LLM_PROVIDER", "gemini").strip().lower()
    max_steps = _get_max_steps()
    messages: list[dict[str, Any]] = [
        {
            "role": "system",
            "content": (
                "Ești un asistent meteo. Respectă întotdeauna aceste reguli: "
                "nu inventa și nu presupune niciodată coordonate geografice "
                "(lat, lon); apelează întotdeauna geocode înainte de get_forecast "
                "sau get_history pentru orice oraș menționat și folosește doar "
                "coordonatele returnate de geocode. Pentru orice calcul de medie, "
                "minim, maxim sau sumă, apelează întotdeauna summarize_series; "
                "nu calcula și nu estima valori numerice în răspuns, decât dacă "
                "acestea provin direct din datele returnate de uneltele MCP. "
                "Răspunde concis și clar în limba română."
            ),
        }
    ]

    async with Client(mcp) as mcp_client:
        tool_schemas = _tool_definitions(await mcp_client.list_tools())
        print("Agent meteo pornit. Scrie 'exit' sau 'quit' pentru ieșire.")

        while True:
            try:
                user_input = await asyncio.to_thread(input, "Tu > ")
            except (EOFError, KeyboardInterrupt):
                print()
                return

            if user_input.strip().lower() in {"exit", "quit"}:
                return
            if not user_input.strip():
                continue

            messages.append({"role": "user", "content": user_input})
            try:
                answer = await _run_turn(
                    llm_client,
                    mcp_client,
                    messages,
                    tool_schemas,
                    model,
                    provider,
                    max_steps,
                )
                print(f"Agent > {answer}")
            except OpenAIError as error:
                print(f"Agent > Eroare API: {error}")
            except (OSError, RuntimeError) as error:
                print(f"Agent > Eroare de rețea sau MCP: {error}")


def main() -> None:
    try:
        asyncio.run(run_agent())
    except ValueError as error:
        print(f"Eroare de configurare: {error}")
    except OpenAIError as error:
        print(f"Eroare API: {error}")
    except (OSError, RuntimeError) as error:
        print(f"Eroare de rețea sau MCP: {error}")


if __name__ == "__main__":
    main()
