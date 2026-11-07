"""Model construction has no data download, device selection or service side effects."""

from .aod_original import AODOriginal, restore_from_k
from .backbone import DehazeBackbone

CORE_MODELS = ("aod_original", "b0", "full", "without_m", "without_c", "without_s")
MODEL_NAMES = (*CORE_MODELS, "dilation111")


def create_model(name: str) -> AODOriginal | DehazeBackbone:
    if name == "aod_original":
        return AODOriginal()
    flags = {
        "b0": (False, False, False),
        "full": (True, True, True),
        "without_m": (False, True, True),
        "without_c": (True, False, True),
        "without_s": (True, True, False),
        "dilation111": (True, True, True),
    }
    if name not in flags:
        raise ValueError(f"Unknown architecture {name!r}; choose one of {MODEL_NAMES}")
    m, c, s = flags[name]
    return DehazeBackbone(m, c, s, (1, 1, 1) if name == "dilation111" else (1, 2, 4))


__all__ = ["CORE_MODELS", "MODEL_NAMES", "create_model", "restore_from_k"]
