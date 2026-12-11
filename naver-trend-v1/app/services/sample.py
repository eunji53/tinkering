"""DEMO ONLY: deterministic artificial curves; never presented as NAVER data."""
from datetime import timedelta

from app.services.keywords import SEED


class SampleClient:
    call_count = 0

    def series(self, names, start, end, shopping=False):
        result = {}
        length = (end - start).days + 1
        for name in names:
            profile = SEED.index(name) if name in SEED else 0
            points = {}
            for i in range(length):
                recent = max(0, i - (length - 10))
                value = [95, 20 + recent * 8, 65 - i * .4,
                         12 + recent * 5, 30 + i * .15, 0][profile]
                if shopping and profile in (1, 3):
                    value = 10 + recent * 9
                if profile == 5 and i < length - 3:
                    continue
                points[start + timedelta(days=i)] = min(100, max(0, float(value)))
            result[name] = points
        return result

    def fetch(self, kind, names, start, end, category_id=None):
        return self.series(names, start, end, kind == "shopping")

    def sample_shopping(self, names, start, end):
        return self.series(names, start, end, True)
