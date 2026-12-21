"""Retire removed features; migration.upgrade backs up the complete old database first."""

RETIRED_TABLES = (
    'claim_verifications', 'keyword_suggestions', 'detection_rules',
    'analysis_settings', 'post_analysis', 'risk_assessments', 'labels',
    'kb_search', 'kb_reviews', 'kb_chunks', 'kb_versions', 'kb_documents',
)


def retire_tables(db):
    # Remove dependent views before their tables. FTS5 removes its own shadow tables.
    for name in ('current_risk_assessments', 'current_labels'):
        db.execute(f'DROP VIEW IF EXISTS "{name}"')
    for name in RETIRED_TABLES:
        db.execute(f'DROP TABLE IF EXISTS "{name}"')
