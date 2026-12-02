"""Score exact structured outputs; narrative support remains a separate human review.

Run with --local for the real FastAPI routes against the local database without
network/model calls for structured questions. Pass --eval-set eval/eval_set.json
for the original 40-question regression. Output never overwrites historical results.
"""
import argparse
import hashlib
import json
import time
from datetime import datetime, timezone
from pathlib import Path
import requests

HERE = Path(__file__).resolve().parent


def score(q, data):
    kind, expected = q['expected_answer_type'], q['expected']
    metrics = {}
    if kind.endswith('_list'):
        # Score what is rendered as claims, and require the API's item list to agree.
        actual = {c['text'] for c in data.get('claims', [])}
        gold = set(expected)
        correct = actual == gold and set(data.get('items') or []) == gold
        if not gold:
            correct = correct and data.get('answer_status') == 'no_records'
        metrics['item_recall'] = len(actual & gold)/len(gold) if gold else None
        metrics['item_precision'] = len(actual & gold)/len(actual) if actual else (1.0 if not gold else 0.0)
    elif kind in ('count','percentage'):
        correct = data.get('result') == expected
        # Numeric answers are rendered deterministically from this result.
    elif kind == 'abstention':
        correct = data.get('answer_status') == expected
    else:
        correct = None
    trace = data['trace']
    sources = {r['id']:r for r in trace['retrieved']}
    ids = [i for c in data.get('claims',[]) for i in c['source_ids']]
    id_integrity = all(i in sources for i in ids) and set(ids) == set(trace['cited_ids'])
    scoped = q['mode'] != 'patient' or all(r['patient_id'] == q['patient_id'] for r in sources.values())
    metrics['citation_id_integrity'] = id_integrity
    metrics['patient_scope_correct'] = scoped
    metrics['citation_support'] = None  # Never equate ID validation with entailment.
    expected_path = q.get('expected_path','structured')
    return {'answer_correct': correct, 'router_path_correct':trace['router_path']==expected_path, **metrics}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--base-url',default='http://localhost:8000')
    parser.add_argument('--local',action='store_true')
    parser.add_argument('--eval-set',type=Path,default=HERE/'eval_set_v2.json')
    parser.add_argument('--output',type=Path,default=HERE/'results_v2.json')
    parser.add_argument('--delay',type=float,default=0)
    args = parser.parse_args()
    raw = args.eval_set.read_bytes()
    dataset = json.loads(raw)
    questions = dataset if isinstance(dataset,list) else dataset['questions']
    if args.local:
        from fastapi.testclient import TestClient
        from app.main import app
        client = TestClient(app)
        base = ''
    else:
        client, base = requests.Session(), args.base_url.rstrip('/')
    results = []
    for q in questions:
        payload = {k:q[k] for k in ['mode','question','patient_id'] if k in q}
        start = time.perf_counter()
        try:
            response = client.post(base+'/api/chat',json=payload,timeout=90)
            response.raise_for_status()
            data = response.json()
            row = {**q, **score(q,data), 'response':data}
        except Exception as exc:
            row = {**q,'answer_correct':False,'router_path_correct':False,'error':str(exc)}
        row['latency_ms'] = round((time.perf_counter()-start)*1000,2)
        results.append(row)
        if args.delay:
            time.sleep(args.delay)
    report = {'run_at':datetime.now(timezone.utc).isoformat(),'transport':'local_testclient' if args.local else args.base_url,
              'eval_set':args.eval_set.name,'eval_sha256':hashlib.sha256(raw).hexdigest(),
              'dataset_sha256':dataset.get('dataset_sha256') if isinstance(dataset,dict) else None,
              'results':results}
    args.output.write_text(json.dumps(report,indent=2)+'\n')
    correct = sum(r['answer_correct'] is True for r in results)
    print(f"{correct}/{len(results)} correct; wrote {args.output}")

if __name__ == '__main__':
    main()
