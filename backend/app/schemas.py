from typing import Literal
from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    mode: Literal['patient', 'population']
    question: str = Field(min_length=1, max_length=2000)
    patient_id: str | None = None


class RetrievedChunk(BaseModel):
    id: str
    record_type: str
    date: str
    patient_id: str
    score: float | None = None
    snippet: str
    text: str


class Claim(BaseModel):
    text: str
    source_ids: list[str] = Field(default_factory=list)


class ChatTrace(BaseModel):
    router_path: Literal['vector', 'structured', 'abstain']
    router_reason: str
    patient_id: str | None = None
    retrieved: list[RetrievedChunk] = Field(default_factory=list)
    cited_ids: list[str] = Field(default_factory=list)
    sql: str | None = None
    sql_params: list[str] = Field(default_factory=list)
    as_of: str | None = None
    scope: str = ''
    citation_status: str = 'not_applicable'
    warnings: list[str] = Field(default_factory=list)


class ChatResponse(BaseModel):
    answer: str
    trace: ChatTrace
    claims: list[Claim] = Field(default_factory=list)
    answer_status: Literal['answered', 'no_records', 'insufficient_evidence', 'clarification_needed'] = 'answered'
    items: list[str] | None = None
    result: dict | None = None
