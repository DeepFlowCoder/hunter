"""Carry verified reads across daily report replacement without changing the current run's results."""
import glob
import json
import os

from tooling import state_file

STATUS_DAYS = 14


def paths(folder):
    return sorted(glob.glob(os.path.join(folder, '????-??-??-discovery.json')))


def read(path):
    try:
        data = state_file.read(path, {})
    except state_file.Unreadable:
        return None
    return data if data and not data.get('dry_run') else None


def valid_read(row):
    return isinstance(row, dict) and type(row.get('kept')) is int and row['kept'] >= 0


def save(folder, summary):
    path = os.path.join(folder, summary['date'] + '-discovery.json')
    def key(row):
        return row.get('company'), row.get('ats'), row.get('board')

    missing = {key(f) for f in summary['failed']}
    last = {}
    if missing:
        for previous in reversed([p for p in paths(folder) if p <= path][-STATUS_DAYS:]):
            report = state_file.read_for_write(previous, {}) if previous == path else read(previous) or {}
            if report.get('dry_run'):
                continue
            found = {key(f): f['last_read'] for f in report.get('failed') or [] if isinstance(f, dict) and f.get('last_read')}
            found.update({key(t): os.path.basename(previous)[:10] for t in report.get('targets') or [] if valid_read(t)})
            last.update({k: found[k] for k in missing & found.keys()})
            missing.difference_update(found)
            if not missing:
                break
        for f in summary['failed']:
            if key(f) in last:
                f['last_read'] = last[key(f)]
    state_file.write(path, json.dumps(summary, ensure_ascii=False, indent=2))
