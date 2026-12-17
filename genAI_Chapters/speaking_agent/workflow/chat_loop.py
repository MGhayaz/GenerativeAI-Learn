import uuid
import time
import logging
import math
from google.genai import types
from core.config import settings
from core.errors import LLMError,AudioError,SpeechError
from database.repository import latest_conversation_id, load_turns
from llms import history, chat
from llms.context import ConversationState , build_context, ContextParams,state_from_docs
from llms.usage import compute_footprint, sum_usage
from models.schemas import PendingAction,ToolCallRecord,LLMCallRecord,UsageTotals
from speech import microphone, stt, tts, audio
from workflow.action_confirmation import resolve_pending_action
from dataclasses import dataclass,replace
from workflow.turn_persistence import commit_and_persist_turn
from workflow.confirmation_message import build_confirmation_message
from workflow.tool_loop import run_tool_loop
from workflow.confirmation import is_repeat
from workflow.resume import pending_from_docs

FAILED_REPLY = "Sorry, I could not process that. Please try again."
EXECUTED_BUT_NO_REPLY = (
    "A tool was run, but I could not generate a reply. "
    "Check the result before trying again."
)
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
    status: str
    assistant_message: str | None
    pending_action: PendingAction | None
    failure_reason: str | None

def _has_unanswered_call(contents: list[types.Content]) -> bool:
    last = contents[-1]
    return last.role == "model" and any(p.function_call for p in last.parts or [])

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

def _calculate_turn_metrics(
    llm_calls: list[LLMCallRecord],
    status: str,
    user_text: str,
    turn_contents: list[types.Content],
    predicted_prompt_tokens: int,
    has_unsent_tail : bool = False
) -> TurnMetrics:
    """Calculate usage, token footprint, and prompt prediction metrics."""
    usage_totals = sum_usage(llm_calls) if llm_calls else None

    footprint_tokens: int | None = None
    footprint_source: str | None = None

    if status != "failed" and llm_calls: # Agar turn failed hai toh footprint ka calculation nahi karna, kyuki agar LLM call fail hua toh uska usage bhi nahi milega, aur agar koi LLM call nahi hua toh footprint ka calculation bhi karke bekar
            # awaiting turn mein gate ka function_response + hamara message
            # kisi LLM call ko nahi gaye, wo E_tail hai
        tail = turn_contents[-2:] if status == "awaiting_confirmation" or has_unsent_tail else []

        footprint_tokens, footprint_source = compute_footprint(
            calls=llm_calls,
            user_text=user_text, # speech text nahi, jo history mein gaya wo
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

def _process_model_turn(
    current: list[types.Content],
    context_contents: list[types.Content],
    tool_records: list[ToolCallRecord],
    llm_calls: list[LLMCallRecord],
) -> TurnExecutionResult:
    """Execute the initial LLM response and its tool loop for one turn."""
    status = "success"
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
        # tool_records.extend(tool_result.records)
        # llm_calls.extend(tool_result.llm_calls)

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

def _speak_response(
    final_content: str,
    spoken_message: str | None,
) -> None:
    """Generate and play the assistant response audio."""
    tts_result = tts.generate_tts(
        final_content=spoken_message or final_content
    ) # Terminal mein display print hoga (poori command, impact, warning), TTS spoken bolega, aur DB aur LLM history mein display jaata hai

    if not tts_result.success:
        print(f"TTS error: {tts_result.error}")
        return
    try:
        audio_file = audio.create_temp_wav(
            pcm=tts_result.audio_data
        )
        try:
            audio.play_audio(audio_file)
        finally:
            audio_file.unlink(missing_ok=True) # whether the temporary file is played or not, delete it
    except AudioError as exc:
        logger.warning("Audio playback failed: %s", exc)    

def _announce_pending(pending_action: PendingAction) -> None:
    """Pending action ka gate message dobara bolo (fresh probe, LLM ke bina)."""
    message = build_confirmation_message(pending_action, settings.working_directory)
    print("🗣️ LLM:", message.display)
    _speak_response(final_content=message.display, spoken_message=message.spoken)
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

def _init_state(resume: str | None) -> tuple[ConversationState, int, PendingAction | None]:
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

def run_conversation(resume: str | None = None) -> None:
    state, turn_index, pending_action = _init_state(resume)
    conversation_id = state.conversation_id
    params = _context_params()
    try : 
        microphone.calibrate_microphone()
    except SpeechError as exc: 
        print(exc)
        return
    if pending_action is not None:
        _announce_pending(pending_action)   
    while True:
        try:
            user_audio = microphone.record_audio()
        except SpeechError as exc:
            print(exc)
            break    
        speech_result = stt.speech_to_text(audio=user_audio)

        if not speech_result.success:# AGAR USER QUERY EMPTY HAI YA KOI ISSUE/FAULTY HAI TOH PHIRSE ITERATION KARAO
            print(speech_result.error)
            continue

        print(f"User: {speech_result.text}")

        if speech_result.text.lower().strip() in settings.chat_closure_set:
            print("🗣️LLM: Good Bye Sir")
            break
        if pending_action is not None and is_repeat(speech_result.text):
            _announce_pending(pending_action)
            continue
        # geninune turn ka start
        turn_index += 1
        current: list[types.Content] = []  # sirf is turn ke contents   
        tool_records: list[ToolCallRecord] = []
        llm_calls: list[LLMCallRecord] = []
        failure_reason: str | None = None
        assistant_message: str | None = None
        spoken_message: str | None = None
        status = "success"
        
        
        user_text = speech_result.text
        model_input = user_text

        if pending_action is not None:
            resolution = resolve_pending_action(
                pending_action=pending_action,
                user_text=user_text,
            )
            model_input = resolution.model_input

            if resolution.tool_record is not None:
                tool_records.append(resolution.tool_record)

            # Na confirm, na reject: naya query maan lo, pending drop
            pending_action = None
        current = history.append_user_query( # current mein user ka query append karna, aur history mein bhi add karna
            history=current,
            user_audio_to_text=model_input,
        )
        # context turn ke start pe EK baar banta hai, poore turn ke liye same (freeze rule)
        built = build_context(state,model_input, params) # built.contents mein poore conversation ka history hai, built.turns_included mein kitne turns included hai
        state.window_start = built.window_start  # trim chunk-wise, isliye state mein save
        logger.info(
            "Context built: %d turns, %d contents, predicted_prompt=%d%s",
            built.turns_included,
            len(built.contents),
            built.info.predicted_prompt_tokens,
            " [trimmed]" if built.info.trimmed_this_turn else "",
        )
        execution = _process_model_turn(
            current=current,
            context_contents=built.contents,
            tool_records=tool_records,
            llm_calls=llm_calls,
        )
        recovered = _recover_executed_turn(execution)
        has_unsent_tail = recovered is not execution
        execution = recovered

        current = execution.history
        tool_records = execution.tool_records
        llm_calls = execution.llm_calls
        status = execution.status
        assistant_message = execution.assistant_message
        pending_action = execution.pending_action
        failure_reason = execution.failure_reason   
        if status == "awaiting_confirmation" and pending_action is not None:
            message = build_confirmation_message(pending_action, settings.working_directory)
            note = _unqueued_note(tool_records)
            assistant_message = message.display + note
            spoken_message = message.spoken + note
            current = history.append_model_text(current, assistant_message)    
        turn_contents = current
        metrics = _calculate_turn_metrics(
            llm_calls=llm_calls,
            status=status,
            user_text=model_input,
            turn_contents=turn_contents,
            predicted_prompt_tokens=built.info.predicted_prompt_tokens,
            has_unsent_tail=has_unsent_tail
        )

        usage_totals = metrics.usage_totals
        footprint_tokens = metrics.footprint_tokens
        footprint_source = metrics.footprint_source

        if metrics.actual_first_prompt_tokens:
            built.info.actual_first_prompt_tokens = metrics.actual_first_prompt_tokens
            built.info.prediction_error_pct = metrics.prediction_error_pct        
        # failed turn state mein kabhi nahi jaata, purana del hack ab zaroori nahi    
        commit_and_persist_turn(
            state=state,
            conversation_id=conversation_id,
            turn_index=turn_index,
            user_message=speech_result.text,
            tool_calls=tool_records,
            assistant_message=assistant_message,
            status=status,
            model=settings.model_name,
            turn_contents=turn_contents,
            llm_calls=llm_calls,
            usage_totals=usage_totals,
            footprint_tokens=footprint_tokens,
            footprint_source=footprint_source,
            failure_reason=failure_reason,
            context=built.info,
        )

        if status =="failed":
            print("🗣️ LLM:", FAILED_REPLY)
            _speak_response(final_content=FAILED_REPLY, spoken_message=None) 
            continue                
        final_content = assistant_message or ""
        if not final_content:
            continue
        print("🗣️ LLM:", final_content)
        _speak_response(
            final_content=final_content,
            spoken_message=spoken_message,
        )
           
