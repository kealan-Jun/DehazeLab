"""Auditable paired-image data access; no implicit pairing or test tuning."""

__all__ = ["PairedDehazeDataset", "load_manifest"]


def __getattr__(name):
    # Download/receipt tools use only stdlib and must run before torch provisioning.
    if name in __all__:
        from .dataset import PairedDehazeDataset, load_manifest

        return {"PairedDehazeDataset": PairedDehazeDataset, "load_manifest": load_manifest}[name]
    raise AttributeError(name)
