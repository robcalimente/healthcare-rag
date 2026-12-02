"""Bounded, auditable routing. Unsupported aggregates never use sampled retrieval."""
import re
from app import db

COUNT_RE = re.compile(r"\b(how many|what percentage|what percent|count of|number of patients|proportion|prevalence)\b", re.I)
STRIP_PARENS = re.compile(r"\s*\([^)]*\)\s*$")
SCOPE = "Complete within the retained dataset only; older records may be absent."


def is_count_question(question):
    return bool(COUNT_RE.search(question))


def route_patient_question(question):
    q = question.lower().strip().rstrip('?.!')
    # Do not silently discard additional constraints or a second requested domain.
    constrained = bool(re.search(r'\b(and|or|except|excluding|before|after|since|during|between|in \d{4}|last|previous|stopped|discontinued|resolved)\b', q))
    patterns = [
        ('medication', True, r'what (?:medications|meds|drugs) (?:is|are) .+ (?:currently on|taking|prescribed|on)(?: currently)?'),
        ('medication', True, r'(?:list|show)(?: me)?(?: all)? (?:current|active) (?:medications|meds|drugs)(?: for .+)?'),
        ('medication', True, r'what are .+ (?:current|active) medications'),
        ('condition', False, r'what conditions (?:has|have) .+ been diagnosed with'),
        ('condition', False, r'(?:list|show)(?: me)?(?: all)? (?:diagnoses|conditions|recorded diagnoses)(?: for .+)?'),
        ('condition', True, r'(?:list|show)(?: me)?(?: all)? (?:active|current) conditions(?: for .+)?'),
    ]
    if not constrained:
        for entity, active, pattern in patterns:
            if re.fullmatch(pattern, q):
                return {'path': 'structured', 'entity': entity, 'active_only': active,
                        'reason': f'Complete patient {entity} list from structured records'}
    if is_count_question(q) or re.search(r'\b(list|all|every|medications|meds|diagnosed with)\b', q):
        return {'path': 'abstain', 'reason': 'This list or count needs a supported scope.',
                'answer': 'I cannot guarantee a complete answer for that request. Try “List current medications” or “List all diagnoses” for the selected patient.'}
    return {'path': 'vector', 'reason': 'Patient-scoped narrative retrieval; results are not an exhaustive chart.'}


def _matches(candidate, names):
    candidate = candidate.casefold()
    exact = [n for n in names if n.casefold() == candidate or STRIP_PARENS.sub('', n).casefold() == candidate]
    if exact:
        return exact
    return [n for n in names if STRIP_PARENS.sub('', n).casefold().startswith(candidate + ' ')]


def route_population_question(question):
    if not is_count_question(question):
        return {'path': 'vector', 'reason': 'Narrative retrieval is a sample, not population prevalence.'}
    q = question.strip().rstrip('?.!')
    match = re.fullmatch(
        r'(?:how many patients|what percent(?:age)? of patients|count of patients|number of patients) '
        r'(?:are )?(have|with|diagnosed with|taking|on|prescribed) (.+)', q, re.I)
    failure = {'path': 'abstain', 'reason': 'Unsupported or ambiguous cohort definition; no vector fallback.',
               'answer': 'I could not resolve that to one supported cohort. Specify one exact condition or medication name. Compound filters and historical counts are not supported yet.'}
    if not match:
        return failure
    verb, candidate = match.groups()
    entity = 'medication' if verb.lower() in ('taking', 'on', 'prescribed') else 'condition'
    names = db.distinct_medication_names() if entity == 'medication' else db.distinct_condition_names()
    matches = _matches(candidate, names)
    if len(matches) != 1:
        if matches:
            failure['answer'] += ' Matching names: ' + '; '.join(matches[:5]) + '.'
        return failure
    name = matches[0]
    n, sql, params = db.population_count(entity, name)
    total = db.total_patient_count()
    result = {'n': n, 'total': total}
    if re.search(r'\bpercent(?:age)?\b', q, re.I):
        result['percentage'] = round(100 * n / total, 1) if total else None
    return {'path': 'structured', 'reason': f'Exact {entity} cohort among living patients in the retained dataset',
            'entity_type': entity, 'entity': name, 'sql': sql, 'sql_params': params, 'result': result}
