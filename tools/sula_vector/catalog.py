"""Rule metadata is derived from immutable rule fragments/annotations, never a cache."""
import hashlib
import json
from uuid import uuid4
def sheet_rules(text):
    return [line for line in text.splitlines() if line.startswith('- ')]

def rule_hash(line):
    return hashlib.sha256(line.encode('utf-8')).hexdigest()

def catalog_for(frags, head):
    raw = head.get('rule_catalog', '')
    if not raw:
        notes = [f for f in frags if f.kind == 'annotation' and f.get('rule_catalog_for') == head.id and head.id in f.refs]
        raw = notes[-1].body if notes else ''
    if not raw:
        return None
    try:
        obj = json.loads(raw)
        records = obj['rules']
        lines = sheet_rules(head.body)
        if not isinstance(records, list) or len(records) != len(lines):
            return None
        if len({r['id'] for r in records}) != len(records):
            return None
        for rule, rec in zip(lines, records):
            if rec['text_hash'] != rule_hash(rule) or not rec['id'] or not isinstance(rec['scope'], list) or not rec['scope']:
                return None
            if not isinstance(rec.get('source_refs', []), list):
                return None
        return obj
    except (KeyError, TypeError, ValueError):
        return None

def change_catalog(catalog, old_body, new_body, op, match, scopes, refs, verified):
    old_lines, new_lines = sheet_rules(old_body), sheet_rules(new_body)
    old = {rule_hash(line): rec for line, rec in zip(old_lines, catalog['rules'])}
    edited = None
    if op == 'edit':
        selected = [line for line in old_lines if match in line]
        if len(selected) == 1:
            edited = old[rule_hash(selected[0])]
    records = []
    for line in new_lines:
        digest = rule_hash(line)
        if digest in old:
            rec = dict(old[digest])
        elif edited is not None:
            rec = dict(edited)
            edited = None
            rec.update(text_hash=digest, source_refs=refs, last_verified=verified or None,
                       source_quality='explicit' if refs else 'rule-change-only')
            if scopes:
                rec['scope'] = scopes
        else:
            rec = {'id': str(uuid4()), 'text_hash': digest, 'scope': scopes or ['core'],
                   'source_refs': refs, 'last_verified': verified or None,
                   'source_quality': 'explicit' if refs else 'rule-change-only'}
        records.append(rec)
    return {'version': 1, 'rules': records}
