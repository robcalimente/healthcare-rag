"""Read-only access to the retained synthetic dataset; no top-k limits for facts."""
import hashlib
import json
import sqlite3
from functools import lru_cache

from app.config import DB_PATH


def get_conn():
    conn = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def _rows(sql, params=()):
    conn = get_conn()
    try:
        return [dict(row) for row in conn.execute(sql, params).fetchall()]
    finally:
        conn.close()


def list_patients():
    return _rows("SELECT id, first_name, last_name, birthdate, gender, city, state "
                 "FROM patients WHERE deathdate IS NULL ORDER BY last_name, first_name")


def get_patient(patient_id):
    rows = _rows("SELECT * FROM patients WHERE id = ?", (patient_id,))
    return rows[0] if rows else None


@lru_cache(maxsize=1)
def dataset_as_of():
    """Explicit reference date: latest encounter start (fallback: latest record), not today's wall clock."""
    row = _rows("SELECT COALESCE((SELECT MAX(substr(start,1,10)) FROM encounters), "
                "(SELECT MAX(day) FROM (SELECT substr(start,1,10) AS day FROM conditions "
                "UNION ALL SELECT substr(start,1,10) FROM medications))) AS day")[0]
    return row['day']


def distinct_condition_names():
    return [r['description'] for r in _rows("SELECT DISTINCT description FROM conditions ORDER BY description")]


def distinct_medication_names():
    return [r['description'] for r in _rows("SELECT DISTINCT description FROM medications ORDER BY description")]


def total_patient_count():
    return _rows("SELECT COUNT(*) AS n FROM patients WHERE deathdate IS NULL")[0]['n']


def patient_records(patient_id, entity, active_only):
    table = {'medication': 'medications', 'condition': 'conditions'}[entity]
    sql = f"SELECT patient_id, encounter_id, start, stop, description FROM {table} WHERE patient_id = ?"
    params = [patient_id]
    if active_only:
        sql += " AND substr(start,1,10) <= ? AND (stop IS NULL OR substr(stop,1,10) > ?)"
        params += [dataset_as_of(), dataset_as_of()]
    sql += " ORDER BY description, start, encounter_id"
    rows = _rows(sql, params)
    records = {}
    for row in rows:
        digest = hashlib.sha256(json.dumps(row, sort_keys=True).encode()).hexdigest()[:20]
        record_id = f"{entity}-{digest}"
        text = (f"{row['description']}. Start: {row['start']}. "
                f"Stop: {row['stop'] or 'not recorded'}.")
        records[record_id] = {**row, 'id': record_id, 'record_type': entity,
                              'date': row['start'][:10], 'text': text, 'score': None}
    return list(records.values()), sql, params


def population_count(entity, description):
    table = {'medication': 'medications', 'condition': 'conditions'}[entity]
    sql = (f"SELECT COUNT(DISTINCT r.patient_id) AS n FROM {table} r "
           "JOIN patients p ON p.id = r.patient_id "
           "WHERE p.deathdate IS NULL AND r.description = ?")
    params = [description]
    if entity == 'medication':
        sql += " AND substr(r.start,1,10) <= ? AND (r.stop IS NULL OR substr(r.stop,1,10) > ?)"
        params += [dataset_as_of(), dataset_as_of()]
    return _rows(sql, params)[0]['n'], sql, params
