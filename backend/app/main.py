from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from groq import APIError

from app import db, llm, router
from app.schemas import ChatRequest, ChatResponse, ChatTrace, Claim, RetrievedChunk

app = FastAPI(title='Healthcare RAG API')
app.add_middleware(CORSMiddleware, allow_origins=['*'], allow_methods=['*'], allow_headers=['*'])


@app.get('/api/health')
def health():
    return {'status': 'ok', 'dataset_as_of': db.dataset_as_of()}


@app.get('/api/patients')
def patients():
    return db.list_patients()


def _source(record):
    text = record['text']
    return RetrievedChunk(id=record['id'], record_type=record['record_type'], date=record['date'],
                          patient_id=record['patient_id'], score=record.get('score'),
                          snippet=text[:220] + ('…' if len(text) > 220 else ''), text=text)


def _trace(route, patient_id=None):
    return ChatTrace(router_path=route['path'], router_reason=route['reason'],
                     patient_id=patient_id, as_of=db.dataset_as_of(), scope=router.SCOPE,
                     sql=route.get('sql'), sql_params=route.get('sql_params', []))


def _patient_list(req, route):
    records, sql, params = db.patient_records(req.patient_id, route['entity'], route['active_only'])
    trace = _trace(route, req.patient_id)
    trace.sql, trace.sql_params = sql, params
    trace.retrieved = [_source(r) for r in records]
    # One factual item per description; the supporting row is not truncated.
    grouped = {}
    for record in records:
        grouped.setdefault(record['description'], []).append(record['id'])
    claims = [Claim(text=name, source_ids=ids) for name, ids in grouped.items()]
    trace.cited_ids = [source for claim in claims for source in claim.source_ids]
    trace.citation_status = 'structured_records' if claims else 'not_applicable'
    qualifier = 'active ' if route['active_only'] else 'recorded '
    label = qualifier + ('medications' if route['entity'] == 'medication' else 'conditions')
    heading = f"{label.capitalize()} in the retained dataset (reference date {trace.as_of})."
    if not claims:
        answer = f"No {label} were found in the retained dataset for this patient. Older records may be absent."
    else:
        answer = heading + '\n' + '\n'.join(f"• {c.text}" for c in claims)
    return ChatResponse(answer=answer, claims=claims, items=list(grouped), trace=trace,
                        answer_status='answered' if claims else 'no_records')


@app.post('/api/chat', response_model=ChatResponse)
def chat(req: ChatRequest):
    if not req.question.strip():
        raise HTTPException(422, 'question must not be blank')
    if req.mode == 'patient':
        if not req.patient_id:
            raise HTTPException(400, 'patient_id required for patient mode')
        if not db.get_patient(req.patient_id):
            raise HTTPException(404, 'patient not found')
        route = router.route_patient_question(req.question)
    else:
        route = router.route_population_question(req.question)
    trace = _trace(route, req.patient_id if req.mode == 'patient' else None)
    if route['path'] == 'abstain':
        return ChatResponse(answer=route['answer'], answer_status='clarification_needed', trace=trace)
    if route['path'] == 'structured':
        if req.mode == 'patient':
            return _patient_list(req, route)
        result = route['result']
        if result['total'] == 0:
            answer = 'There are no living patients in this dataset; a percentage is undefined.'
        else:
            action = 'have a recorded diagnosis of' if route['entity_type'] == 'condition' else 'have an active medication record for'
            answer = f"{result['n']} of {result['total']} living patients {action} {route['entity']}"
            if 'percentage' in result:
                answer += f" ({result['percentage']}%)"
            answer += f". Reference date: {trace.as_of}. Counts cover the retained dataset only."
        return ChatResponse(answer=answer, trace=trace, result=result)

    # Structured paths work without embedding-model downloads or an LLM API key.
    from app import vectorstore
    hits = vectorstore.retrieve(req.question, patient_id=trace.patient_id,
                                top_k=15 if trace.patient_id else 8)
    # Defense in depth: never send another patient's records into patient-mode generation.
    hits = [h for h in hits if not trace.patient_id or h['patient_id'] == trace.patient_id]
    context = llm.prepare_context(hits)
    try:
        claims, warnings = llm.generate_answer(req.question, context)
    except (APIError, llm.NarrativeUnavailable) as exc:
        raise HTTPException(503, 'Narrative generation is temporarily unavailable. Structured lists and counts still work.') from exc
    trace.retrieved = [_source(r) for r in context]
    trace.warnings = warnings
    trace.cited_ids = list(dict.fromkeys(i for c in claims for i in c['source_ids']))
    trace.citation_status = 'valid_ids_only' if claims else 'not_applicable'
    if not claims:
        return ChatResponse(answer='The retrieved evidence is insufficient to answer that question. This does not mean the patient has no such records.',
                            trace=trace, answer_status='insufficient_evidence')
    return ChatResponse(answer='\n'.join(c['text'] for c in claims), claims=claims, trace=trace)
