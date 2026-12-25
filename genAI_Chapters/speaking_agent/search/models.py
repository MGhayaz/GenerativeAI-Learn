from pydantic import BaseModel


class SearchResult(BaseModel):
    """One web result. All three fields are untrusted text from the internet."""
    title: str
    url: str
    snippet: str