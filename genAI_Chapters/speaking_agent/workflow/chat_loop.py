import logging
import math
import uuid
from dataclasses import dataclass, replace

from google.genai import types

from core.config import settings
from core.messages import EXECUTED_BUT_NO_REPLY, FAILED_REPLY, REASK_PREFIX
from core.errors import AudioError, LLMError, SpeechError
from database.repository import latest_conversation_id, load_turns
from llms import chat, history
from llms.context import (
    BuiltContext,
    ContextParams,
    ConversationState,
    build_context,
    state_from_docs,
)
from llms.usage import compute_footprint, sum_usage
from models.schemas import (
    LLMCallRecord,
    PendingAction,
    ToolCallRecord,
    TurnStatus,
    UsageTotals,
)
from tools.session import END_SESSION_TOOL
from speech import audio, microphone, stt, tts, text_cleaner
from workflow.action_confirmation import PendingActionResolution, resolve_pending_action
from workflow.confirmation_message import build_confirmation_message
from workflow.resume import pending_from_docs
from workflow.tool_loop import run_tool_loop
from workflow.turn_persistence import commit_and_persist_turn

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class TurnMetrics:
    usage_totals: UsageTotals | None
    footprint_tokens: int | None
    footprint_source: str | None
    actual_first_prompt_tokens: int | None
    prediction_error_pct: float | None


@dataclass
class TurnExecutionResult:
    history: list[types.Content]
    tool_records: list[ToolCallRecord]
    llm_calls: list[LLMCallRecord]
    status: TurnStatus
    assistant_message: str | None
    pending_action: PendingAction | None
    failure_reason: str | None


# ---------- turn execution ----------

def _has_unanswered_call(contents: list[types.Content]) -> bool:
    last = contents[-1]
    return last.role == "model" and any(p.function_call for p in last.parts or [])

def _session_ended(execution: TurnExecutionResult) -> bool:
    """LLM ne end_session tool chalaya: reply bolne ke baad loop band."""
    return any(
        r.tool_name == END_SESSION_TOOL and r.status == "success"
        for r in execution.tool_records
    )

def _unqueued_note(records: list[ToolCallRecord]) -> str:
    extra = sum(r.status == "awaiting_confirmation" for r in records) - 1
    if extra <= 0:
        return ""
    return f" {extra} more action(s) also need confirmation and were not queued. Ask again after this one."


def _recover_executed_turn(execution: TurnExecutionResult) -> TurnExecutionResult:
    """Failed turn mein tool chal chuka ho toh usko history mein retain karo."""
    executed = any(r.status != "awaiting_confirmation" for r in execution.tool_records)
    if execution.status != "failed" or not executed or _has_unanswered_call(execution.history):
        return execution
    return replace(
        execution,
        history=history.append_model_text(execution.history, EXECUTED_BUT_NO_REPLY),
        status="partial_failure",
        assistant_message=EXECUTED_BUT_NO_REPLY,
    )


def _apply_gate(
    execution: TurnExecutionResult,
) -> tuple[TurnExecutionResult, str | None]:
    """Awaiting turn ko gate message do. Returns (execution, spoken_message)."""
    pending = execution.pending_action
    if execution.status != "awaiting_confirmation" or pending is None:
        return execution, None

    message = build_confirmation_message(pending, settings.working_directory)
    note = _unqueued_note(execution.tool_records)
    display = message.display + note
    return (
        replace(
            execution,
            history=history.append_model_text(execution.history, display),
            assistant_message=display,
        ),
        message.spoken + note,
    )


def _process_model_turn(
    current: list[types.Content],
    context_contents: list[types.Content],
    tool_records: list[ToolCallRecord],
    llm_calls: list[LLMCallRecord],
) -> TurnExecutionResult:
    """Execute the initial LLM response and its tool loop for one turn."""
    status: TurnStatus = "success"
    assistant_message: str | None = None
    pending_action: PendingAction | None = None
    failure_reason: str | None = None

    try:
        response, call = chat.generate_content(
            history=context_contents + current,
            iteration=1,
        )
        llm_calls.append(call)

        tool_result = run_tool_loop(
            response=response,
            history=current,
            tool_records=tool_records,
            llm_calls=llm_calls,
            context_contents=context_contents,
        )

        response = tool_result.response
        current = tool_result.history

        if tool_result.requires_confirmation:
            pending_action = tool_result.pending_action
            status = "awaiting_confirmation"

        if status != "awaiting_confirmation":
            assistant_message = response.text or ""
            current = history.append_assistant(
                history=current,
                response=response,
            )

            if any(record.status == "error" for record in tool_records):
                status = "partial_failure"

    except LLMError as exc:
        status = "failed"
        failure_reason = f"LLMError: {exc}"[:300]

    except Exception as exc:
        logger.exception("Unexpected failure in turn")
        status = "failed"
        failure_reason = f"{type(exc).__name__}: {exc}"[:300]

    return TurnExecutionResult(
        history=current,
        tool_records=tool_records,
        llm_calls=llm_calls,
        status=status,
        assistant_message=assistant_message,
        pending_action=pending_action,
        failure_reason=failure_reason,
    )


# ---------- metrics and persistence ----------

def _calculate_turn_metrics(
    llm_calls: list[LLMCallRecord],
    status: TurnStatus,
    user_text: str,
    turn_contents: list[types.Content],
    predicted_prompt_tokens: int,
    has_unsent_tail: bool = False,
) -> TurnMetrics:
    """Calculate usage, token footprint, and prompt prediction metrics."""
    usage_totals = sum_usage(llm_calls) if llm_calls else None

    footprint_tokens: int | None = None
    footprint_source: str | None = None

    # Failed turn ya bina LLM call ke footprint ka matlab nahi.
    if status != "failed" and llm_calls:
        # Awaiting turn mein gate ka function_response + hamara message
        # kisi LLM call ko nahi gaye, wo E_tail hai.
        tail = (
            turn_contents[-2:]
            if status == "awaiting_confirmation" or has_unsent_tail
            else []
        )

        footprint_tokens, footprint_source = compute_footprint(
            calls=llm_calls,
            user_text=user_text,  # speech text nahi, jo history mein gaya wo
            tail_contents=tail,
            turn_contents=turn_contents,
        )

    actual_first_prompt_tokens: int | None = None
    prediction_error_pct: float | None = None

    if llm_calls and llm_calls[0].usage.source == "api":
        actual = llm_calls[0].usage.prompt_tokens

        if actual:
            actual_first_prompt_tokens = actual
            prediction_error_pct = round(
                (predicted_prompt_tokens - actual) / actual * 100,
                1,
            )

    return TurnMetrics(
        usage_totals=usage_totals,
        footprint_tokens=footprint_tokens,
        footprint_source=footprint_source,
        actual_first_prompt_tokens=actual_first_prompt_tokens,
        prediction_error_pct=prediction_error_pct,
    )


def _finalize_turn(
    *,
    state: ConversationState,
    turn_index: int,
    user_message: str,
    model_input: str,
    execution: TurnExecutionResult,
    has_unsent_tail: bool,
    built: BuiltContext,
) -> None:
    """Metrics nikalo aur turn ko state mein commit + DB mein persist karo."""
    metrics = _calculate_turn_metrics(
        llm_calls=execution.llm_calls,
        status=execution.status,
        user_text=model_input,
        turn_contents=execution.history,
        predicted_prompt_tokens=built.info.predicted_prompt_tokens,
        has_unsent_tail=has_unsent_tail,
    )

    if metrics.actual_first_prompt_tokens:
        built.info.actual_first_prompt_tokens = metrics.actual_first_prompt_tokens
        built.info.prediction_error_pct = metrics.prediction_error_pct

    # Failed turn state mein kabhi nahi jaata (commit_turn filter karta hai).
    commit_and_persist_turn(
        state=state,
        conversation_id=state.conversation_id,
        turn_index=turn_index,
        user_message=user_message,
        tool_calls=execution.tool_records,
        assistant_message=execution.assistant_message,
        status=execution.status,
        model=settings.model_name,
        turn_contents=execution.history,
        llm_calls=execution.llm_calls,
        usage_totals=metrics.usage_totals,
        footprint_tokens=metrics.footprint_tokens,
        footprint_source=metrics.footprint_source,
        failure_reason=execution.failure_reason,
        context=built.info,
    )


# ---------- speech in / out ----------

def _speak_response(
    final_content: str,
    spoken_message: str | None,
) -> None:
    """Generate and play the assistant response audio."""
    # Terminal mein display print hoga (poori command, impact, warning),
    # TTS spoken bolega, aur DB aur LLM history mein display jaata hai.
    text = text_cleaner.clean_for_speech(spoken_message or final_content)
    if not text:
        return  # sirf code ya emoji: screen pe dikha, bolne ko kuch nahi
    tts_result = tts.generate_tts(final_content=text)

    if not tts_result.success:
        print(f"TTS error: {tts_result.error}")
        return
    try:
        audio_file = audio.create_temp_wav(pcm=tts_result.audio_data)
        try:
            audio.play_audio(audio_file)
        finally:
            audio_file.unlink(missing_ok=True)  # play ho ya fail, temp file delete
    except AudioError as exc:
        logger.warning("Audio playback failed: %s", exc)


def _announce_pending(pending_action: PendingAction, prefix: str = "") -> None:
    """Pending action ka gate message dobara bolo (fresh probe, LLM ke bina)."""
    message = build_confirmation_message(pending_action, settings.working_directory)
    print("🗣️ LLM:", prefix + message.display)
    _speak_response(
        final_content=prefix + message.display,
        spoken_message=prefix + message.spoken,
    )


def _listen_for_text() -> str | None:
    """Record + transcribe. None matlab STT fail hua (error print ho chuka).

    SpeechError (mic infrastructure) caller tak propagate hota hai.
    """
    user_audio = microphone.record_audio()
    speech_result = stt.speech_to_text(audio=user_audio)

    if not speech_result.success:
        print(speech_result.error)
        return None
    return speech_result.text


def _deliver_reply(
    execution: TurnExecutionResult,
    spoken_message: str | None,
) -> None:
    """Turn ka jawab terminal pe print karo aur bolo."""
    if execution.status == "failed":
        print("🗣️ LLM:", FAILED_REPLY)
        _speak_response(final_content=FAILED_REPLY, spoken_message=None)
        return

    final_content = execution.assistant_message or ""
    if not final_content:
        return
    print("🗣️ LLM:", final_content)
    _speak_response(final_content=final_content, spoken_message=spoken_message)


# ---------- turn setup ----------

def _context_params() -> ContextParams:
    # R: tool loop ke worst case ke liye jagah (max iterations x max output tokens)
    max_tool_output_tokens = math.ceil(
        settings.max_tool_output_chars / settings.chars_per_token
    )
    reserve = settings.max_tool_iterations * max_tool_output_tokens
    floor = settings.fixed_overhead_default + reserve
    if settings.input_budget_tokens <= floor:
        logger.warning(
            "input_budget_tokens=%d <= overhead+reserve=%d: history window "
            "min_recent_turns tak limited rahegi",
            settings.input_budget_tokens,
            floor,
        )
    return ContextParams(
        input_budget_tokens=settings.input_budget_tokens,
        fixed_overhead_tokens=settings.fixed_overhead_default,
        tool_reserve_tokens=reserve,
        low_ratio=settings.history_low_ratio,
        keep_full_turns=settings.keep_full_turns,
        min_recent_turns=settings.min_recent_turns,
        old_output_max_chars=settings.old_output_max_chars,
        chars_per_token=settings.chars_per_token,
    )


def _init_state(
    resume: str | None,
) -> tuple[ConversationState, int, PendingAction | None]:
    """(state, last_turn_index, pending). Resume na ho ya fail ho toh naya conversation."""
    if resume:
        target = latest_conversation_id() if resume == "latest" else resume
        docs = load_turns(target) if target else []
        if docs:
            state = state_from_docs(target, docs)
            last_index = max(d.get("turn_index", 0) for d in docs)
            print(f"Resumed {target}: {len(state.turns)} turns loaded, next turn {last_index + 1}.")
            return state, last_index, pending_from_docs(docs)
        print("Resume ke liye conversation nahi mili, naya conversation shuru.")
    return ConversationState(conversation_id=f"conv_{uuid.uuid4().hex[:12]}"), 0, None


def _build_turn_input(
    resolution: PendingActionResolution | None,
    user_text: str,
) -> tuple[str, list[ToolCallRecord]]:
    """Pending action ka resolution ho toh uska model_input aur tool record lo.

    Na confirm na reject (outcome 'other'): user_text naya query maana jaata hai,
    aur pending drop (caller execution se naya pending leta hai).
    """
    if resolution is None:
        return user_text, []

    records = [resolution.tool_record] if resolution.tool_record is not None else []
    return resolution.model_input, records


def _build_turn_context(
    state: ConversationState,
    model_input: str,
    params: ContextParams,
) -> BuiltContext:
    """Context turn ke start pe EK baar banta hai, poore turn ke liye same (freeze rule)."""
    try:
        built = build_context(state, model_input, params)
    except ValueError:
        # Is waqt tak pending action execute ho chuka ho sakta hai, toh turn girana nahi:
        # purani history ke bina chalo (state.window_start ko chhedo mat).
        logger.exception("Context build failed; continuing with an empty history")
        return build_context(
            ConversationState(conversation_id=state.conversation_id),
            model_input,
            params,
        )
    state.window_start = built.window_start  # trim chunk-wise, isliye state mein save
    logger.info(
        "Context built: %d turns, %d contents, predicted_prompt=%d%s",
        built.turns_included,
        len(built.contents),
        built.info.predicted_prompt_tokens,
        " [trimmed]" if built.info.trimmed_this_turn else "",
    )
    return built


# ---------- main loop ----------

def run_conversation(resume: str | None = None) -> None:
    state, turn_index, pending_action = _init_state(resume)
    params = _context_params()

    try:
        microphone.calibrate_microphone()
    except SpeechError as exc:
        print(exc)
        return

    if pending_action is not None:
        _announce_pending(pending_action)

    while True:
        try:
            user_text = _listen_for_text()
        except SpeechError as exc:
            print(exc)
            break
        if user_text is None:
            continue

        print(f"User: {user_text}")

        if user_text.lower().strip() in settings.chat_closure_set:
            print("🗣️LLM: Good Bye Sir")
            break

        resolution = None
        if pending_action is not None:
            resolution = resolve_pending_action(
                pending_action=pending_action,
                user_text=user_text,
            )
            if resolution.outcome in ("repeat", "reask"):
                # sirf dobara poochho: na LLM turn, na DB record
                prefix = REASK_PREFIX if resolution.outcome == "reask" else ""
                _announce_pending(pending_action, prefix=prefix)
                continue

        # genuine turn ka start
        turn_index += 1
        model_input, tool_records = _build_turn_input(resolution, user_text)
        built = _build_turn_context(state, model_input, params)

        execution = _process_model_turn(
            current=history.append_user_query(
                history=[],
                user_audio_to_text=model_input,
            ),
            context_contents=built.contents,
            tool_records=tool_records,
            llm_calls=[],
        )
        recovered = _recover_executed_turn(execution)
        has_unsent_tail = recovered is not execution
        execution, spoken_message = _apply_gate(recovered)
        pending_action = execution.pending_action

        _deliver_reply(execution, spoken_message)
        # trade-off: agar bolte waqt Ctrl-C dabao toh wo turn save nahi hoga
        _finalize_turn( 
            state=state,
            turn_index=turn_index,
            user_message=user_text,
            model_input=model_input,
            execution=execution,
            has_unsent_tail=has_unsent_tail,
            built=built,
        )
        
        if _session_ended(execution):
            break