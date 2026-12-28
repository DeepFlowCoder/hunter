"""Server pauses survive discovery processes. Store wall-clock deadlines, never a run's monotonic clock."""
from datetime import timezone
from email.utils import parsedate_to_datetime
import json
import sys
import os
import re

from tooling import state_file
from tooling.process_lock import ProcessLock


def retry_after(headers, now):
    value = next((str(v).strip() for k, v in (headers or {}).items() if k.lower() == 'retry-after'), '')
    if re.fullmatch(r'[0-9]+', value):
        seconds = float(value)
        return min(seconds, sys.float_info.max)
    try:
        date = parsedate_to_datetime(value)
        return max(0., (date if date.tzinfo else date.replace(tzinfo=timezone.utc)).timestamp() - now)
    except (TypeError, ValueError, OSError, OverflowError):
        return None


class HostWaits:
    def __init__(self, reports):
        self.path = os.path.join(reports, 'host-waits.json')
        self.lock = ProcessLock(self.path + '.lock')

    def get(self, host):
        return state_file.read(self.path, {}).get(host, [0, False])

    def remember(self, host, until, published, now):
        with self.lock:
            entries = {h: v for h, v in state_file.read_for_write(self.path, {}).items() if v[0] > now}
            if until > entries.get(host, [0])[0]:
                entries[host] = [until, published]
            state_file.write(self.path, json.dumps(entries))
