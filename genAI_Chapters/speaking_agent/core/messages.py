"""Fixed message copy. Not env-tunable, so it lives here and not in Settings."""

# Spoken to the user
FAILED_REPLY = "Sorry, I could not process that. Please try again."
REASK_PREFIX = "Sorry, I did not catch that. "
EXECUTED_BUT_NO_REPLY = (
    "A tool was run, but I could not generate a reply. "
    "Check the result before trying again."
)

# Injected into the model's context
DECLINED_INPUT = (
    "The user declined. The pending action was NOT executed. "
    "Acknowledge and do not retry it."
)
NOT_QUEUED = "Not queued: another action is already awaiting confirmation. Request it again later."
