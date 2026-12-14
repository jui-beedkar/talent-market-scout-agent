"""Graph node implementations and conditional routing helpers."""

from __future__ import annotations

import json
import logging
import re
from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langgraph.types import interrupt

from app.config import Settings, get_settings
from app.graph.state import AgentState
from app.providers.base import (
    deduplicate_postings,
    is_posting_geographically_relevant,
    resolve_target_country,
)
from app.schemas import ClarityAssessment, HiringRequest, JobPosting, SearchPlan

from app.analysis import (
    assess_confidence,
    assess_outlook,
    compute_market_analytics,
    extract_skills_with_llm,
    generate_brief,
)
from app.analysis.output_writer import new_run_id, write_run_artifacts

logger = logging.getLogger(__name__)

_SENIORITY_PREFIX_RE = re.compile(
    r"^(senior|sr\.?|junior|jr\.?|lead|principal|staff|intern|associate|entry[- ]level)\s+",
    re.IGNORECASE,
)

# Generic clarification keys emitted by the UI (e.g. ``answer_1``, ``q2``) carry
# no semantics on their own, so the trailing number is used to map them back to
# the clarifying question they answer.
_ANSWER_INDEX_RE = re.compile(r"(\d+)")

_ROLE_TOKENS = (
    "role",
    "title",
    "discipline",
    "special",
    "function",
    "position",
    "track",
)
_LOCATION_TOKENS = (
    "location",
    "city",
    "target_city",
    "region",
    "state",
    "country",
    "market",
    "area",
    "where",
)


def _coerce_request(raw: HiringRequest | dict[str, Any]) -> HiringRequest:
    if isinstance(raw, HiringRequest):
        return raw
    return HiringRequest.model_validate(raw)


def _infer_country_code(*locations: str | None) -> str | None:
    """Resolve the market country from location cues via the shared resolver.

    Delegates to :func:`resolve_target_country` so the graph and provider registry
    use one authoritative path. Returns ``None`` when the country cannot be
    determined — it never falls back to a silent default such as US.
    """
    return resolve_target_country(None, *locations)


def _country_label(country_code: str | None) -> str:
    """Human-readable market label for notes, tolerating an unresolved country."""
    return country_code.upper() if country_code else "unresolved market"


def _format_clarification_summary(
    questions: list[str],
    answers: dict[str, str] | list[str] | str | None,
) -> str:
    if answers is None:
        return "None"
    if isinstance(answers, str):
        return answers.strip() or "None"
    if isinstance(answers, list):
        pairs = []
        for idx, ans in enumerate(answers):
            q = questions[idx] if idx < len(questions) else f"Question {idx + 1}"
            pairs.append(f"{q} -> {str(ans).strip()}")
        return "; ".join(pairs) if pairs else "None"
    pairs = [f"{k}: {str(v).strip()}" for k, v in answers.items() if str(v).strip()]
    return "; ".join(pairs) if pairs else "None"


def _classify_answer_hint(
    key: str,
    position: int,
    questions: list[str] | None,
) -> str:
    """Return the lowercased text used to classify a clarification answer key.

    Real UI clients submit generic keys (``answer_1``, ``answer_2``) that contain
    no role/location vocabulary. For those, the clarifying question at the
    answered position is used as the classification hint so the answer can still
    refine the role/location used for the search.
    """
    key_lower = key.strip().lower()
    if any(tok in key_lower for tok in (*_LOCATION_TOKENS, *_ROLE_TOKENS)):
        return key_lower

    match = _ANSWER_INDEX_RE.search(key_lower)
    question_index = (int(match.group(1)) - 1) if match else position
    if questions and 0 <= question_index < len(questions):
        return questions[question_index].strip().lower()
    return key_lower


def _apply_clarifications_to_request(
    request: HiringRequest,
    answers: dict[str, str] | list[str] | str | None,
    questions: list[str] | None = None,
) -> tuple[str, str]:
    """Derive refined (role, location) from structured or text clarification answers."""
    role = request.role
    location = request.location

    if isinstance(answers, dict):
        for position, (key, value) in enumerate(answers.items()):
            cleaned = str(value).strip()
            if not cleaned:
                continue
            hint = _classify_answer_hint(key, position, questions)
            if any(tok in hint for tok in _LOCATION_TOKENS):
                location = cleaned
            elif any(tok in hint for tok in _ROLE_TOKENS):
                role = cleaned
    elif isinstance(answers, list):
        non_empty = [str(item).strip() for item in answers if str(item).strip()]
        if len(non_empty) >= 1 and len(request.role.split()) <= 2:
            role = non_empty[0]
        if len(non_empty) >= 2:
            location = non_empty[1]

    return role, location


def _extract_tool_payloads(content: Any) -> tuple[list[dict[str, Any]], list[str]]:
    """Parse ToolMessage content whether given as JSON string, dict, or content-block list."""
    payloads: list[dict[str, Any]] = []
    parse_errors: list[str] = []

    if isinstance(content, dict):
        return [content], []

    if isinstance(content, str):
        try:
            decoded = json.loads(content)
        except (TypeError, ValueError) as exc:
            return [], [f"Malformed tool JSON output: {exc}"]
        if isinstance(decoded, dict):
            return [decoded], []
        if isinstance(decoded, list):
            content = decoded
        else:
            return [], ["Unexpected non-object tool output."]

    if isinstance(content, list):
        for item in content:
            if isinstance(item, dict):
                if "text" in item and isinstance(item["text"], str):
                    sub_payloads, sub_errors = _extract_tool_payloads(item["text"])
                    payloads.extend(sub_payloads)
                    parse_errors.extend(sub_errors)
                else:
                    payloads.append(item)
            elif isinstance(item, str):
                sub_payloads, sub_errors = _extract_tool_payloads(item)
                payloads.extend(sub_payloads)
                parse_errors.extend(sub_errors)
            else:
                parse_errors.append(
                    f"Unexpected tool content block type: {type(item).__name__}"
                )
        return payloads, parse_errors

    return [], [f"Unsupported tool message content type: {type(content).__name__}"]


def _build_search_instruction(
    request: HiringRequest,
    plan: SearchPlan,
    clarification_text: str,
    *,
    is_retry: bool,
) -> str:
    lines = [
        "Search job postings using the `search_jobs` tool.",
        f"Primary query/role: {plan.primary_role}",
        f"Location/city: {plan.location_query or '(broad / no city filter)'}",
        f"Country/market hint: {plan.country_code or 'unspecified (never assume a default country)'}",
        f"Title variants to consider: {', '.join(plan.title_variants) if plan.title_variants else plan.primary_role}",
        f"Target result limit: {min(plan.target_postings, 50)}",
    ]
    if request.seniority:
        lines.append(f"Seniority: {request.seniority}")
    if request.work_mode != "unspecified":
        lines.append(f"Work mode preference: {request.work_mode}")
    if clarification_text != "None":
        lines.append(f"User clarifications: {clarification_text}")
    if is_retry and plan.broadening_notes:
        lines.append(f"Search broadening applied: {plan.broadening_notes[-1]}")
        lines.append("Execute `search_jobs` with these broadened parameters now.")
    else:
        lines.append("Call `search_jobs` with the best query and location.")
    return "\n".join(lines)


class GraphNodes:
    """Container binding configured LLM/settings to LangGraph node functions."""

    def __init__(
        self,
        *,
        llm: BaseChatModel,
        tools: list[Any],
        settings: Settings | None = None,
        min_postings: int | None = None,
        max_retries: int | None = None,
        max_tool_iterations: int = 3,
    ) -> None:
        self.llm = llm
        self.tools = tools
        self.llm_with_tools = llm.bind_tools(tools)
        self.settings = settings or get_settings()
        self.min_postings = (
            min_postings if min_postings is not None else self.settings.min_postings_threshold
        )
        self.max_retries = (
            max_retries if max_retries is not None else self.settings.max_broaden_retries
        )
        self.max_tool_iterations = max(1, max_tool_iterations)

    def intake_clarity(self, state: AgentState) -> dict[str, Any]:
        """Validate hiring request and assess whether role/location require clarification."""
        request = _coerce_request(state["hiring_request"])
        errors = list(state.get("errors") or [])

        structured_llm = self.llm.with_structured_output(ClarityAssessment)
        prompt = [
            SystemMessage(
                content=(
                    "You are a recruiting market analyst evaluating whether a hiring request "
                    "is specific enough to search real job boards.\n"
                    "Mark is_clear=True if both role and location are reasonably specific "
                    "(e.g., 'Data Analyst' in 'Bangalore', or 'Python Backend Engineer' in 'London').\n"
                    "Mark is_clear=False if the role is overly broad (e.g., 'Engineer', 'Manager', 'Developer') "
                    "or the location is too broad/ambiguous (e.g., an entire large state like 'Texas' "
                    "when city vs statewide scope matters). When is_clear=False, ask 1 to 3 concise, "
                    "targeted clarifying questions."
                )
            ),
            HumanMessage(
                content=(
                    f"Role: {request.role}\n"
                    f"Location: {request.location}\n"
                    f"Seniority: {request.seniority or 'unspecified'}\n"
                    f"Work mode: {request.work_mode}\n"
                    f"Preferred currency: {request.preferred_currency or 'unspecified'}"
                )
            ),
        ]

        try:
            assessment = structured_llm.invoke(prompt)
            if not isinstance(assessment, ClarityAssessment):
                assessment = ClarityAssessment.model_validate(assessment)
        except Exception as exc:  # noqa: BLE001
            safe_err = self.settings.redact_secrets(f"Clarity assessment fallback: {exc}")
            logger.warning(safe_err)
            errors.append(safe_err)
            assessment = ClarityAssessment(
                is_clear=True,
                ambiguities=[],
                clarifying_questions=[],
                reasoning="Proceeded with original request after structured clarity check error.",
            )

        return {
            "hiring_request": request,
            "clarity_assessment": assessment,
            "clarification_answers": state.get("clarification_answers"),
            "postings": list(state.get("postings") or []),
            "search_attempts": state.get("search_attempts", 0),
            "tool_iterations": 0,
            "errors": errors,
            "source_metadata": list(state.get("source_metadata") or []),
            "processed_tool_call_ids": list(state.get("processed_tool_call_ids") or []),
            "run_notes": list(state.get("run_notes") or []),
            "final_brief": None,
            "run_id": new_run_id(),
        }

    def clarify(self, state: AgentState) -> dict[str, Any]:
        """Pause execution via LangGraph interrupt() until the user supplies answers."""
        assessment = state.get("clarity_assessment")
        request = _coerce_request(state["hiring_request"])
        questions = assessment.clarifying_questions if assessment else []
        ambiguities = assessment.ambiguities if assessment else []

        answers = interrupt(
            {
                "role": request.role,
                "location": request.location,
                "ambiguities": ambiguities,
                "questions": questions,
            }
        )
        return {"clarification_answers": answers}

    def plan_search(self, state: AgentState) -> dict[str, Any]:
        """Create initial SearchPlan and queue the first search instruction message."""
        request = _coerce_request(state["hiring_request"])
        assessment = state.get("clarity_assessment")
        answers = state.get("clarification_answers")
        questions = assessment.clarifying_questions if assessment else []
        run_notes = list(state.get("run_notes") or [])

        refined_role, refined_location = _apply_clarifications_to_request(
            request, answers, questions
        )
        country_code = _infer_country_code(refined_location, request.location)
        plan = SearchPlan(
            primary_role=refined_role,
            title_variants=[refined_role],
            location_query=refined_location,
            country_code=country_code,
            target_postings=request.target_postings,
            broadening_notes=[],
        )

        clarification_text = _format_clarification_summary(questions, answers)
        if clarification_text != "None":
            run_notes.append(f"Clarifications applied: {clarification_text}")

        instruction = _build_search_instruction(
            request,
            plan,
            clarification_text,
            is_retry=False,
        )
        return {
            "search_plan": plan,
            "tool_iterations": 0,
            "run_notes": run_notes,
            "messages": [
                SystemMessage(
                    content=(
                        "You are a Talent Market Scout gathering real job postings. "
                        "Use the `search_jobs` tool to fetch postings matching the search plan, "
                        "preserving the exact requested/clarified location and country code. "
                        "Do not invent or fabricate job postings. If `search_jobs` reports a "
                        "provider coverage limitation for the requested geography, do not drop "
                        "the location or country to gather irrelevant postings—summarize the "
                        "limitation and stop calling tools."
                    )
                ),
                HumanMessage(content=instruction),
            ],
        }

    def fetch_agent(self, state: AgentState) -> dict[str, Any]:
        """Invoke Gemini (with search_jobs bound) to decide tool calls or conclude fetching."""
        iterations = state.get("tool_iterations", 0)
        messages = list(state.get("messages") or [])
        errors = list(state.get("errors") or [])

        # On reaching max_tool_iterations, invoke without tools so Gemini returns a clean
        # final AIMessage instead of emitting unexecuted tool_calls.
        model = self.llm_with_tools if iterations < self.max_tool_iterations else self.llm
        try:
            response = model.invoke(messages)
        except Exception as exc:  # noqa: BLE001
            safe_err = self.settings.redact_secrets(f"Fetch agent error: {exc}")
            logger.warning(safe_err)
            errors.append(safe_err)
            response = AIMessage(content="Stopping tool execution due to model invocation error.")

        if iterations >= self.max_tool_iterations and getattr(response, "tool_calls", None):
            errors.append("Tool iteration limit reached; stopped further tool execution.")
            response = AIMessage(
                content="Tool iteration limit reached; stopped further tool execution."
            )

        return {
            "messages": [response],
            "tool_iterations": iterations + 1,
            "errors": errors,
        }

    def process_results(self, state: AgentState) -> dict[str, Any]:
        """Parse ToolMessages from the latest search attempt, normalize, and deduplicate."""
        request = _coerce_request(state["hiring_request"])
        plan = state.get("search_plan")
        target_country = (
            plan.country_code
            if plan is not None
            else _infer_country_code(request.location)
        )

        messages = list(state.get("messages") or [])
        existing_postings = list(state.get("postings") or [])
        source_metadata = list(state.get("source_metadata") or [])
        errors = list(state.get("errors") or [])
        run_notes = list(state.get("run_notes") or [])
        processed_ids = list(state.get("processed_tool_call_ids") or [])
        seen_tool_ids = set(processed_ids)

        # Only parse ToolMessages emitted after the latest HumanMessage (this search attempt).
        last_human_idx = -1
        for idx, msg in enumerate(messages):
            if isinstance(msg, HumanMessage):
                last_human_idx = idx
        attempt_messages = messages[last_human_idx + 1 :] if last_human_idx >= 0 else messages

        new_postings: list[JobPosting] = []
        rejected_geo = 0
        for idx, msg in enumerate(attempt_messages):
            if not isinstance(msg, ToolMessage):
                continue

            tool_key = getattr(msg, "tool_call_id", None) or getattr(msg, "id", None) or f"idx:{last_human_idx + 1 + idx}"
            if tool_key in seen_tool_ids:
                continue
            seen_tool_ids.add(tool_key)
            processed_ids.append(tool_key)

            payloads, parse_errors = _extract_tool_payloads(msg.content)
            errors.extend(parse_errors)

            for payload in payloads:
                if payload.get("error"):
                    errors.append(str(payload["error"]))

                for src in payload.get("sources") or []:
                    if isinstance(src, dict):
                        source_metadata.append(src)
                        for src_err in src.get("errors") or []:
                            formatted_err = f"{src.get('provider', 'provider')}: {src_err}"
                            errors.append(formatted_err)
                            if src.get("coverage_limited") and formatted_err not in run_notes:
                                run_notes.append(formatted_err)

                for raw_posting in payload.get("postings") or []:
                    try:
                        posting = JobPosting.model_validate(raw_posting)
                    except Exception as exc:  # noqa: BLE001
                        errors.append(f"Skipped invalid normalized posting: {exc}")
                        continue
                    if not is_posting_geographically_relevant(posting, target_country):
                        rejected_geo += 1
                        continue
                    new_postings.append(posting)

        if rejected_geo:
            geo_note = (
                f"Rejected {rejected_geo} geographically irrelevant posting(s) for "
                f"target market '{_country_label(target_country)}'."
            )
            errors.append(geo_note)
            run_notes.append(geo_note)

        deduped_postings, _ = deduplicate_postings(existing_postings + new_postings)
        return {
            "postings": deduped_postings,
            "source_metadata": source_metadata,
            "errors": errors,
            "run_notes": run_notes,
            "processed_tool_call_ids": processed_ids,
            "search_attempts": state.get("search_attempts", 0) + 1,
        }

    def broaden_search(self, state: AgentState) -> dict[str, Any]:
        """Broaden role keywords for retries while keeping clarified location/country authoritative."""
        request = _coerce_request(state["hiring_request"])
        run_notes = list(state.get("run_notes") or [])
        plan = state.get("search_plan")
        if plan is None:
            assessment = state.get("clarity_assessment")
            questions = assessment.clarifying_questions if assessment else []
            refined_role, refined_location = _apply_clarifications_to_request(
                request, state.get("clarification_answers"), questions
            )
            plan = SearchPlan(
                primary_role=refined_role,
                title_variants=[refined_role],
                location_query=refined_location,
                country_code=_infer_country_code(refined_location, request.location),
                target_postings=request.target_postings,
            )
        else:
            plan = plan.model_copy(deep=True)

        retry_number = state.get("search_attempts", 1)
        if retry_number == 1:
            stripped_role = _SENIORITY_PREFIX_RE.sub("", plan.primary_role).strip()
            if stripped_role and stripped_role.lower() != plan.primary_role.lower():
                plan.primary_role = stripped_role
                note = (
                    f"Retry 1: removed seniority qualifier, searching '{stripped_role}' "
                    f"in '{plan.location_query}' ({_country_label(plan.country_code)})."
                )
            else:
                tokens = plan.primary_role.split()
                broadened_role = " ".join(tokens[-2:]) if len(tokens) > 2 else plan.primary_role
                if broadened_role != plan.primary_role:
                    plan.primary_role = broadened_role
                    note = (
                        f"Retry 1: broadened role keywords to '{broadened_role}' "
                        f"in '{plan.location_query}' ({_country_label(plan.country_code)})."
                    )
                else:
                    note = (
                        f"Retry 1: expanding title variants for '{plan.primary_role}' "
                        f"while keeping location '{plan.location_query}' ({_country_label(plan.country_code)})."
                    )
        else:
            # Retry 2: broaden role keywords/variants further without ever discarding location_query or country_code.
            tokens = plan.primary_role.split()
            if len(tokens) > 1:
                core_role = tokens[-1]
                if core_role not in plan.title_variants:
                    plan.title_variants.append(core_role)
                note = (
                    f"Retry 2: added broader keyword variant '{core_role}' while keeping "
                    f"authoritative location '{plan.location_query}' ({_country_label(plan.country_code)})."
                )
            else:
                note = (
                    f"Retry 2: final broadened attempt for '{plan.primary_role}' in "
                    f"'{plan.location_query}' ({_country_label(plan.country_code)})."
                )

        if plan.primary_role not in plan.title_variants:
            plan.title_variants.append(plan.primary_role)
        plan.broadening_notes.append(note)
        run_notes.append(note)

        assessment = state.get("clarity_assessment")
        questions = assessment.clarifying_questions if assessment else []
        clarification_text = _format_clarification_summary(
            questions, state.get("clarification_answers")
        )
        instruction = _build_search_instruction(
            request,
            plan,
            clarification_text,
            is_retry=True,
        )

        return {
            "search_plan": plan,
            "tool_iterations": 0,
            "run_notes": run_notes,
            "messages": [HumanMessage(content=instruction)],
        }

    def finalize(self, state: AgentState) -> dict[str, Any]:
        """Terminal Milestone 2 node (leaves analytics/brief generation for Milestone 3)."""
        return {"final_brief": state.get("final_brief")}

    def analyze_market(self, state: AgentState) -> dict[str, Any]:
        """Milestone 3: compute deterministic analytics, LLM skills, confidence, outlook.

        Runs when the search phase concludes (sufficient postings, coverage-limited
        zero-posting market, or retries exhausted). Never fabricates data; an
        unsupported market with zero postings still flows through to reporting.
        """
        request = _coerce_request(state["hiring_request"])
        plan = state.get("search_plan")
        postings = list(state.get("postings") or [])
        source_metadata = list(state.get("source_metadata") or [])
        errors = list(state.get("errors") or [])
        run_notes = list(state.get("run_notes") or [])

        # 1. Deterministic analytics (counts, employers, recency, compensation, skills).
        analytics = compute_market_analytics(
            postings,
            source_metadata,
            request,
            plan,
        )

        # 2. LLM-based skill extraction from descriptions (batched <= 200).
        llm_skills: dict[str, list[str]] = {}
        if postings:
            try:
                llm_skills = extract_skills_with_llm(self.llm, postings)
            except Exception as exc:  # noqa: BLE001
                safe_err = self.settings.redact_secrets(f"Skill extraction error: {exc}")
                logger.warning(safe_err)
                errors.append(safe_err)
                llm_skills = {}

        # Recompute analytics with LLM-merged skills when extraction succeeded.
        if llm_skills:
            analytics = compute_market_analytics(
                postings,
                source_metadata,
                request,
                plan,
                llm_skills=llm_skills,
            )

        # 3. Confidence assessment with reason.
        confidence_level, confidence_reason = assess_confidence(
            analytics,
            request,
            source_metadata,
            self.min_postings,
        )

        # 4. Hiring outlook with evidence-backed reason.
        outlook = assess_outlook(analytics, confidence_level, request)

        return {
            "market_analytics": analytics,
            "llm_skills": llm_skills,
            "confidence_level": confidence_level,
            "confidence_reason": confidence_reason,
            "hiring_outlook": outlook,
            "errors": errors,
            "run_notes": run_notes,
        }

    def generate_brief(self, state: AgentState) -> dict[str, Any]:
        """Milestone 3: assemble the final MarketBrief and write brief.json/brief.md."""
        request = _coerce_request(state["hiring_request"])
        plan = state.get("search_plan")
        analytics = state.get("market_analytics")
        confidence_level = state.get("confidence_level")
        confidence_reason = state.get("confidence_reason") or ""
        outlook = state.get("hiring_outlook")
        llm_skills = state.get("llm_skills") or {}
        source_metadata = list(state.get("source_metadata") or [])
        run_notes = list(state.get("run_notes") or [])
        errors = list(state.get("errors") or [])

        resolved_role = getattr(plan, "primary_role", None) or getattr(request, "role", "the requested role")
        resolved_location = getattr(plan, "location_query", None) or getattr(request, "location", "the requested location")

        brief = generate_brief(
            analytics=analytics,
            confidence_level=confidence_level or "Low",
            confidence_reason=confidence_reason,
            outlook=outlook,
            request=request,
            llm_skills=llm_skills,
            source_metadata=source_metadata,
            run_notes=run_notes,
            resolved_role=resolved_role,
            resolved_location=resolved_location,
        )

        # Persist per-run artifacts under output/runs/<run_id>/.
        run_id = state.get("run_id") or new_run_id()
        try:
            write_run_artifacts(
                run_id=run_id,
                hiring_request=request,
                clarity_assessment=state.get("clarity_assessment"),
                clarification_answers=state.get("clarification_answers"),
                search_plan=plan,
                source_metadata=source_metadata,
                postings=list(state.get("postings") or []),
                analytics=analytics,
                brief=brief,
                errors=errors,
                run_notes=run_notes,
            )
            run_notes.append(
                f"Run artifacts written to output/runs/{run_id}/"
                f" (brief.json, brief.md, transcript.json, postings.json, analytics.json, run_metadata.json)."
            )
        except Exception as exc:  # noqa: BLE001
            safe_err = self.settings.redact_secrets(f"Run artifact write error: {exc}")
            logger.warning(safe_err)
            errors.append(safe_err)

        return {
            "final_brief": brief,
            "run_notes": run_notes,
            "errors": errors,
        }

    # --- Conditional Routers ---

    def route_after_clarity(self, state: AgentState) -> str:
        """Route to 'clarify' when ambiguous, otherwise skip straight to 'plan_search'."""
        assessment = state.get("clarity_assessment")
        if assessment is not None and not assessment.is_clear and assessment.clarifying_questions:
            return "clarify"
        return "plan_search"

    def route_after_fetch_agent(self, state: AgentState) -> str:
        """Route to ToolNode if Gemini requested tools within the iteration guard."""
        messages = state.get("messages") or []
        if not messages:
            return "process_results"
        last = messages[-1]
        tool_calls = getattr(last, "tool_calls", None) or []
        iterations = state.get("tool_iterations", 0)
        if tool_calls and iterations <= self.max_tool_iterations:
            return "tools"
        return "process_results"

    def route_after_results(self, state: AgentState) -> str:
        """Route to 'analyze_market' when the search phase concludes, or
        'broaden_search' when retries remain. An unsupported market with zero
        postings still reaches 'analyze_market' so a useful report is made."""
        postings = state.get("postings") or []
        attempts = state.get("search_attempts", 0)
        if len(postings) >= self.min_postings:
            return "analyze_market"
        source_metadata = state.get("source_metadata") or []
        if (
            not postings
            and source_metadata
            and all(bool(src.get("coverage_limited")) for src in source_metadata)
        ):
            return "analyze_market"
        if attempts <= self.max_retries:
            return "broaden_search"
        return "analyze_market"
