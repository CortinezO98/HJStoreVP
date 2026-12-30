"""Simulador determinista del contrato Redis de cuotas de pago (solo tests)."""
from threading import Lock


class FakePaymentRedis:
    def __init__(self):
        self.counts = {}
        self.expires = {}
        self.now = 0
        self.evaluations = 0
        self.lock = Lock()

    def eval(self, script, numkeys, *args):
        assert numkeys == 2
        keys = args[:numkeys]
        window, *limits = args[numkeys:]
        with self.lock:
            self.evaluations += 1
            for key in keys:
                if self.expires.get(key, float("inf")) <= self.now:
                    self.counts.pop(key, None)
                    self.expires.pop(key, None)
            for index, key in enumerate(keys):
                if self.counts.get(key, 0) + limits[2*index+1] > limits[2*index]:
                    if key in self.counts and key not in self.expires:
                        self.expires[key] = self.now + window
                    return 0
            for index, key in enumerate(keys):
                self.counts[key] = self.counts.get(key, 0) + limits[2*index+1]
                self.expires.setdefault(key, self.now + window)
            return 1
