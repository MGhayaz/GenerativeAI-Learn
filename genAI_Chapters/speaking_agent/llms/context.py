import logging
from dataclasses import dataclass, field
from google.genai import types
from llms.usage import estimate_content_tokens, estimate_tokens
from models.schemas import ContextInfo
from llms.history import contents_from_docs

logger = logging.getLogger(__name__)

# Sirf ye statuses history mein jaate hain. failed turn adhoora hota hai
# (function_call bina response ke ho sakta hai), agli call ko 400 dega.
RETAINED_STATUSES = frozenset({"success", "partial_failure", "awaiting_confirmation"})


# notes : Trim ek-ek turn ke bajaye ek saath hota hai: HIGH cross hone pe LOW tak. Beech ke turns mein history ka shuruaati hissa same rehta hai (cache ka chance), aur trim kabhi-kabhi hota hai. 
# File Purpose : Ye file conversation state aur context building ke liye hai. Ye decide karta hai ki kaunse turns ko LLM ko dikhana hai, aur kaunse turns ko compact ya trim karna hai, taki LLM ke input budget mein fit ho sake.
# File end to end workflow : ConversationState mein turns store hote hain, aur build_context function ko call karke LLM ke liye context banate hain. Ye function decide karta hai ki kaunse turns ko include karna hai, kaunse turns ko compact karna hai, aur kaunse turns ko drop karna hai, taki LLM ke input budget mein fit ho sake.



@dataclass(frozen=True)
class TurnUnit:
    """Ek completed turn: user text se final model text tak, balanced."""
    turn_index: int
    contents: list[types.Content]
    footprint_tokens: int | None
    status: str


@dataclass
class ConversationState:
    conversation_id: str
    turns: list[TurnUnit] = field(default_factory=list)
    window_start: int = 0  # 3b mein trimming isi se hogi, abhi hamesha 0

    def commit_turn(
        self,
        turn_index: int,
        contents: list[types.Content],
        footprint_tokens: int | None,
        status: str,
    ) -> bool:
        """Turn end pe call karo. Retained status ho toh state mein jodta hai."""
        if status not in RETAINED_STATUSES:
            return False
        self.turns.append(
            TurnUnit(
                turn_index=turn_index,
                contents=list(contents),  # copy: caller ki list baad mein badle toh asar nahi
                footprint_tokens=footprint_tokens,
                status=status,
            )
        )
        return True

@dataclass(frozen=True)
class BuiltContext:
    contents: list[types.Content]
    turns_included: int
    window_start: int = 0
    info: ContextInfo = field(default_factory=ContextInfo)

@dataclass(frozen=True)
class _TurnView:
    contents: list[types.Content]
    footprint: int       # effective footprint (compaction ke baad)
    chars_saved: int

@dataclass(frozen=True)
class ContextParams:
    input_budget_tokens: int      # ek call ka soft prompt limit
    fixed_overhead_tokens: int    # S: system prompt + tool schemas
    tool_reserve_tokens: int      # R: tool loop ke liye jagah
    low_ratio: float = 0.6
    keep_full_turns: int = 2      # itne recent turns ke outputs compact nahi hote
    min_recent_turns: int = 2     # itne turns kabhi drop nahi hote
    old_output_max_chars: int = 300
    chars_per_token: float = 3.5

def _calculate_history_budget(
    user_text: str,
    params: ContextParams,
) -> tuple[int, int, int]:
    """Calculate user token estimate and HIGH/LOW history budgets."""
    user_est = estimate_tokens(user_text, params.chars_per_token)

    high = max(
        0,
        params.input_budget_tokens
        - params.fixed_overhead_tokens
        - user_est
        - params.tool_reserve_tokens,
    )
    low = int(high * params.low_ratio)

    return user_est, high, low


# shrink,compact_content : purane tool outputs ko compact karna, aur window trim karna.

def _shrink(text: str, max_chars: int) -> str | None:
    """text ko chhota stub banao. Stub original se chhota na ho toh None (chhedo mat)."""
    if len(text) <= max_chars:
        return None
    stub = text[:max_chars] + f"... [trimmed {len(text) - max_chars} chars]"
    return stub if len(stub) < len(text) else None

def _compact_strings(values: dict | None, keys: tuple[str, ...] | None, max_chars: int) -> int:
    """values ke bade string fields in-place stub karo (keys None = sab). Returns chars saved."""
    saved = 0
    for key, value in (values or {}).items():
        if keys is not None and key not in keys:
            continue
        if not isinstance(value, str):
            continue
        stub = _shrink(value, max_chars)
        if stub is None:
            continue
        saved += len(value) - len(stub)
        values[key] = stub
    return saved


def compact_content(
    content: types.Content,
    max_chars: int,
) -> tuple[types.Content, int]:
    """Purane turn ke function_call args aur function_response 'result'/'error' ke bade strings chhote karo.

    Copy pe kaam hota hai, original kabhi mutate nahi. Kuch compact nahi hua toh
    wahi original object wapas aata hai. Part structure, function names aur text
    kabhi nahi chhedte, taaki call/response ki pairing na tootey.
    Returns (content, chars_saved).
    """
    parts = content.parts or []
    if not any(part.function_call or part.function_response for part in parts):
        return content, 0

    compacted = content.model_copy(deep=True)
    chars_saved = 0
    for part in compacted.parts or []:
        if part.function_call is not None:
            chars_saved += _compact_strings(part.function_call.args, None, max_chars)
        if part.function_response is not None:
            chars_saved += _compact_strings(part.function_response.response, ("result", "error"), max_chars)

    if chars_saved == 0:
        return content, 0
    return compacted, chars_saved    

def _view_turn(turn: TurnUnit, compact: bool, params: ContextParams) -> _TurnView:
    """F7: turn ka LLM ko dikhne wala view aur uska effective footprint."""
    base = turn.footprint_tokens
    if base is None:  # purane docs ya usage missing: estimate
        base = max(
            1,
            sum(estimate_content_tokens(c, params.chars_per_token) for c in turn.contents),
        )

    if not compact:
        return _TurnView(list(turn.contents), base, 0)

    contents: list[types.Content] = []
    chars_saved = 0
    for content in turn.contents:
        compacted, saved = compact_content(content, params.old_output_max_chars)
        contents.append(compacted)
        chars_saved += saved

    saved_tokens = int(chars_saved / params.chars_per_token)
    return _TurnView(contents, max(1, base - saved_tokens), chars_saved)

def _build_turn_views(
    turns: list[TurnUnit],
    start: int,
    params: ContextParams,
) -> list[_TurnView]:
    """Build compacted views while keeping recent turns untouched."""
    full_from = len(turns) - params.keep_full_turns

    return [
        _view_turn(
            turn,
            compact=index < full_from,
            params=params,
        )
        for index, turn in enumerate(turns[start:], start=start)
    ]

def _trim_turn_views(
    views: list[_TurnView],
    start: int,
    turn_count: int,
    high: int,
    low: int,
    params: ContextParams,
) -> tuple[int, int]:
    """Drop oldest turn views until LOW is reached or the minimum is preserved."""
    total = sum(view.footprint for view in views)
    new_start = start

    if total > high:
        limit = max(start, turn_count - params.min_recent_turns)

        while total > low and new_start < limit:
            total -= views[new_start - start].footprint
            new_start += 1

        if total > high:
            logger.warning(
                "Recent turns alone (%d tokens) exceed history budget (%d)",
                total,
                high,
            )

    return new_start, total

def _build_context_contents(
    views: list[_TurnView],
) -> list[types.Content]:
    """Flatten retained views and validate the context's first content."""
    contents = [content for view in views for content in view.contents]

    if contents:
        first = contents[0]
        if first.role != "user" or not first.parts or not first.parts[0].text:
            raise ValueError("Built context must start with a user text content.")

    return contents

def _build_context_info(
    state: ConversationState,
    kept: list[_TurnView],
    start: int,
    new_start: int,
    total: int,
    user_est: int,
    high: int,
    low: int,
    params: ContextParams,
) -> ContextInfo:
    """Build metadata describing the context sent to the LLM."""
    turns = state.turns

    return ContextInfo(
        window_start_turn_index=(
            turns[new_start].turn_index if new_start < len(turns) else None
        ),
        turns_in_window=len(kept),
        turns_dropped_total=new_start,
        turns_compacted=sum(1 for view in kept if view.chars_saved > 0),
        chars_saved_by_compaction=sum(view.chars_saved for view in kept),
        trimmed_this_turn=new_start > start,
        fixed_overhead_tokens=params.fixed_overhead_tokens,
        history_high=high,
        history_low=low,
        predicted_prompt_tokens=params.fixed_overhead_tokens + total + user_est,
    )


def build_context(
    state: ConversationState,
    user_text: str = "",
    params: ContextParams | None = None,
) -> BuiltContext:
    """Turn ke start pe EK baar call karo. State ko mutate nahi karta.

    params None: koi trimming ya compaction nahi (3a behavior).
    Warna: purane turns compact (F7), HIGH cross ho toh LOW tak sabse purane turns drop (F6).
    Naya window_start BuiltContext mein aata hai, caller state mein save kare.
    """
    turns = state.turns
    start = state.window_start

    if params is None:
        window = turns[start:]
        return BuiltContext(
            contents=[c for t in window for c in t.contents],
            turns_included=len(window),
            window_start=start,
            info=ContextInfo(
                window_start_turn_index=window[0].turn_index if window else None,
                turns_in_window=len(window),
                turns_dropped_total=start,
            ),
        )

    # F7: sirf last keep_full_turns poore, baaki compact
    views = _build_turn_views(turns, start, params)

    # F5: budget
    user_est, high, low = _calculate_history_budget(user_text, params)

    # F6: watermark trimming
    new_start, total = _trim_turn_views(
        views=views,
        start=start,
        turn_count=len(turns),
        high=high,
        low=low,
        params=params,
    )

    kept = views[new_start - start:]
    contents = _build_context_contents(kept)

    info = _build_context_info(
    state=state,
    kept=kept,
    start=start,
    new_start=new_start,
    total=total,
    user_est=user_est,
    high=high,
    low=low,
    params=params,
    )
    return BuiltContext(
        contents=contents,
        turns_included=len(kept),
        window_start=new_start,
        info=info,
    )

def _is_replayable(doc: dict) -> bool:
    """Valid turn: user text se shuru, model message pe khatam."""
    contents = doc.get("llm_contents") or []
    if not contents:
        return False
    first, last = contents[0], contents[-1]
    starts_with_user_text = first.get("role") == "user" and any(
        "text" in part for part in first.get("parts", [])
    )
    return starts_with_user_text and last.get("role") == "model"

def _turn_from_doc(doc: dict) -> TurnUnit | None:
    """Rebuild one retained, replayable database document as a TurnUnit."""
    status = doc.get("status")

    if status not in RETAINED_STATUSES or not _is_replayable(doc):
        return None

    try:
        contents = contents_from_docs(doc["llm_contents"])
    except Exception:
        logger.exception(
            "Skipping turn %s: rebuild failed",
            doc.get("turn_index"),
        )
        return None

    return TurnUnit(
        turn_index=doc["turn_index"],
        contents=contents,
        footprint_tokens=doc.get("footprint_tokens"),
        status=status,
    )

def state_from_docs(conversation_id: str, docs: list[dict]) -> ConversationState:
    """DB docs se state rebuild. Failed, adhoore (purane version schema format) aur kharab docs skip."""
    state = ConversationState(conversation_id=conversation_id)
    for doc in sorted(docs, key=lambda d: d.get("turn_index", 0)):
        turn = _turn_from_doc(doc)

        if turn is None:
            continue

        state.commit_turn(
            turn.turn_index,
            turn.contents,
            turn.footprint_tokens,
            turn.status,
        )
    return state