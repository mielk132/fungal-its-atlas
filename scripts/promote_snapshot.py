"""Promote a successfully retrieved snapshot; preserve the old one on failure."""
from pathlib import Path
import argparse
import json
import os
import shutil


def check_retrieval(snapshot):
    """Require complete, uncapped query receipts as well as the summary flag."""
    status = snapshot.get('status', {}).get('extraction', '')
    coverage = snapshot.get('coverage', {})
    queries = snapshot.get('queries', [])
    if status != 'complete' or coverage.get('configured_queries_complete') is not True:
        raise ValueError(f'Refusing to promote an incomplete extraction: {status!r}')
    if not isinstance(queries, list) or not queries:
        raise ValueError('A complete extraction requires query receipts')
    for query in queries:
        expected, received = query.get('expected_count'), query.get('received_count')
        if (query.get('status') != 'complete' or query.get('requested_limit') != 0
                or type(expected) is not int or type(received) is not int
                or expected < 0 or received != expected):
            raise ValueError('Refusing to promote a failed, capped or incomplete query: '
                             + str(query.get('id', 'unnamed')))
    if not snapshot.get('studies'):
        raise ValueError('Refusing to replace a live inventory with an empty snapshot')


def explicit_reviews(review_file):
    """Allow intentional review changes only when accompanied by a reason."""
    if review_file is None:
        return {}
    document = json.loads(Path(review_file).read_text(encoding='utf-8'))
    decisions = document.get('decisions', [])
    if not isinstance(decisions, list):
        raise ValueError('Review exchange file must contain a decisions list')
    return {
        decision['study_id']: decision for decision in decisions
        if isinstance(decision, dict)
        and isinstance(decision.get('study_id'), str)
        and decision.get('decision') in {'include', 'exclude', 'review'}
        and isinstance(decision.get('reason'), str) and decision['reason'].strip()
    }


def preserve_reviews(previous, replacement, explicit_decisions):
    """A refresh must not quietly replace curation with automatic defaults."""
    current = {study['id']: study for study in replacement.get('studies', [])}
    for old in previous.get('studies', []):
        study_id = old['id']
        old_screen = old.get('screening', {})
        old_dois = {p.get('doi') for p in old.get('publications', [])
                    if p.get('verified') is True and p.get('doi')}
        old_manual_group = old.get('manual_group_id')
        was_reviewed = old_screen.get('reviewed') is True
        if not (was_reviewed or old_dois or old_manual_group):
            continue
        new = current.get(study_id)
        if new is None:
            raise ValueError(f'Reviewed study {study_id} is absent from the new candidate inventory; '
                             'reconcile the changed scope before replacing the live snapshot')
        explicit = explicit_decisions.get(study_id, {})
        new_dois = {p.get('doi') for p in new.get('publications', [])
                    if p.get('verified') is True and p.get('doi')}
        loses_screen = (was_reviewed and new.get('screening', {}).get('reviewed') is not True
                        and explicit.get('decision') != 'review')
        loses_publication = (not old_dois.issubset(new_dois)
                             and explicit.get('publication_verified') is not False)
        loses_group = (old_manual_group and new.get('manual_group_id') != old_manual_group
                       and 'group_id' not in explicit)
        if loses_screen or loses_publication or loses_group:
            raise ValueError(f'Refresh would discard review decisions for {study_id}; '
                             'retain and apply the exported reviews/decisions.json file')


def promote(source, destination, review_file=None):
    source, destination = Path(source), Path(destination)
    snapshot = json.loads((source / 'inventory.json').read_text())
    check_retrieval(snapshot)
    if (destination / 'inventory.json').exists():
        previous_snapshot = json.loads((destination / 'inventory.json').read_text())
        preserve_reviews(previous_snapshot, snapshot, explicit_reviews(review_file))
    destination.parent.mkdir(parents=True, exist_ok=True)
    previous = source.parent / 'previous-data'
    if previous.exists():
        raise ValueError('An earlier snapshot backup already exists; inspect it before proceeding')
    moved = False
    try:
        if destination.exists():
            os.replace(destination, previous)
            moved = True
        os.replace(source, destination)
    except BaseException:
        if moved and not destination.exists():
            os.replace(previous, destination)
        raise
    if previous.exists():
        shutil.rmtree(previous)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source')
    parser.add_argument('destination')
    parser.add_argument('--reviews', help='The same reasoned review export applied during extraction')
    args = parser.parse_args()
    promote(args.source, args.destination, args.reviews)
