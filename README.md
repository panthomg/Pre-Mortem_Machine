# 🪦 Pre-Mortem Machine

**Stress-test startup, product, and engineering plans *before* writing a line of code.**

Instead of asking an LLM *"What do you think of my idea?"* (and getting polite encouragement), **Pre-Mortem Machine** assumes your project launched and **catastrophically failed within 18 months**—then dispatches four domain specialists in parallel to diagnose exactly how it died, uncovers cross-domain cascading failures, and writes a forensic **"Autopsy from the Future."**

Built as a **$0-budget, single-file** open-source tool with Bring-Your-Own-Key (BYOK) privacy and a built-in historical failure benchmark.

---

## ✨ Demo

> *Tip: Record a 20-second screen capture (Loom / OBS / ScreenToGif) of running `FitTwin AI` and switching through the Autopsy & Analysts tabs, then drop it here:*
> `![Pre-Mortem Machine Demo](assets/demo.gif)`

<img width="191" height="119" alt="Screenshot 2026-12-04 101028" src="https://github.com/user-attachments/assets/a37da365-d88e-4fb1-bd45-0ec2936863df" />
<img width="189" height="108" alt="Screenshot 2026-12-04 102421" src="https://github.com/user-attachments/assets/ac611621-7c05-49ac-b8cb-68092bcebe29" />
<img width="191" height="119" alt="Screenshot 2026-12-04 102513" src="https://github.com/user-attachments/assets/0413b7a7-e14a-4721-862c-6df0af7c22f5" />
<img width="191" height="119" alt="Screenshot 2026-12-04 102459" src="https://github.com/user-attachments/assets/34f1a867-ed6c-43c1-a9da-da9b3e79a664" />
<img width="191" height="119" alt="Screenshot 2026-12-04 102448" src="https://github.com/user-attachments/assets/fd032b4e-ff47-49b5-baab-c4612ce1eeee" />
<img width="191" height="119" alt="Screenshot 2026-12-04 102441" src="https://github.com/user-attachments/assets/e094f9de-4606-4ebd-98d0-bc37fe0df2f0" />


---

## 🧠 Architecture

```text
                       ┌──────────────────────────┐
                       │    Project / Startup     │
                       │       Plan (Input)       │
                       └────────────┬─────────────┘
                                    │
                       ┌────────────▼─────────────┐
                       │   Disk Cache Check       │───(Hit)──▶ Instant Result
                       │   (.premortem_cache/)    │
                       └────────────┬─────────────┘
                                    │ (Miss)
                       ┌────────────▼─────────────┐
                       │  DuckDuckGo Precedent    │
                       │  Search (No API Key)     │
                       └────────────┬─────────────┘
                                    │
        ┌───────────────────┬───────┴───────────┬───────────────────┐
        ▼                   ▼                   ▼                   ▼
┌───────────────┐   ┌───────────────┐   ┌───────────────┐   ┌───────────────┐
│   Technical   │   │   Financial   │   │  Human / Org  │   │ Legal / Risk  │
│    Analyst    │   │    Analyst    │   │    Analyst    │   │    Analyst    │
└───────┬───────┘   └───────┬───────┘   └───────┬───────┘   └───────┬───────┘
        └───────────────────┴───────┬───────────┴───────────────────┘
                                    ▼
                       ┌──────────────────────────┐
                       │ Single-Pass Synthesizer  │
                       │ (Cascading Risks & Top 5 │
                       │   Pre-Launch Actions)    │
                       └────────────┬─────────────┘
                                    ▼
                       ┌──────────────────────────┐
                       │ Autopsy from the Future  │
                       │ (Timeline & Post-Mortem) │
                       └──────────────────────────┘

## 🛠️ Engineering & $0 Budget Design Choices

- **Thin Provider-Agnostic LLM Wrapper (`LLMClient.complete(prompt, schema)`):** Enforces strict Pydantic v2 JSON schemas across **Google Gemini**, **Groq**, **OpenRouter**, and local **Ollama** without vendor lock-in.
- **Bring Your Own Key (BYOK):** API keys are entered in the UI sidebar and held in Streamlit session memory only—never written to disk or `.premortem_cache/`.
- **Single-Shot Parallel Analysts:** 4 focused failure analysts (Technical, Financial, Human, Legal) run concurrently with `asyncio.Semaphore(2)` staggering—avoiding expensive agent tool loops while respecting free-tier RPM limits.
- **Smart `429` Cooldown Handling:** Automatically reads `Retry-After` headers and Gemini's `retryDelay` payloads during burst limits, displaying live countdowns in the UI.
- **Deterministic Disk Caching:** Hashes `(normalized_plan, provider, model, search_flag)` into `.premortem_cache/` so re-runs and demos cost **0 quota**.
- **Keyless Precedent Search:** Uses DuckDuckGo (`ddgs`) to ground failure modes in real-world post-mortems, with graceful offline fallback.

---

## 🚀 Quickstart

### 1. Install dependencies
```bash
pip install pydantic httpx streamlit ddgs
```

### 2. Launch the Web UI (BYOK)
```bash
streamlit run spotlight.py
```
*(Or simply click **Run** in VS Code—running `python spotlight.py` with no flags automatically launches the Streamlit UI.)*

### 3. Run via CLI
```bash
# Run on the built-in FitTwin AI sample plan
export GEMINI_API_KEY="your-key-here"      # PowerShell: $env:GEMINI_API_KEY="your-key-here"
python spotlight.py --sample

# Run on your own markdown/text plan
python spotlight.py path/to/plan.md

# Swap providers anytime
python spotlight.py --sample --provider groq
python spotlight.py --sample --provider ollama --model llama3.1:8b
```

---

## 🔌 Supported Free Providers

| Provider | Default Model | Cost / Notes |
| :--- | :--- | :--- |
| **Google Gemini** *(default)* | `gemini-8.5-flash` | Free tier via [Google AI Studio](https://aistudio.google.com/) (note: strict daily RPD caps on some models) |
| **Groq** | `llama-3.3-70b-versatile` | Fast inference & generous free daily limits via [Groq Console](https://console.groq.com/) |
| **OpenRouter** | `meta-llama/llama-3.3-70b-instruct:free` | Access to rotating `:free` community models via [OpenRouter](https://openrouter.ai/) |
| **Ollama (Local)** | `llama3.1:8b` | 100% free, offline, and private (`http://localhost:11434`) |

---

## 📊 Historical Failure Benchmark (Eval Set)

To measure whether the system flags **real** failure causes rather than generic advice, `spotlight.py` includes an automated evaluation suite of **4 well-documented failures (16 documented causes)** run with web search disabled (`--no-search`) to prevent hindsight leakage:

1. **Quibi (2020):** No social sharing/screenshots, mobile-only playback, $1.75B upfront burn, TikTok/YouTube competition.
2. **Juicero (2016):** Hand-squeezable packs bypassing $699 hardware, Wi-Fi DRM backlash, perishable cold-chain economics.
3. **HealthCare.gov (2013):** 55-contractor governance fragmentation, deferred load testing, mandatory upfront identity gating.
4. **MoviePass (2017):** Negative unit economics at $9.95/mo, adverse selection, missing theater wholesale deals.

Run the benchmark in the **Historical Failure Eval** tab in the UI, or from the terminal:
```bash
python spotlight.py --eval --provider groq
```

### Benchmark Results *(fill in after your run)*
| Provider / Model | Strict Recall (`predicted`) | Weighted Recall (`partial = 0.5`) |
| :--- | :--- | :--- |
| `groq / llama-3.3-70b-versatile` | `XX.X%` | `XX.X%` |
| `gemini / gemini-2.5-flash` | `XX.X%` | `XX.X%` |

---

## 📁 Files

```text
.
├── spotlight.py         # Single-file app (UI, CLI, LLM wrapper, 4 analysts, synthesizer, autopsy, eval)
├── .premortem_cache/    # Auto-created local JSON cache (gitignored)
└── README.md
```

---

## 🗺️ Roadmap

- [ ] **Quota-Saver Mode (2 calls/run):** Combine analysts and synthesis+autopsy for tight 20 RPD free tiers
- [ ] **Critic Loop:** Optional second-pass adversarial critic to prune generic risks
- [ ] **Expand Eval Set:** Add Theranos, Webvan, and Knight Capital to the benchmark

## 📄 License

MIT
```
