import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient
from app import db, llm
from app.main import app


class ChartTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / 'clinical.db'
        conn = sqlite3.connect(self.path)
        conn.executescript('''
            CREATE TABLE patients(id TEXT, first_name TEXT, last_name TEXT, birthdate TEXT, deathdate TEXT, gender TEXT, city TEXT, state TEXT);
            INSERT INTO patients VALUES ('p1','A','One','1980-01-01',NULL,'F','',''), ('p2','B','Two','1980-01-01',NULL,'M','',''), ('dead','C','Three','1980-01-01','2025-01-01','M','','');
            CREATE TABLE conditions(patient_id TEXT, encounter_id TEXT, start TEXT, stop TEXT, description TEXT);
            CREATE TABLE medications(patient_id TEXT, encounter_id TEXT, start TEXT, stop TEXT, description TEXT);
            CREATE TABLE encounters(start TEXT);
            INSERT INTO encounters VALUES ('2026-08-05');
            INSERT INTO medications VALUES ('p1','e','2020-01-01',NULL,'Alpha'), ('p1','e','2020-01-01','2026-01-01','Stopped'), ('p1','e','2027-01-01',NULL,'Future'), ('p1','e','2026-01-01','2026-08-05','Stops today'), ('p2','e','2020-01-01',NULL,'Other patient'), ('dead','e','2020-01-01',NULL,'Alpha');
            INSERT INTO conditions VALUES ('p1','e','2020-01-01',NULL,'Hypertension'), ('dead','e','2020-01-01',NULL,'Hypertension'), ('p2','e','2020-01-01',NULL,'Type 1 diabetes'), ('p2','e','2020-01-01',NULL,'Type 2 diabetes');
        ''')
        conn.executemany('INSERT INTO conditions VALUES (?,?,?,?,?)', [('p1', str(i), '2020-01-01', None, f'Condition {i}') for i in range(35)])
        conn.commit()
        conn.close()
        self.db_patch = patch.object(db, 'DB_PATH', self.path)
        self.db_patch.start()
        db.dataset_as_of.cache_clear()
        self.client = TestClient(app)

    def tearDown(self):
        self.db_patch.stop()
        db.dataset_as_of.cache_clear()
        self.tmp.cleanup()

    def ask(self, question, patient='p1', mode='patient'):
        response = self.client.post('/api/chat', json={'question': question, 'mode': mode, 'patient_id': patient})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_complete_list_beyond_top_k_with_real_sources(self):
        with patch.object(llm, 'generate_answer', side_effect=AssertionError('LLM must not run')):
            result = self.ask('What conditions has this patient been diagnosed with?')
        self.assertEqual(len(result['items']), 36)
        self.assertEqual(result['trace']['router_path'], 'structured')
        for claim in result['claims']:
            sources = [s for s in result['trace']['retrieved'] if s['id'] in claim['source_ids']]
            self.assertTrue(sources)
            self.assertTrue(all(s['patient_id'] == 'p1' and claim['text'] in s['text'] for s in sources))
        again = self.ask('List all diagnoses')
        self.assertEqual(result['trace']['cited_ids'], again['trace']['cited_ids'])

    def test_current_status_and_patient_isolation(self):
        result = self.ask('What medications is this patient currently on?')
        self.assertEqual(result['items'], ['Alpha'])
        self.assertEqual(result['trace']['as_of'], '2026-08-05')
        self.assertTrue(all(s['patient_id'] == 'p1' for s in result['trace']['retrieved']))

    def test_empty_list_is_dataset_scoped(self):
        result = self.ask('List active conditions', patient='dead')
        self.assertEqual(result['items'], ['Hypertension'])
        conn = sqlite3.connect(self.path)
        conn.execute("DELETE FROM medications WHERE patient_id='p2'")
        conn.commit()
        conn.close()
        result = self.ask('List current medications', patient='p2')
        self.assertEqual(result['answer_status'], 'no_records')
        self.assertIn('retained dataset', result['answer'])
        self.assertEqual(result['claims'], [])

    def test_count_and_denominator_use_same_cohort(self):
        result = self.ask('What percentage of patients have Hypertension?', mode='population')
        self.assertEqual(result['result'], {'n': 1, 'total': 2, 'percentage': 50.0})
        self.assertEqual(result['trace']['sql_params'], ['Hypertension'])
        meds = self.ask('How many patients are taking Alpha?', mode='population')
        self.assertEqual(meds['result'], {'n': 1, 'total': 2})

    def test_unknown_ambiguous_compound_and_temporal_queries_clarify(self):
        for question in ['How many patients have unicorn disease?', 'How many patients have Type?',
                         'How many patients have Hypertension and diabetes?', 'What is the prevalence of Hypertension?',
                         'How many patients had Hypertension in 2020?']:
            with self.subTest(question=question):
                result = self.ask(question, mode='population')
                self.assertEqual(result['answer_status'], 'clarification_needed')
                self.assertEqual(result['trace']['retrieved'], [])
        result = self.ask('List current medications excluding Alpha')
        self.assertEqual(result['answer_status'], 'clarification_needed')

    def test_query_values_are_bound(self):
        conn = sqlite3.connect(self.path)
        conn.execute('INSERT INTO conditions VALUES (?,?,?,?,?)', ('p1','e','2020-01-01',None,"Patient's condition"))
        conn.commit()
        conn.close()
        result = self.ask("How many patients have Patient's condition?", mode='population')
        self.assertEqual(result['result']['n'], 1)
        self.assertNotIn("Patient's condition", result['trace']['sql'])

    def test_missing_patient_and_blank_request(self):
        for payload, status in [({'mode':'patient','question':'List all diagnoses'},400),
                                ({'mode':'patient','patient_id':'missing','question':'List all diagnoses'},404),
                                ({'mode':'population','question':' '},422)]:
            self.assertEqual(self.client.post('/api/chat',json=payload).status_code,status)

    def test_narrative_uses_only_cited_sources_and_exact_excerpts(self):
        hits = [{'id': i, 'patient_id': patient, 'record_type': 'clinical_note', 'date': '2026-08-05', 'text': 'A' * 2000, 'score': .8}
                for i, patient in [('source-1','p1'),('source-2','p1'),('foreign','p2')]]
        fake = SimpleNamespace(retrieve=lambda *args, **kwargs: hits)
        def generate(question, context):
            self.assertEqual({h['id'] for h in context}, {'source-1','source-2'})
            self.assertEqual(len(context[0]['text']), llm.MAX_CHUNK_CHARS)
            return [{'text':'An observation.', 'source_ids':['source-1']}], []
        with patch.dict('sys.modules', {'app.vectorstore': fake}), patch.object(llm,'generate_answer',side_effect=generate):
            result = self.ask('Summarize recent visit history')
        self.assertEqual(result['trace']['cited_ids'], ['source-1'])
        self.assertEqual(len(result['trace']['retrieved']), 2)
        self.assertEqual(len(result['trace']['retrieved'][0]['text']), llm.MAX_CHUNK_CHARS)

    def test_narrative_service_error_is_actionable(self):
        from groq import APIConnectionError
        import httpx
        hit = {'id':'s','patient_id':'p1','record_type':'clinical_note','date':'2026-08-05','text':'Synthetic text','score':.8}
        error = APIConnectionError(request=httpx.Request('POST','https://api.groq.com'))
        with patch.dict('sys.modules', {'app.vectorstore': SimpleNamespace(retrieve=lambda *a, **k: [hit])}), patch.object(llm,'generate_answer',side_effect=error):
            response = self.client.post('/api/chat',json={'mode':'patient','patient_id':'p1','question':'Summarize recent visits'})
        self.assertEqual(response.status_code,503)
        self.assertIn('Structured lists and counts still work',response.json()['detail'])

    def test_missing_retrieval_does_not_claim_absent_records(self):
        with patch.dict('sys.modules', {'app.vectorstore': SimpleNamespace(retrieve=lambda *a, **k: [])}):
            result = self.ask('Summarize recent visits')
        self.assertEqual(result['answer_status'], 'insufficient_evidence')
        self.assertIn('does not mean', result['answer'])


class CitationTests(unittest.TestCase):
    def test_unknown_foreign_or_missing_ids_reject_whole_answer(self):
        context = [{'id':'allowed'}]
        for claims in [[{'text':'Claim','source_ids':['invented']}], [{'text':'Claim','source_ids':[]}],
                       [{'text':'Claim','source_ids':['allowed']},{'text':'Other','source_ids':['foreign']}]]:
            accepted, warnings = llm.validate_claims(json.dumps({'claims':claims}), context)
            self.assertEqual(accepted, [])
            self.assertTrue(warnings)

    def test_invalid_json_and_valid_abstention(self):
        for raw in ['not json', 'null', '[]', '{"claims": null}']:
            self.assertTrue(llm.validate_claims(raw,[])[1])
        self.assertEqual(llm.validate_claims('{"claims": []}',[]), ([],[]))

    def test_real_ids_are_not_mislabeled_as_semantic_verification(self):
        claims, warnings = llm.validate_claims('{"claims":[{"text":"Review this claim","source_ids":["a","a"]}]}',[{'id':'a'}])
        self.assertEqual(claims[0]['source_ids'], ['a'])
        self.assertEqual(warnings, [])

if __name__ == '__main__':
    unittest.main()
