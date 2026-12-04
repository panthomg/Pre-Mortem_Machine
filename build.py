from __future__ import annotations

import argparse
import asyncio
import concurrent.futures
import hashlib
import json
import os
import re
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Callable, Literal, TypeVar

import httpx
import streamlit as st
from pydantic import BaseModel, Field, ValidationError

try:
    from ddgs import DDGS
except ImportError:
    from duckduckgo_search import DDGS

# ==============================================================================
# 1. CONSTANTS, SAMPLE PLAN & HISTORICAL EVAL DATASET
# ==============================================================================

CACHE_DIR = Path(".premortem_cache")

Provider = Literal["gemini", "groq", "openrouter", "ollama"]
DEFAULT_MODELS: dict[Provider, str] = {
    "gemini": "gemini-8.5-flash",
    "groq": "llama-3.3-70b-versatile",
    "openrouter": "meta-llama/llama-3.3-70b-instruct:free",
    "ollama": "llama3.1:8b",
}

SAMPLE_PLAN = """# FitTwin AI — Personalized AI Nutrition & Grocery Auto-Order App

## Overview
FitTwin AI is a mobile app that connects to users' Apple Health / Garmin wearables, analyzes daily workout expenditure and bloodwork PDFs, generates custom macro meal plans using an LLM, and automatically places weekly grocery orders via Instacart's API.

## Target Market & Go-To-Market
- Busy tech professionals aged 25-40 willing to pay $29/month.
- Growth strategy: viral TikTok fitness influencer sponsorships and organic App Store search.

## Architecture
- React Native frontend, FastAPI backend on a single VPS, PostgreSQL.
- Every meal plan regeneration and chat Q&A calls a frontier LLM API.
- Automated Playwright browser scripts as a fallback where grocery stores lack public APIs.

## Financials
- $29/month subscription, 14-day free trial with unlimited AI meal swaps and photo calorie logging.
- Target 10,000 paying users in Year 1 with a 2-person founding team (1 engineer, 1 marketer).
"""

EVAL_DATASET = [
    {
        "id": "quibi_2020",
        "name": "Quibi (2020 Mobile-Only Streaming)",
        "plan": (
            "Quibi: A mobile-only subscription streaming service ($4.99/mo with ads, $7.99/mo ad-free) offering "
            "Hollywood-produced 7-to-10-minute 'quick bite' episodic shows designed exclusively for smartphones with "
            "Turnstyle horizontal/vertical video switching. We will spend $1.75B upfront on celebrity-led content "
            "before launch, disallow screenshots and social sharing to prevent piracy, and target commuting millennials."
        ),
        "documented_failure_causes": [
            "Preventing screenshots and social media sharing killed organic word-of-mouth virality",
            "Restricting playback strictly to mobile phones failed when users wanted to watch on TVs at home",
            "Massive upfront capital commitment ($1.75B) before validating product-market fit or audience demand",
            "Weak differentiation against free short-form competitors like TikTok and YouTube",
        ],
    },
    {
        "id": "juicero_2016",
        "name": "Juicero (2016 Connected Cold-Press Juicer)",
        "plan": (
            "Juicero: A $699 Wi-Fi-connected countertop cold-press juicer that applies 4 tons of force to press "
            "proprietary single-serve organic produce packs ($5-$8 each). Each pack has a QR code validated over "
            "Wi-Fi so the machine refuses expired or non-Juicero packs. We will build custom hardware manufacturing "
            "plus a perishable cold-chain produce delivery operation."
        ),
        "documented_failure_causes": [
            "Over-engineered $699 hardware could be bypassed by simply squeezing the juice packs by hand",
            "DRM/QR-code Wi-Fi lock-in alienated consumers and caused immediate public backlash",
            "High hardware price plus perishable cold-chain logistics created brutal unit economics",
            "Solved a non-existent problem where buying bottled juice or using a standard blender was far cheaper",
        ],
    },
    {
        "id": "healthcare_gov_2013",
        "name": "HealthCare.gov (2013 ACA Exchange Launch)",
        "plan": (
            "HealthCare.gov: A nationwide federal health insurance marketplace built by 55 separate contractors managed "
            "under one government agency. Citizens must create an account and pass real-time identity and income "
            "verification against multiple external federal agency databases before they can even browse plan prices. "
            "Full end-to-end integration testing is scheduled for the final two weeks before the fixed October 1 launch."
        ),
        "documented_failure_causes": [
            "Fragmented multi-contractor governance with no single unified technical owner or systems integrator",
            "Deferring end-to-end integration and load testing until the final weeks before a hard launch deadline",
            "Forcing real-time account creation and external agency verification upfront bottlenecked the entire funnel",
            "Fixed hard launch date with late-changing policy requirements prevented graceful phased rollout",
        ],
    },
    {
        "id": "moviepass_2017",
        "name": "MoviePass (2017 $9.95 Unlimited Plan)",
        "plan": (
            "MoviePass: A $9.95/month subscription giving members one 2D movie ticket every single day at any US theater. "
            "MoviePass issues members a physical debit card and pays theaters full retail box-office price (~$10-$15 per "
            "ticket) whenever a subscriber checks in. We will scale rapidly to millions of subscribers first, then "
            "negotiate ticket discounts and data monetization deals with theater chains later."
        ),
        "documented_failure_causes": [
            "Structurally negative unit economics because one or two tickets per month exceeded the $9.95 subscription price",
            "Adverse selection attracted heavy moviegoers while light users could not subsidize the burn",
            "No binding revenue-sharing or wholesale discount agreements with theater chains before scaling",
            "Cash burn forced abrupt service restrictions and TOS changes that destroyed user trust",
        ],
    },
]

# ==============================================================================
# 2. PYDANTIC SCHEMAS
# ==============================================================================


class Severity(str, Enum):
    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class Likelihood(str, Enum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class FailureMode(BaseModel):
    title: str = Field(..., description="Short name of the failure mode")
    mechanism: str = Field(..., description="Concrete causal chain explaining how this kills or cripples the project")
    severity: Severity
    likelihood: Likelihood
    early_warning_sign: str = Field(..., description="Observable metric or signal that this failure is starting")
    mitigation: str = Field(..., description="Specific pre-launch change to neutralize this risk")


class AnalystReport(BaseModel):
    domain: Literal["technical", "financial", "human", "legal"]
    analyst_title: str
    executive_summary: str = Field(..., description="2-3 sentence verdict from this specialist's lens")
    top_assumptions_challenged: list[str] = Field(..., min_length=2, max_length=4)
    failure_modes: list[FailureMode] = Field(..., min_length=2, max_length=4)


class CascadingRisk(BaseModel):
    title: str
    involved_domains: list[Literal["technical", "financial", "human", "legal"]]
    chain_reaction: str = Field(..., description="How a failure in one domain triggers collapse in others")
    priority_score: int = Field(..., ge=1, le=10)


class SynthesisReport(BaseModel):
    overall_viability_score: int = Field(..., ge=1, le=100)
    biggest_blind_spot: str
    cascading_risks: list[CascadingRisk] = Field(..., min_length=2, max_length=4)
    top_5_prelaunch_actions: list[str] = Field(..., min_length=3, max_length=5)


class AutopsyReport(BaseModel):
    headline: str
    date_of_death: str
    primary_cause_of_death: str
    timeline_of_collapse: list[str] = Field(..., min_length=4, max_length=6)
    autopsy_narrative: str = Field(..., description="3-4 paragraph vivid post-mortem from the future")
    epitaph: str


class PrecedentHit(BaseModel):
    title: str
    url: str
    snippet: str


class PreMortemResult(BaseModel):
    plan_title: str
    provider: str
    model: str
    generated_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    cached: bool = False
    precedents: list[PrecedentHit] = Field(default_factory=list)
    analyst_reports: list[AnalystReport]
    synthesis: SynthesisReport
    autopsy: AutopsyReport


class CauseMatch(BaseModel):
    documented_cause: str
    status: Literal["predicted", "partial", "missed"]
    evidence: str


class CaseEvaluation(BaseModel):
    matches: list[CauseMatch]


# ==============================================================================
# 3. PROVIDER-AGNOSTIC LLM WRAPPER
# ==============================================================================

T = TypeVar("T", bound=BaseModel)


def _load_dotenv_if_present() -> None:
    env_path = Path(".env")
    if not env_path.exists():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


@dataclass
class LLMConfig:
    provider: Provider = "gemini"
    model: str | None = None
    api_key: str | None = None
    base_url: str | None = None
    temperature: float = 0.35
    timeout_seconds: float = 90.0
    max_retries: int = 2

    def resolved_model(self) -> str:
        return self.model or DEFAULT_MODELS[self.provider]

    def resolved_api_key(self) -> str:
        if self.api_key:
            return self.api_key.strip()
        env_map = {
            "gemini": "GEMINI_API_KEY",
            "groq": "GROQ_API_KEY",
            "openrouter": "OPENROUTER_API_KEY",
            "ollama": "",
        }
        env_var = env_map[self.provider]
        return os.getenv(env_var, "").strip() if env_var else ""


class LLMError(RuntimeError):
    pass


def _extract_json(raw_text: str) -> str:
    text = raw_text.strip()
    fence_match = re.search(r"```(?:json)?\s*([\s\S]*?)```", text, re.IGNORECASE)
    if fence_match:
        text = fence_match.group(1).strip()
    start, end = text.find("{"), text.rfind("}")
    if start != -1 and end > start:
        return text[start : end + 1]
    return text


class LLMClient:
    """Thin provider-agnostic wrapper: await llm.complete(prompt, schema)."""

    def __init__(self, config: LLMConfig) -> None:
        self.config = config

    async def complete(
        self,
        prompt: str,
        schema: type[T],
        system: str | None = None,
        on_retry: Callable[[str], None] | None = None,
    ) -> T:
        json_schema = json.dumps(schema.model_json_schema(), indent=2)
        full_prompt = (
            f"{prompt.strip()}\n\n"
            "Return ONLY valid JSON matching this JSON Schema (no markdown, no extra text):\n"
            f"{json_schema}"
        )

        last_err: str | Exception | None = None
        for attempt in range(self.config.max_retries + 1):
            try:
                raw = await self._call_provider(full_prompt, system=system)
                return schema.model_validate_json(_extract_json(raw))
            except httpx.HTTPStatusError as exc:
                body = exc.response.text[:600]
                last_err = f"HTTP {exc.response.status_code}: {body}"

                if exc.response.status_code == 429 and attempt < self.config.max_retries:
                    retry_after = exc.response.headers.get("retry-after")
                    delay = float(retry_after) if retry_after and retry_after.isdigit() else 10.0 * (attempt + 1)
                    m = re.search(r'"retryDelay"\s*:\s*"(\d+)s"', exc.response.text)
                    if m:
                        delay = max(delay, float(m.group(1)) + 1.0)
                    wait_s = min(delay, 65.0)
                    if on_retry:
                        on_retry(
                            f"⏳ Rate limit (429) on {self.config.provider} — waiting {wait_s:.0f}s "
                            f"before retry {attempt + 1}/{self.config.max_retries}..."
                        )
                    await asyncio.sleep(wait_s)
                    continue

                if exc.response.status_code in (500, 502, 503, 504) and attempt < self.config.max_retries:
                    if on_retry:
                        on_retry(
                            f"↻ Server error ({exc.response.status_code}) — retrying "
                            f"({attempt + 1}/{self.config.max_retries})..."
                        )
                    await asyncio.sleep(2.0 * (attempt + 1))
                    continue

                raise LLMError(
                    f"Provider '{self.config.provider}' ({self.config.resolved_model()}) error: {last_err}"
                ) from exc
            except (httpx.RequestError, ValidationError, ValueError) as exc:
                last_err = exc
                if attempt < self.config.max_retries:
                    if on_retry:
                        on_retry(
                            f"↻ Retrying {self.config.provider} after malformed/network response "
                            f"({attempt + 1}/{self.config.max_retries})..."
                        )
                    await asyncio.sleep(1.5 * (attempt + 1))

        raise LLMError(
            f"Provider '{self.config.provider}' ({self.config.resolved_model()}) failed after "
            f"{self.config.max_retries + 1} attempts: {last_err}"
        )

    async def _call_provider(self, prompt: str, system: str | None) -> str:
        provider = self.config.provider
        model = self.config.resolved_model()
        api_key = self.config.resolved_api_key()

        if provider != "ollama" and not api_key:
            raise LLMError(f"Missing API key for '{provider}'. Paste your key in the sidebar or set it in env/.env.")

        async with httpx.AsyncClient(timeout=self.config.timeout_seconds) as client:
            if provider == "gemini":
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
                payload: dict = {
                    "contents": [{"role": "user", "parts": [{"text": prompt}]}],
                    "generationConfig": {"responseMimeType": "application/json", "temperature": self.config.temperature},
                }
                if system:
                    payload["systemInstruction"] = {"parts": [{"text": system}]}
                resp = await client.post(
                    url,
                    headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
                    json=payload,
                )
                resp.raise_for_status()
                return resp.json()["candidates"][0]["content"]["parts"][0]["text"]

            if provider == "groq":
                url, extra = "https://api.groq.com/openai/v1/chat/completions", None
            elif provider == "openrouter":
                url = "https://openrouter.ai/api/v1/chat/completions"
                extra = {"HTTP-Referer": "https://github.com/pre-mortem-machine", "X-Title": "Pre-Mortem Machine"}
            elif provider == "ollama":
                base = (self.config.base_url or os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")).rstrip("/")
                url, api_key, extra = f"{base}/v1/chat/completions", "ollama", None
            else:
                raise LLMError(f"Unsupported provider: {provider}")

            messages = ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": prompt}]
            headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
            if extra:
                headers.update(extra)
            resp = await client.post(
                url,
                headers=headers,
                json={
                    "model": model,
                    "messages": messages,
                    "temperature": self.config.temperature,
                    "response_format": {"type": "json_object"},
                },
            )
            resp.raise_for_status()
            return resp.json()["choices"][0]["message"]["content"]


# ==============================================================================
# 4. DISK CACHE & KEYLESS PRECEDENT SEARCH
# ==============================================================================


def make_cache_key(plan_text: str, provider: str, model: str, use_search: bool) -> str:
    normalized = " ".join(plan_text.split())
    return hashlib.sha256(f"{normalized}||{provider}||{model}||{int(use_search)}".encode("utf-8")).hexdigest()[:16]


def load_cached_result(cache_key: str) -> PreMortemResult | None:
    path = CACHE_DIR / f"{cache_key}.json"
    if not path.exists():
        return None
    try:
        res = PreMortemResult.model_validate_json(path.read_text(encoding="utf-8"))
        res.cached = True
        return res
    except Exception:
        return None


def save_cached_result(cache_key: str, result: PreMortemResult) -> None:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    path = CACHE_DIR / f"{cache_key}.json"
    payload = result.model_copy(update={"cached": False}).model_dump(mode="json")
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def _sync_ddg_search(query: str, max_results: int = 4) -> list[PrecedentHit]:
    try:
        with DDGS() as ddgs:
            hits = list(ddgs.text(query, max_results=max_results))
        return [
            PrecedentHit(title=h.get("title", "Untitled"), url=h.get("href", ""), snippet=h.get("body", ""))
            for h in hits
            if h.get("body")
        ]
    except Exception:
        return []


async def search_precedents(plan_text: str) -> list[PrecedentHit]:
    first_line = next((ln.strip("#* ") for ln in plan_text.splitlines() if ln.strip()), "startup project")
    return await asyncio.to_thread(_sync_ddg_search, f"{first_line[:90]} startup failure post mortem", 4)


# ==============================================================================
# 5. PARALLEL ANALYSTS, SYNTHESIZER & AUTOPSY WRITER
# ==============================================================================


@dataclass(frozen=True)
class AnalystSpec:
    domain: Literal["technical", "financial", "human", "legal"]
    title: str
    focus: str


ANALYSTS: list[AnalystSpec] = [
    AnalystSpec(
        domain="technical",
        title="Principal Systems & Security Architect",
        focus=(
            "Single points of failure, scalability cliffs, latency/rate-limit bottlenecks, brittle third-party API "
            "or scraping dependencies, data loss, security/abuse vectors, and over-engineering traps."
        ),
    ),
    AnalystSpec(
        domain="financial",
        title="Skeptical CFO & Unit Economics Auditor",
        focus=(
            "Negative or fragile unit economics, hidden COGS (LLM inference, cloud, support, fulfillment), CAC vs LTV "
            "illusions, pricing resistance, adverse selection, cash burn, and monetization friction."
        ),
    ),
    AnalystSpec(
        domain="human",
        title="Product Adoption & Organizational Psychologist",
        focus=(
            "Behavior-change friction, distribution delusions, team skill/bandwidth gaps, bus factor, "
            "incentive misalignments, operational burnout, and customer trust collapse."
        ),
    ),
    AnalystSpec(
        domain="legal",
        title="Regulatory, IP & Platform Risk Counsel",
        focus=(
            "Privacy/compliance blockers (GDPR, CCPA, HIPAA, PCI, AI laws), copyright/IP exposure, "
            "terms-of-service ban risk from upstream platforms, liability, and consumer protection backlash."
        ),
    ),
]


async def run_premortem(
    plan_text: str,
    config: LLMConfig,
    use_search: bool = True,
    use_cache: bool = True,
    on_progress: Callable[[str, int | None], None] | None = None,
) -> PreMortemResult:
    def report(msg: str, pct: int | None = None) -> None:
        if on_progress:
            on_progress(msg, pct)

    def on_retry(msg: str) -> None:
        report(msg, None)

    model = config.resolved_model()
    cache_key = make_cache_key(plan_text, config.provider, model, use_search)

    report("Checking local disk cache...", 5)
    if use_cache:
        cached = load_cached_result(cache_key)
        if cached is not None:
            report("⚡ Loaded instantly from local disk cache!", 100)
            return cached

    llm = LLMClient(config)
    if use_search:
        report("Searching DuckDuckGo for historical failure precedents...", 12)
        precedents = await search_precedents(plan_text)
        report(
            f"📰 Found {len(precedents)} precedent(s)." if precedents else "📰 No precedents returned (continuing).",
            20,
        )
    else:
        precedents = []
        report("Skipping web precedent search.", 20)

    prec_block = (
        "\n".join(f"- {p.title}: {p.snippet} ({p.url})" for p in precedents)
        if precedents
        else "No external precedents fetched."
    )

    sem = asyncio.Semaphore(2)

    async def run_analyst(idx: int, spec: AnalystSpec) -> AnalystReport:
        await asyncio.sleep(idx * 0.75)
        async with sem:
            system = (
                f"You are a ruthless {spec.title}. Assume this project launched and failed catastrophically within 18 months. "
                "Diagnose why, strictly within your domain. Be specific to the plan—no generic platitudes."
            )
            prompt = (
                f"DOMAIN: {spec.domain}\nYOUR LENS: {spec.focus}\n\n"
                f"PROJECT PLAN:\n{plan_text}\n\n"
                f"SIMILAR PRECEDENTS:\n{prec_block}\n\n"
                f"Identify the exact unstated assumptions and 2-4 sharpest failure modes. "
                f"Set domain='{spec.domain}' and analyst_title='{spec.title}'."
            )
            return await llm.complete(prompt, AnalystReport, system=system, on_retry=on_retry)

    # 1. 4 parallel analysts (stream progress as each completes)
    report("Dispatching 4 failure analysts (Technical, Financial, Human, Legal)...", 25)
    tasks = [asyncio.create_task(run_analyst(i, spec)) for i, spec in enumerate(ANALYSTS)]
    collected: list[AnalystReport] = []
    for fut in asyncio.as_completed(tasks):
        rep = await fut
        collected.append(rep)
        pct = 25 + len(collected) * 12  # 37, 49, 61, 73
        report(f"✅ {rep.domain.title()} analyst finished ({len(collected)}/4)", pct)

    domain_order = {spec.domain: idx for idx, spec in enumerate(ANALYSTS)}
    analyst_reports = sorted(collected, key=lambda r: domain_order[r.domain])

    # 2. Single-pass synthesizer
    report("🔗 Synthesizing cross-domain cascading risks...", 78)
    reports_json = json.dumps([r.model_dump(mode="json") for r in analyst_reports], indent=2)
    synthesis = await llm.complete(
        prompt=(
            f"ORIGINAL PLAN:\n{plan_text}\n\nSPECIALIST REPORTS:\n{reports_json}\n\n"
            "Synthesize an honest viability score, the biggest blind spot, cross-domain cascading risks, "
            "and the top 5 pre-launch actions before writing code or spending money."
        ),
        schema=SynthesisReport,
        system="You are a veteran Chief Risk Officer finding cross-domain cascading failures.",
        on_retry=on_retry,
    )
    report(f"✅ Synthesis complete (Viability: {synthesis.overall_viability_score}/100)", 88)

    # 3. Autopsy from the future writer
    report("🪦 Writing 'Autopsy from the Future'...", 92)
    autopsy = await llm.complete(
        prompt=(
            f"ORIGINAL PLAN:\n{plan_text}\n\nSYNTHESIZED RISKS:\n{synthesis.model_dump_json(indent=2)}\n\n"
            "ANALYST SUMMARIES:\n"
            + "\n".join(f"- [{r.domain.upper()}] {r.executive_summary}" for r in analyst_reports)
            + "\n\nWrite the 'Autopsy from the Future' report."
        ),
        schema=AutopsyReport,
        system=(
            "You are a sharp investigative journalist writing a post-mortem from 12-24 months in the future. "
            "Make it vivid, chronological, and grounded in the plan's real mechanics."
        ),
        on_retry=on_retry,
    )
    report("✅ Pre-Mortem complete!", 100)

    title = next((ln.strip().lstrip("#").strip()[:80] for ln in plan_text.splitlines() if ln.strip()), "Untitled Plan")
    result = PreMortemResult(
        plan_title=title,
        provider=config.provider,
        model=model,
        precedents=precedents,
        analyst_reports=analyst_reports,
        synthesis=synthesis,
        autopsy=autopsy,
    )
    if use_cache:
        save_cached_result(cache_key, result)
    return result


# ==============================================================================
# 6. HISTORICAL FAILURE EVAL RUNNER
# ==============================================================================


async def run_historical_eval(
    config: LLMConfig,
    use_search: bool = False,
    on_case_progress: Callable[[str, int], None] | None = None,
) -> tuple[list[dict], float, float]:
    judge = LLMClient(config)
    rows: list[dict] = []
    total = 0
    exact = 0
    weighted = 0.0
    n_cases = len(EVAL_DATASET)

    for idx, case in enumerate(EVAL_DATASET):
        if on_case_progress:
            on_case_progress(f"Evaluating case {idx + 1}/{n_cases}: {case['name']}...", int((idx / n_cases) * 100))

        res = await run_premortem(case["plan"], config=config, use_search=use_search, use_cache=True)
        summary_parts = [
            f"BLIND SPOT: {res.synthesis.biggest_blind_spot}",
            f"AUTOPSY CAUSE: {res.autopsy.primary_cause_of_death}",
            f"AUTOPSY NARRATIVE: {res.autopsy.autopsy_narrative}",
        ]
        for rep in res.analyst_reports:
            for fm in rep.failure_modes:
                summary_parts.append(f"[{rep.domain}] {fm.title}: {fm.mechanism}")
        for cr in res.synthesis.cascading_risks:
            summary_parts.append(f"[cascade] {cr.title}: {cr.chain_reaction}")

        causes_txt = "\n".join(f"- {c}" for c in case["documented_failure_causes"])
        judgment = await judge.complete(
            prompt=(
                "Grade this Pre-Mortem output against real documented historical failure causes.\n\n"
                f"DOCUMENTED CAUSES:\n{causes_txt}\n\n"
                f"PRE-MORTEM OUTPUT:\n" + "\n".join(summary_parts) + "\n\n"
                "Rate each documented cause in exact order as 'predicted', 'partial', or 'missed' with evidence."
            ),
            schema=CaseEvaluation,
        )
        for m in judgment.matches:
            total += 1
            if m.status == "predicted":
                exact += 1
                weighted += 1.0
            elif m.status == "partial":
                weighted += 0.5
            rows.append(
                {
                    "Case": case["name"],
                    "Documented Cause": m.documented_cause,
                    "Status": m.status,
                    "Evidence": m.evidence,
                }
            )

    if on_case_progress:
        on_case_progress("Benchmark complete!", 100)

    strict_pct = (exact / total * 100) if total else 0.0
    weighted_pct = (weighted / total * 100) if total else 0.0
    return rows, strict_pct, weighted_pct


# ==============================================================================
# 7. STREAMLIT BYOK UI
# ==============================================================================


def _run_async(coro):
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, coro).result()


def _result_to_markdown(res: PreMortemResult) -> str:
    lines = [
        f"# Pre-Mortem Report: {res.plan_title}",
        f"- **Provider / Model:** `{res.provider}` / `{res.model}`",
        f"- **Viability Score:** **{res.synthesis.overall_viability_score}/100**",
        f"- **Biggest Blind Spot:** {res.synthesis.biggest_blind_spot}",
        "",
        f"## Autopsy from the Future — {res.autopsy.headline} ({res.autopsy.date_of_death})",
        f"**Primary Cause:** {res.autopsy.primary_cause_of_death}",
        "",
        *[f"- {s}" for s in res.autopsy.timeline_of_collapse],
        "",
        res.autopsy.autopsy_narrative,
        "",
        f'> *"{res.autopsy.epitaph}"*',
        "",
        "## Top Pre-Launch Actions",
        *[f"{i}. {a}" for i, a in enumerate(res.synthesis.top_5_prelaunch_actions, 1)],
        "",
        "## Specialist Analysts",
    ]
    for rep in res.analyst_reports:
        lines.append(f"### {rep.domain.title()} — {rep.analyst_title}")
        lines.append(rep.executive_summary)
        for fm in rep.failure_modes:
            lines.append(
                f"- **{fm.title}** ({fm.severity.value}/{fm.likelihood.value}): "
                f"{fm.mechanism} *Mitigation:* {fm.mitigation}"
            )
        lines.append("")
    return "\n".join(lines)


def render_streamlit_app() -> None:
    st.set_page_config(page_title="Pre-Mortem Machine", page_icon="🪦", layout="wide")
    st.title("🪦 Pre-Mortem Machine")
    st.caption(
        "Single-file $0 build: 4 parallel failure analysts + cascading synthesizer + autopsy from the future + historical eval."
    )

    with st.sidebar:
        st.header("BYOK Settings ($0 Hosting)")
        provider: Provider = st.selectbox("LLM Provider", ["gemini", "groq", "openrouter", "ollama"], index=0)
        model = st.text_input("Model", value=DEFAULT_MODELS[provider], key=f"model_{provider}")

        api_key = ""
        ollama_url = "http://localhost:11434"
        if provider == "ollama":
            ollama_url = st.text_input("Ollama Base URL", value="http://localhost:11434")
            st.info("Running locally — no API key needed.")
        else:
            api_key = st.text_input(
                f"{provider.title()} API Key (session-only)",
                type="password",
                key=f"key_{provider}",
                help="Kept in session memory only. Never written to disk.",
            )

        use_search = st.checkbox("Search precedents (DuckDuckGo)", value=True)
        use_cache = st.checkbox("Use local disk cache", value=True)
        st.divider()
        st.markdown(
            "**Free Key Links & Valid Models**\n"
            "- [Google AI Studio](https://aistudio.google.com/): `gemini-2.5-flash`, `gemini-2.0-flash`\n"
            "- [Groq Console](https://console.groq.com/): `llama-3.3-70b-versatile`\n"
            "- [OpenRouter](https://openrouter.ai/): `meta-llama/llama-3.3-70b-instruct:free`"
        )

    config = LLMConfig(
        provider=provider,
        model=model.strip() or DEFAULT_MODELS[provider],
        api_key=api_key,
        base_url=ollama_url,
    )

    tab_analyze, tab_eval = st.tabs(["🔍 Analyze a Plan", "📊 Historical Failure Eval"])

    with tab_analyze:
        if "plan_text" not in st.session_state:
            st.session_state.plan_text = SAMPLE_PLAN

        if st.button("Reset to Sample Plan"):
            st.session_state.plan_text = SAMPLE_PLAN
            st.rerun()

        plan_input = st.text_area("Paste your project / startup plan", key="plan_text", height=230)

        if st.button("Run Pre-Mortem", type="primary", use_container_width=True):
            if not plan_input.strip():
                st.warning("Paste a project plan first.")
            elif provider != "ollama" and not api_key.strip():
                st.error(f"Paste your {provider.title()} API key in the left sidebar.")
            else:
                progress_bar = st.progress(0, text="Starting Pre-Mortem...")
                with st.status("Running Pre-Mortem Machine...", expanded=True) as status:
                    log_box = st.empty()
                    completed_logs: list[str] = []

                    def on_progress(msg: str, pct: int | None = None) -> None:
                        if pct is not None:
                            progress_bar.progress(max(0, min(100, pct)), text=msg)
                        status.update(label=msg)
                        if msg.startswith(("✅", "⚡", "📰")):
                            completed_logs.append(msg)
                            log_box.markdown("\n\n".join(completed_logs))

                    try:
                        st.session_state.last_result = _run_async(
                            run_premortem(
                                plan_input,
                                config=config,
                                use_search=use_search,
                                use_cache=use_cache,
                                on_progress=on_progress,
                            )
                        )
                        status.update(label="Pre-Mortem complete!", state="complete", expanded=False)
                        progress_bar.empty()
                    except LLMError as exc:
                        status.update(label="Pre-Mortem failed", state="error", expanded=True)
                        progress_bar.empty()
                        st.error(str(exc))

        result: PreMortemResult | None = st.session_state.get("last_result")
        if result:
            st.divider()
            c1, c2, c3 = st.columns(3)
            c1.metric("Viability Score", f"{result.synthesis.overall_viability_score} / 100")
            c2.metric("Failure Modes Flagged", sum(len(r.failure_modes) for r in result.analyst_reports))
            c3.metric("Source", "Disk Cache" if result.cached else f"Live ({result.provider})")
            st.error(f"**Biggest Blind Spot:** {result.synthesis.biggest_blind_spot}")

            t_aut, t_syn, t_ana, t_pre = st.tabs(
                ["🪦 Autopsy from the Future", "🔗 Cascading Risks & Actions", "🔍 4 Analysts", "📰 Precedents"]
            )
            with t_aut:
                st.subheader(result.autopsy.headline)
                st.caption(f"{result.autopsy.date_of_death} • Primary Cause: {result.autopsy.primary_cause_of_death}")
                for step in result.autopsy.timeline_of_collapse:
                    st.markdown(f"- {step}")
                st.markdown("---")
                st.write(result.autopsy.autopsy_narrative)
                st.info(f'**Epitaph:** *"{result.autopsy.epitaph}"*')

            with t_syn:
                st.subheader("Top Pre-Launch Actions")
                for idx, act in enumerate(result.synthesis.top_5_prelaunch_actions, 1):
                    st.markdown(f"**{idx}.** {act}")
                st.subheader("Cascading Risks")
                for cr in result.synthesis.cascading_risks:
                    with st.expander(
                        f"[Priority {cr.priority_score}/10] {cr.title} ({', '.join(cr.involved_domains)})",
                        expanded=True,
                    ):
                        st.write(cr.chain_reaction)

            with t_ana:
                cols = st.columns(2)
                for idx, rep in enumerate(result.analyst_reports):
                    with cols[idx % 2]:
                        st.markdown(f"### {rep.domain.upper()} — {rep.analyst_title}")
                        st.write(rep.executive_summary)
                        for a in rep.top_assumptions_challenged:
                            st.markdown(f"- *Assumed:* {a}")
                        for fm in rep.failure_modes:
                            with st.expander(f"{fm.title} ({fm.severity.value} / {fm.likelihood.value})"):
                                st.markdown(f"**Mechanism:** {fm.mechanism}")
                                st.markdown(f"**Early Warning:** {fm.early_warning_sign}")
                                st.markdown(f"**Mitigation:** {fm.mitigation}")

            with t_pre:
                if not result.precedents:
                    st.info("No external precedents fetched.")
                for p in result.precedents:
                    st.markdown(f"**[{p.title}]({p.url})**\n\n{p.snippet}")

            st.download_button(
                "Download Markdown Report",
                data=_result_to_markdown(result),
                file_name="premortem_report.md",
                mime="text/markdown",
            )

    with tab_eval:
        st.write(
            "Runs the Pre-Mortem Machine on 4 well-documented historical failures (**Quibi**, **Juicero**, "
            "**HealthCare.gov**, **MoviePass**) with web search disabled (to prevent hindsight leakage) and "
            "scores how many real failure causes it predicts."
        )
        if st.button("Run Historical Failure Benchmark"):
            if provider != "ollama" and not api_key.strip():
                st.error(f"Paste your {provider.title()} API key in the left sidebar.")
            else:
                eval_bar = st.progress(0, text="Starting historical benchmark...")
                try:
                    rows, strict_pct, weighted_pct = _run_async(
                        run_historical_eval(
                            config,
                            use_search=False,
                            on_case_progress=lambda msg, pct: eval_bar.progress(pct, text=msg),
                        )
                    )
                    eval_bar.empty()
                    st.session_state.eval_out = (rows, strict_pct, weighted_pct)
                except LLMError as exc:
                    eval_bar.empty()
                    st.error(str(exc))

        if "eval_out" in st.session_state:
            rows, strict_pct, weighted_pct = st.session_state.eval_out
            m1, m2 = st.columns(2)
            m1.metric("Strict Recall (predicted only)", f"{strict_pct:.1f}%")
            m2.metric("Weighted Recall (partial = 0.5)", f"{weighted_pct:.1f}%")
            st.dataframe(rows, use_container_width=True, hide_index=True)


# ==============================================================================
# 8. CLI & AUTO-STREAMLIT ENTRYPOINT
# ==============================================================================


def run_cli() -> None:
    _load_dotenv_if_present()
    parser = argparse.ArgumentParser(description="Pre-Mortem Machine (Single-File App)")
    parser.add_argument("plan_file", nargs="?", type=Path, help="Path to a markdown/text plan file")
    parser.add_argument("--sample", action="store_true", help="Run on the built-in FitTwin AI sample plan")
    parser.add_argument("--eval", action="store_true", help="Run historical failure recall eval")
    parser.add_argument(
        "--provider",
        choices=["gemini", "groq", "openrouter", "ollama"],
        default=os.getenv("PREMORTEM_PROVIDER", "gemini"),
    )
    parser.add_argument("--model", default=os.getenv("PREMORTEM_MODEL") or None)
    parser.add_argument("--api-key", default=None)
    parser.add_argument("--no-search", action="store_true")
    parser.add_argument("--no-cache", action="store_true")
    args = parser.parse_args()

    provider: Provider = args.provider
    config = LLMConfig(provider=provider, model=args.model or DEFAULT_MODELS[provider], api_key=args.api_key)

    if args.eval:
        rows, strict_pct, weighted_pct = asyncio.run(
            run_historical_eval(
                config,
                use_search=False,
                on_case_progress=lambda msg, pct: print(f"[{pct:3d}%] {msg}"),
            )
        )
        for r in rows:
            print(f"[{r['Status'].upper():9}] {r['Case']} :: {r['Documented Cause']}\n   -> {r['Evidence']}")
        print(f"\nStrict Recall: {strict_pct:.1f}% | Weighted Recall: {weighted_pct:.1f}%")
        return

    if args.sample:
        plan_text = SAMPLE_PLAN
    elif args.plan_file:
        plan_text = args.plan_file.read_text(encoding="utf-8")
    else:
        from streamlit.web import cli as stcli

        print("Launching Streamlit UI...")
        sys.argv = ["streamlit", "run", str(Path(__file__).resolve())]
        sys.exit(stcli.main())

    res = asyncio.run(
        run_premortem(
            plan_text,
            config=config,
            use_search=not args.no_search,
            use_cache=not args.no_cache,
            on_progress=lambda msg, pct: print(f"[{pct if pct is not None else '...':>3}] {msg}"),
        )
    )
    print(_result_to_markdown(res))


def _in_streamlit() -> bool:
    try:
        return st.runtime.exists()
    except Exception:
        return False


if __name__ == "__main__":
    if _in_streamlit():
        render_streamlit_app()
    else:
        run_cli()
