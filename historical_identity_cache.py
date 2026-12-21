"""Short-lived cache exclusively for validated historical identity observations."""
from collections import OrderedDict
from copy import deepcopy
from threading import Lock
from time import monotonic

class HistoricalIdentityCache:
    def __init__(self, ttl=900, limit=26, clock=monotonic):
        self.ttl, self.limit, self.clock = ttl, limit, clock
        self.entries = OrderedDict()
        self.lock = Lock()

    def get(self, key):
        with self.lock:
            item = self.entries.get(key)
            if item is None: return None
            if self.clock() >= item[0]:
                del self.entries[key]
                return None
            self.entries.move_to_end(key)
            return deepcopy(item[1])

    def put(self, key, value):
        with self.lock:
            self.entries[key] = (self.clock()+self.ttl, deepcopy(value))
            self.entries.move_to_end(key)
            while len(self.entries)>self.limit: self.entries.popitem(last=False)

CACHE = HistoricalIdentityCache()

# Separate cache: current directory records, never used for live scoring.
DIRECTORY_CACHE = HistoricalIdentityCache(ttl=3600, limit=4)
