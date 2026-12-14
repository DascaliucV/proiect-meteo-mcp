# Proiect meteo MCP și agent AI

Proiectul expune date meteo printr-un server MCP FastMCP și oferă un agent conversațional care poate apela automat instrumentele serverului. Agentul folosește un furnizor compatibil cu API-ul OpenAI: Gemini în cloud sau Ollama local.

## Arhitectură

1. **Server FastMCP (`mcp_server.py`)** — înregistrează instrumentele meteo și face cereri către API-urile Open-Meteo. Rezultatele sunt păstrate în `cache.json` pentru intervalul configurat prin `CACHE_TTL_SECONDS`.
2. **Agent ReAct (`agent.py`)** — se conectează la server prin `fastmcp.Client` în același proces, citește automat schemele instrumentelor și le transformă în formatul de tool-calling al API-ului OpenAI. Agentul execută ciclul de solicitare, apel al instrumentelor și răspuns în limita `MAX_STEPS` (implicit `8`).
3. **Client LLM (`llm.py`)** — citește configurarea din `.env` și creează clientul OpenAI pentru Gemini sau Ollama. Dacă modelul Gemini configurat nu este disponibil, agentul încearcă modelele de rezervă `gemini-3.5-flash-lite` și `gemini-3.8-flash`.
4. **Verificator numeric** — înainte de afișarea răspunsului final, compară numerele din acesta cu datele brute primite de la `summarize_series`, `get_forecast` și `get_history`. Afișează `[Verificare numerică: OK]` sau semnalează valorile care nu au corespondent în datele MCP.

Pentru folosirea agentului nu este necesar să pornești separat `mcp_server.py`: agentul importă serverul și îl accesează în proces. Serverul poate fi pornit separat cu `python mcp_server.py` atunci când este necesar pentru un alt client MCP.

## Instrumente MCP

| Instrument | Funcție | Parametri principali |
|---|---|---|
| `geocode` | Caută un oraș prin Open-Meteo Geocoding API. Poate returna mai multe rezultate dacă numele este ambiguu. | `oras` |
| `get_forecast` | Obține prognoza zilnică prin Open-Meteo Forecast API. | `lat`, `lon`, `zile` (1–16, implicit 7) |
| `get_history` | Obține date meteo istorice prin Open-Meteo Archive API. | `lat`, `lon`, `data_start`, `data_end` |
| `summarize_series` | Calculează minimul, maximul, media și totalul unei liste de valori. | `valori` |

## Instalare

Este recomandat Python 3.10 sau mai nou.

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
Copy-Item .env.example .env
```

Editează `.env` și configurează unul dintre furnizorii descriși mai jos. Nu comite `.env` și nu publica cheia Gemini.

## Configurarea `.env`

### Gemini (cloud)

Setează `LLM_PROVIDER=gemini` și completează cheia API:

```dotenv
LLM_PROVIDER=gemini
GEMINI_API_KEY=cheia_ta_gemini
GEMINI_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai/
GEMINI_MODEL=gemini-2.5-flash
MAX_STEPS=8
CACHE_TTL_SECONDS=3600
```

`GEMINI_MODEL` poate fi omis pentru a folosi modelul implicit `gemini-3.5-flash-lite`. Dacă API-ul indică faptul că modelul selectat nu este disponibil, agentul încearcă modelele de rezervă configurate în `llm.py`.

### Ollama (local)

Pornește Ollama, descarcă modelul ales dacă este necesar (`ollama pull qwen2.5:3b`), apoi configurează:

```dotenv
LLM_PROVIDER=ollama
OLLAMA_BASE_URL=http://localhost:11434/v1
OLLAMA_MODEL=qwen2.5:3b
MAX_STEPS=8
CACHE_TTL_SECONDS=3600
```

`GEMINI_API_KEY` nu este necesară când `LLM_PROVIDER=ollama`. Cheia transmisă clientului OpenAI compatibil este valoarea locală `ollama`.

## Rulare

Într-un terminal cu mediul virtual activat:

```powershell
python test_mcp_server.py
python agent.py
```

Agentul afișează promptul `Tu > `. Pentru a închide conversația, introdu `exit` sau `quit`. Apelurile instrumentelor sunt afișate concis, de exemplu `[TOOL] summarize_series(...) -> OK`.

Pentru a rula serverul MCP separat:

```powershell
python mcp_server.py
```

## Exemple de interogări testate

`test_mcp_server.py` apelează direct instrumentele MCP cu următoarele intrări:

```text
summarize_series(valori=[10.5, 20.0, 15.2, 8.3])
geocode(oras="Buzau")
get_forecast(lat=45.15, lon=26.83, zile=5)
get_history(lat=45.15, lon=26.83, data_start="2024-01-01", data_end="2024-01-03")
```

Pentru seria de mai sus, rezultatul testat este `min=8.3`, `max=20.0`, `medie=13.5`, `total=54.0`. Testul verifică și răspunsurile repetate din cache pentru geocodare, prognoză și istoric.

Exemple de formulări pe care le poți introduce în agent:

- „Caută orașul Buzau.”
- „Arată prognoza pe 5 zile pentru latitudinea 45.15 și longitudinea 26.83.”
- „Arată istoricul meteo între 1 și 3 ianuarie 2024 pentru latitudinea 45.15 și longitudinea 26.83.”
- „Calculează minimul, maximul, media și totalul pentru valorile 10.5, 20.0, 15.2 și 8.3.”

Apelurile directe din `test_mcp_server.py` au fost rulate cu succes; formulările conversaționale de mai sus sunt exemple pentru interfața agentului.

## Dependențe

Dependențele Python sunt declarate în `requirements.txt`: FastMCP, OpenAI Python SDK, HTTPX și python-dotenv.
e