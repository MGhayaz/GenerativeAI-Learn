def is_confirmation(text: str) -> bool:
    return text.lower().strip() in {
        "yes",
        "y",
        "haan",
        "ha",
        "run it",
        "yes please", 
        "go ahead",
        "do it"
    }
def is_rejection(text: str) -> bool:
    return text.lower().strip() in {
        "no",
        "n",
        "nahi",
        "cancel",
        "stop",
    }        
def is_repeat(text: str) -> bool:
    return text.lower().strip().rstrip("?.!") in {
        "repeat",
        "can you repeat",
        "repeat that",
        "say that again",
        "say again",
        "what was that",
    }