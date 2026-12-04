# 🪦 Pre-Mortem Machine

**Stress-test startup, product, and engineering plans *before* writing a line of code.**

Instead of asking an LLM *"What do you think of my idea?"* (and getting polite encouragement), **Pre-Mortem Machine** assumes your project launched and **catastrophically failed within 18 months**—then dispatches four domain specialists in parallel to diagnose exactly how it died, uncovers cross-domain cascading failures, and writes a forensic **"Autopsy from the Future."**

Built as a **$0-budget, single-file** open-source tool with Bring-Your-Own-Key (BYOK) privacy and a built-in historical failure benchmark.

---

## ✨ Screenshots

<img width="260" alt="Screenshot 1" src="https://github.com/user-attachments/assets/a37da365-d88e-4fb1-bd45-0ec2936863df" />
<img width="260" alt="Screenshot 2" src="https://github.com/user-attachments/assets/ac611621-7c05-49ac-b8cb-68092bcebe29" />
<img width="260" alt="Screenshot 3" src="https://github.com/user-attachments/assets/0413b7a7-e14a-4721-862c-6df0af7c22f5" />
<img width="260" alt="Screenshot 4" src="https://github.com/user-attachments/assets/34f1a867-ed6c-43c1-a9da-da9b3e79a664" />
<img width="260" alt="Screenshot 5" src="https://github.com/user-attachments/assets/fd032b4e-ff47-49b5-baab-c4612ce1eeee" />
<img width="260" alt="Screenshot 6" src="https://github.com/user-attachments/assets/e094f9de-4606-4ebd-98d0-bc37fe0df2f0" />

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




Here is your cleaned-up **`README.md`** with **Download / Clone instructions** added, your screenshots kept intact, the missing closing ```` ``` ```` under Architecture fixed (so the rest of the page renders properly), `gemini-8.5-flash` fixed to `gemini-2.5-flash`, and `benchmarkrun.py` included:
---
---

## 🛠️ Engineering & $0 Budget Design Choices

- **Thin Provider-Agnostic LLM Wrapper (`LLMClient.complete(prompt, schema)`):** Enforces strict Pydantic v2 JSON schemas across **Google Gemini**, **Groq**, **OpenRouter**, and local **Ollama** without vendor lock-in.
- **Bring Your Own Key (BYOK):** API keys are entered in the UI sidebar and held in Streamlit session memory only—never written to disk or `.premortem_cache/`.
- **Single-Shot Parallel Analysts:** 4 focused failure analysts (Technical, Financial, Human, Legal) run concurrently with `asyncio.Semaphore(2)` staggering—avoiding expensive agent tool loops while respecting free-tier RPM limits.
- **Smart `429` Cooldown Handling:** Automatically reads `Retry-After` headers and Gemini's `retryDelay` payloads during burst limits, displaying live countdowns in the UI.
- **Deterministic Disk Caching:** Hashes `(normalized_plan, provider, model, search_flag)` into `.premortem_cache/` so re-runs and demos cost **0 quota**.
- **Keyless Precedent Search:** Uses DuckDuckGo (`ddgs`) to ground failure modes in real-world post-mortems, with graceful offline fallback.

---

## 📥 Download & Quickstart

### 1. Download the Repository

**Option A — Clone with Git (recommended):**
```bash
git clone https://github.com/panthomg/Pre-Mortem_Machine.git
cd Pre-Mortem_Machine
```

**Option B — Download as ZIP:**
1. Click the green **`<> Code`** button at the top of [this repository](https://github.com/panthomg/Pre-Mortem_Machine).
2. Select **Download ZIP** and extract it.
3. Open a terminal inside the extracted `Pre-Mortem_Machine` folder.

**Option C — Single-file quick download (macOS / Linux / Windows PowerShell):**
```bash
# macOS / Linux
curl -O https://raw.githubusercontent.com/panthomg/Pre-Mortem_Machine/main/spotlight.py

# Windows PowerShell
Invoke-WebRequest -Uri https://raw.githubusercontent.com/panthomg/Pre-Mortem_Machine/main/spotlight.py -OutFile spotlight.py
```

### 2. Install Dependencies (Python 3.10+)
*(Optional: create a virtual environment first with `python -m venv .venv`)*
```bash
pip install pydantic httpx streamlit ddgs
```

### 3. Launch the Web UI (BYOK)
```bash
streamlit run spotlight.py
```
*(Or run `python spotlight.py` with no flags—it automatically launches the Streamlit UI in your browser.)*

### 4. Run via CLI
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
| **Google Gemini** *(default)* | `gemini-2.5-flash` | Free tier via [Google AI Studio](https://aistudio.google.com/) (note: strict daily RPD caps on some models) |
| **Groq** | `llama-3.3-70b-versatile` | Fast inference & generous free daily limits via [Groq Console](https://console.groq.com/) |
| **OpenRouter** | `meta-llama/llama-3.3-70b-instruct:free` | Access to rotating `:free` community models via [OpenRouter](https://openrouter.ai/) |
| **Ollama (Local)** | `llama3.1:8b` | 100% free, offline, and private (`http://localhost:11434`) |

---

## 📊 Historical Failure Benchmark (Eval Set)

To measure whether the system flags **real** failure causes rather than generic advice, the project includes an automated evaluation suite of **4 well-documented failures (16 documented causes)** run with web search disabled (`--no-search`) to prevent hindsight leakage:

1. **Quibi (2020):** No social sharing/screenshots, mobile-only playback, $1.75B upfront burn, TikTok/YouTube competition.
2. **Juicero (2016):** Hand-squeezable packs bypassing $699 hardware, Wi-Fi DRM backlash, perishable cold-chain economics.
3. **HealthCare.gov (2013):** 55-contractor governance fragmentation, deferred load testing, mandatory upfront identity gating.
4. **MoviePass (2017):** Negative unit economics at $9.95/mo, adverse selection, missing theater wholesale deals.

Run via the **Historical Failure Eval** tab in the UI, or using the benchmark harness:
```bash
# Offline pipeline & schema verification (0 API calls)
python benchmarkrun.py

# Live benchmark against a free provider
python benchmarkrun.py --live --provider groq
```

### Benchmark Results
- **Offline Mock Verification (`--mock`):** `75.0%` strict / `87.5%` weighted recall in `9.64s` (0 API calls — verifies full pipeline & Pydantic schemas)

---

## 📁 Files

```text
.
├── spotlight.py         # Single-file app (UI, CLI, LLM wrapper, 4 analysts, synthesizer, autopsy, eval)
├── benchmarkrun.py      # Offline mock test harness & live historical benchmark runner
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
