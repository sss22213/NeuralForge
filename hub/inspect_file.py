"""Resource-limited metadata extraction. Never imports code from a model."""

import json, sys, resource, os
from pathlib import Path

os.environ.update(OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1")
p = Path(sys.argv[1])
size = p.stat().st_size
resource.setrlimit(resource.RLIMIT_CPU, (40, 42))
resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
resource.setrlimit(resource.RLIMIT_AS, (size + 2**31,) * 2)
info = {}
if p.suffix.lower() == ".safetensors":
    from safetensors import safe_open

    with safe_open(p, framework="numpy") as f:
        keys = f.keys()
        if not keys:
            raise ValueError()
        info["tensors"] = len(keys)
        info["dtype"] = sorted({f.get_slice(k).get_dtype() for k in keys})
        import math

        info["params"] = sum(math.prod(f.get_slice(k).get_shape()) for k in keys)
elif p.suffix.lower() == ".gguf":
    from gguf import GGUFReader

    if p.open("rb").read(4) != b"GGUF":
        raise ValueError()
    reader = GGUFReader(p)
    if not reader.tensors:
        raise ValueError()
    info["tensors"] = len(reader.tensors)
    info["dtype"] = sorted({t.tensor_type.name for t in reader.tensors})
    info["params"] = sum(int(t.n_elements) for t in reader.tensors)
elif p.suffix.lower() == ".json":
    if size > 256 * 2**20:
        raise ValueError()

    def unique(pairs):
        obj = dict(pairs)
        if len(obj) != len(pairs):
            raise ValueError()
        return obj

    obj = json.loads(p.read_bytes(), object_pairs_hook=unique)
    if p.name.endswith(".index.json"):
        info["shards"] = sorted(set(obj["weight_map"].values()))
        if not info["shards"] or not all(
            isinstance(s, str) and s.endswith(".safetensors") for s in info["shards"]
        ):
            raise ValueError()
    if p.name in ("config.json", "adapter_config.json", "tokenizer_config.json"):
        if (
            not isinstance(obj, dict)
            or obj.get("auto_map")
            or obj.get("trust_remote_code")
        ):
            raise ValueError()
        if p.name == "config.json":
            info["arch"] = str(obj.get("model_type", ""))[:64]
        if p.name == "adapter_config.json" and not obj.get("peft_type"):
            raise ValueError()
elif p.name in ("tokenizer.model", "spiece.model", "sentencepiece.bpe.model"):
    if size > 64 * 2**20 or p.open("rb").read(1) != b"\x0a":
        raise ValueError()
else:
    if size > 128 * 2**20:
        raise ValueError()
    text = p.read_text("utf-8")
    if "\0" in text:
        raise ValueError()
print(json.dumps(info))
