"""The only scientific randomness entry point; streams do not depend on call order."""

import random
from dataclasses import dataclass, field

from .serialization import digest


@dataclass
class SeedManager:
    root: int
    _projected: dict[int, str] = field(default_factory=dict, repr=False)
    version: str = "swarm-probe-seed-v1"

    def full(self, namespace: str, *coordinates: str | int) -> str:
        return digest([self.version, self.root, namespace, list(coordinates)])

    def derive(self, namespace: str, *coordinates: str | int, maximum: int = 2**31 - 1) -> int:
        full = self.full(namespace, *coordinates)
        seed = 1 + int(full, 16) % maximum  # exclude 0 and -1 sentinel conventions
        previous = self._projected.setdefault(seed, full)
        if previous != full:
            raise ValueError("Derived seed collision; change root seed or backend seed domain")
        return seed

    def rng(self, namespace: str, *coordinates: str | int) -> random.Random:
        return random.Random(int(self.full(namespace, *coordinates), 16))

    def initialize_libraries(self) -> None:
        random.seed(self.derive("initialization", "python"))
        # Do not import heavy optional libraries just to seed them.
        import sys

        if "numpy" in sys.modules:
            sys.modules["numpy"].random.seed(self.derive("initialization", "numpy"))
        if "torch" in sys.modules:
            torch = sys.modules["torch"]
            torch.manual_seed(self.derive("initialization", "torch"))
            if torch.cuda.is_available():
                torch.cuda.manual_seed_all(self.derive("initialization", "torch_cuda"))
