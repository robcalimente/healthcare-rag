"""Reproducible v2 benchmark. Legacy eval_set.json is never overwritten.

Expected answers come from direct SQL, independent of app retrieval and routing.
Held-out patients are disjoint from development patients. This is a development
benchmark, not independent clinical validation.
"""
import argparse
import hashlib
import json
import random
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DB_PATH = ROOT / 'data' / 'processed' / 'clinical.db'


def generate(path=DB_PATH):
    conn = sqlite3.connect(f'file:{path}?mode=ro', uri=True)
    conn.row_factory = sqlite3.Row
    rng = random.Random(42)
    as_of = conn.execute('SELECT MAX(substr(start,1,10)) FROM encounters').fetchone()[0]
    patients = [r[0] for r in conn.execute('SELECT id FROM patients WHERE deathdate IS NULL ORDER BY id')]
    rng.shuffle(patients)
    questions = []
    for split, selected in [('development', patients[:15]), ('held_out', patients[15:25])]:
        for pid in selected:
            for entity, table, templates in [
                ('medication', 'medications', ['What medications is this patient currently on?', 'Show all active medications for this patient']),
                ('condition', 'conditions', ['What conditions has this patient been diagnosed with?', 'List all diagnoses for this patient'])]:
                sql = f'SELECT DISTINCT description FROM {table} WHERE patient_id = ?'
                params = [pid]
                if entity == 'medication':
                    sql += ' AND substr(start,1,10) <= ? AND (stop IS NULL OR substr(stop,1,10) > ?)'
                    params += [as_of, as_of]
                expected = sorted(row[0] for row in conn.execute(sql, params))
                for template in templates:
                    questions.append({'mode':'patient','patient_id':pid,'question':template,
                                      'expected_answer_type':entity+'_list','expected':expected,
                                      'expected_path':'structured','split':split})
    total = len(patients)
    # Allocate both domains explicitly; never slice a combined list that drops medications.
    for entity, table, verb in [('condition','conditions','have'),('medication','medications','are taking')]:
        names = [r[0] for r in conn.execute(f'SELECT DISTINCT description FROM {table} ORDER BY description')]
        rng.shuffle(names)
        for i, name in enumerate(names[:10]):
            sql = f'SELECT COUNT(DISTINCT r.patient_id) FROM {table} r JOIN patients p ON p.id=r.patient_id WHERE p.deathdate IS NULL AND r.description=?'
            params = [name]
            if entity == 'medication':
                sql += ' AND substr(r.start,1,10)<=? AND (r.stop IS NULL OR substr(r.stop,1,10)>?)'
                params += [as_of,as_of]
            n = conn.execute(sql, params).fetchone()[0]
            for percentage in [False, True]:
                question = f"{'What percentage of' if percentage else 'How many'} patients {verb} {name}?"
                expected = {'n':n,'total':total}
                if percentage:
                    expected['percentage'] = round(100*n/total,1) if total else None
                questions.append({'mode':'population','question':question,'domain':entity,
                                  'expected_answer_type':'percentage' if percentage else 'count',
                                  'expected':expected,'expected_path':'structured',
                                  'split':'development' if i < 6 else 'held_out'})
    for question in ['How many patients have unicorn disease?',
                     'How many patients have diabetes and hypertension?',
                     'What percentage of patients are taking an unknown drug?',
                     'How many patients had hypertension before 2010?',
                     'What is the prevalence of diabetes?',
                     'How many patients have hypertension excluding those taking aspirin?']:
        questions.append({'mode':'population','question':question,'expected_answer_type':'abstention',
                          'expected':'clarification_needed','expected_path':'abstain','split':'challenge'})
    for question in ['List all current medications except aspirin',
                     'List all diagnoses and medications',
                     'What medications was this patient taking in 2001?',
                     'How many visits did this patient have last month?']:
        questions.append({'mode':'patient','patient_id':patients[0],'question':question,
                          'expected_answer_type':'abstention','expected':'clarification_needed',
                          'expected_path':'abstain','split':'challenge'})
    conn.close()
    for i, q in enumerate(questions):
        q['id'] = f'v2-{i+1:03}'
    return {'version':'v2','seed':42,'dataset_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),
            'as_of':as_of,'questions':questions,
            'limitations':['Narrative correctness, citation entailment, and prompt-injection resilience require separate review.',
                           'Held-out patients differ; question templates are shared. Population entities are split by name, not clinical concept.']}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, default=Path(__file__).with_name('eval_set_v2.json'))
    args = parser.parse_args()
    benchmark = generate()
    args.output.write_text(json.dumps(benchmark, indent=2)+'\n')
    print(f"Wrote {len(benchmark['questions'])} questions to {args.output}")

if __name__ == '__main__':
    main()
