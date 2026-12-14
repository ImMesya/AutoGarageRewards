# -*- coding: utf-8 -*-
import json
import logging
import os
import time
from collections import Counter, deque

from garage_rewards_settings import get_storage_dir


_LOGGER = logging.getLogger('AutoGarageRewards')
_RECENT_LIMIT = 30


class RewardHistory(object):
    def __init__(self):
        self._account = None
        self._path = None
        self._loaded = False
        self._totals = Counter()
        self._recent = deque(maxlen=_RECENT_LIMIT)

    def set_account(self, account_id):
        if account_id == self._account:
            return
        self._account = account_id
        self._path = None
        self._loaded = False
        self._totals.clear()
        self._recent.clear()
        if not account_id:
            return

        try:
            self._path = os.path.join(get_storage_dir(), 'rewards-{}.jsonl'.format(int(account_id)))
        except (IOError, OSError, ValueError, TypeError):
            _LOGGER.exception('Unable to locate reward history')

    def _load(self):
        if self._loaded or self._path is None:
            return
        self._loaded = True
        try:
            if not os.path.isfile(self._path):
                return
            with open(self._path, 'rb') as history:
                for line in history:
                    try:
                        timestamp, source, count = json.loads(line)
                        timestamp, count = int(timestamp), int(count)
                        if isinstance(source, basestring) and 0 < timestamp < 2 ** 32 and count > 0:
                            self._add(timestamp, source, count)
                    except (ValueError, TypeError, OverflowError):
                        continue
        except (IOError, OSError, ValueError, TypeError):
            _LOGGER.exception('Unable to load reward history')

    def record(self, source, count):
        if self._path is None or count < 1:
            return
        self._load()
        timestamp = int(time.time())
        self._add(timestamp, source, count)
        try:
            directory = os.path.dirname(self._path)
            if not os.path.isdir(directory):
                os.makedirs(directory)
            with open(self._path, 'ab') as history:
                # A leading newline also isolates a partial write left by an interruption.
                history.write('\n' + json.dumps((timestamp, source, count)))
        except (IOError, OSError):
            _LOGGER.exception('Unable to save reward history')

    def _add(self, timestamp, source, count):
        self._totals[source] += count
        self._recent.append((timestamp, source, count))

    def format(self, labels, text):
        self._load()
        if not self._totals:
            return text('empty_history')

        lines = [text('totals')]
        for source in sorted(self._totals, key=lambda source: labels.get(source, source)):
            lines.append(u'{} ×{}'.format(labels.get(source, source), self._totals[source]))
        lines.extend((u'', text('recent')))
        for timestamp, source, count in reversed(self._recent):
            date = time.strftime('%d.%m %H:%M', time.localtime(timestamp))
            lines.append(u'{}  {} ×{}'.format(date, labels.get(source, source), count))
        return u'\n'.join(lines)
