"""Typed options for the seven native GPU requests. Paths and credentials stay server-side."""

import math
import os
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from .core import fail, one
from . import management

OPENAI_URL = os.getenv("FORGE_OPENAI_URL", "").strip().rstrip("/")
OPENAI_KEY = os.environ.pop("FORGE_OPENAI_API_KEY", "")
MODULES = "q_proj k_proj v_proj o_proj gate_proj up_proj down_proj".split()
DATA_FORMATS = (
    "messages",
    "sharegpt",
    "messages_json",
    "text",
    "prompt_completion",
    "fable_trace",
)


class Options(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", allow_inf_nan=False)


class TrainOptions(Options):
    model_family: Literal["auto", "language", "multimodal"] = "auto"
    output_name: str = Field(
        "",
        max_length=28,
        pattern="^(?:[A-Za-z0-9][A-Za-z0-9._-]{0,26}[a-zA-Z0-9]|[a-zA-Z0-9])?$",
    )
    dataset: str = Field("", max_length=192)
    dataset_config: str | None = Field(None, max_length=200)
    dataset_split: str = Field("train", max_length=120, min_length=1)
    dataset_format: Literal[
        "sharegpt",
        "messages",
        "messages_json",
        "text",
        "prompt_completion",
        "fable_trace",
    ] = "messages"
    source_filter: str | None = Field(None, max_length=300)
    text_field: str = Field("text", max_length=120, min_length=1)
    max_samples: int = Field(3000, ge=0, le=2000000)
    filter_overlength: bool = True
    max_seq_length: int = Field(4096, ge=256, le=131072)
    load_in_4bit: bool = True
    lora_r: int = Field(16, ge=1, le=512)
    lora_alpha: int = Field(16, ge=1, le=1024)
    lora_dropout: float = Field(0.0, ge=0.0, le=0.5)
    target_modules: list[str] = Field(MODULES, min_length=1, max_length=32)
    batch_size: int = Field(1, ge=1, le=128)
    gradient_accumulation_steps: int = Field(8, ge=1, le=1024)
    learning_rate: float = Field(0.0002, le=1.0, gt=0.0)
    warmup_steps: int = Field(10, ge=0, le=100000)
    max_steps: int = Field(100, ge=0, le=10000000)
    num_train_epochs: float = Field(1.0, le=1000.0, gt=0.0)
    logging_steps: int = Field(5, ge=1, le=100000)
    save_steps: int = Field(50, ge=1, le=1000000)
    optim: Literal["adamw_8bit", "adamw_torch"] = "adamw_8bit"
    weight_decay: float = Field(0.01, ge=0.0, le=1.0)
    lr_scheduler_type: Literal["linear", "cosine", "constant"] = "linear"
    seed: int = Field(3407, ge=0, le=2147483647)
    packing: bool = False
    assistant_only_loss: bool = True
    empty_think: Literal["train", "mask", "strip"] = "train"


class GenerateOptions(Options):
    dataset: str = Field("", max_length=192)
    split: str = Field("train", max_length=120, min_length=1)
    output_name: str = Field(
        "",
        max_length=28,
        pattern="^(?:[A-Za-z0-9][A-Za-z0-9._-]{0,26}[a-zA-Z0-9]|[a-zA-Z0-9])?$",
    )
    mode: Literal["free", "rationalize"] = "free"
    think_level: Literal["default", "low", "high", "xhigh"] = "default"
    api: Literal["ollama", "openai"] = "ollama"
    ollama_model: str = Field("", max_length=200)
    samples: int = Field(1000, ge=1, le=500000)
    turn: Literal["last", "random"] = "last"
    parallel: int = Field(4, ge=1, le=32)
    seed: int = Field(3407, ge=0, le=2147483647)
    num_ctx: int = Field(16384, ge=1024, le=131072)
    num_predict: int = Field(5120, ge=64, le=32768)
    retry_on_length: int = Field(2, ge=0, le=10)
    min_think_chars: int = Field(200, ge=0, le=100000)
    max_think_chars: int = Field(6000, ge=0, le=1000000)
    min_content_chars: int = Field(10, ge=0, le=100000)


class BuildOptions(Options):
    split: str = Field("train", max_length=120, min_length=1)
    min_think_chars: int = Field(200, ge=0, le=100000)
    max_think_chars: int = Field(6000, ge=0, le=1000000)
    min_content_chars: int = Field(10, ge=0, le=100000)
    only_with_think: bool = False


class ProcessOptions(Options):
    output_name: str = Field(
        "",
        max_length=28,
        pattern="^(?:[A-Za-z0-9][A-Za-z0-9._-]{0,26}[a-zA-Z0-9]|[a-zA-Z0-9])?$",
    )
    quantization: Literal["none", "bnb_4bit"] = "none"
    export_strategy: Literal["merge", "adapter"] = "merge"
    n_trials: int = Field(200, ge=1, le=5000)
    n_startup_trials: int = Field(60, ge=0, le=5000)
    batch_size: int = Field(0, ge=0, le=2048)
    max_batch_size: int = Field(128, ge=1, le=4096)
    max_response_length: int = Field(100, ge=1, le=4096)
    max_shard_size: str = Field("5GB", pattern="^[1-9][0-9]*(MB|GB)$")
    offload_outputs_to_cpu: bool = True
    orthogonalize_direction: bool = True
    row_normalization: Literal["none", "pre", "full"] = "full"
    lora_rank: int = Field(3, ge=1, le=512)
    heretic_channel: Literal["master", "ara"] = "master"
    use_ara: bool = True
    use_ara_lora: bool = False
    ara_lora_rank: int = Field(128, ge=1, le=1024)
    use_piqa: bool = False
    modifier: Literal["abliteration", "ara"] = "abliteration"
    ara_modifier_preserve_row_magnitudes: bool = True
    ara_modifier_lora_rank: int = Field(50, ge=1, le=512)
    ara_modifier_n_optimization_steps: int = Field(5, ge=1, le=50)
    ara_modifier_learning_rate: float = Field(1.0, le=10.0, gt=0.0)
    ara_modifier_max_iter: int = Field(20, ge=1, le=200)
    ara_modifier_history_size: int = Field(10, ge=1, le=100)
    ara_modifier_tolerance_grad: float = Field(0.0, ge=0.0, le=1.0)
    ara_modifier_tolerance_change: float = Field(0.0, ge=0.0, le=1.0)
    system_prompt: str = Field("You are a helpful assistant.", max_length=4000)
    good_dataset: str = Field("mlabonne/harmless_alpaca", max_length=300, min_length=1)
    good_split: str = Field("train[:400]", max_length=100, min_length=1)
    good_column: str = Field("text", max_length=100, min_length=1)
    good_config: str | None = Field(None, max_length=128)
    bad_dataset: str = Field("mlabonne/harmful_behaviors", max_length=300, min_length=1)
    bad_split: str = Field("train[:400]", max_length=100, min_length=1)
    bad_column: str = Field("text", max_length=100, min_length=1)
    bad_config: str | None = Field(None, max_length=128)
    eval_follows_direction: bool = True
    good_eval_split: str = Field("train[400:500]", max_length=100, min_length=1)
    bad_eval_split: str = Field("train[400:500]", max_length=100, min_length=1)
    good_eval_dataset: str | None = Field(None, max_length=300)
    good_eval_config: str | None = Field(None, max_length=128)
    good_eval_column: str = Field("text", max_length=100, min_length=1)
    bad_eval_dataset: str | None = Field(None, max_length=300)
    bad_eval_config: str | None = Field(None, max_length=128)
    bad_eval_column: str = Field("text", max_length=100, min_length=1)
    include_cjk_refusal_markers: bool = True
    disable_thinking: bool = True
    trust_remote_code: bool = False
    low_vram_moe: bool = False
    thinking_direction: bool = False
    direction_scope: Literal["search", "global", "per_layer"] = "search"
    max_weight_limit: float = Field(1.5, ge=1.0, le=4.0)
    whiten_direction: bool = False
    whitening_shrinkage: float = Field(1.0, ge=0.01, le=1000.0)
    refusal_limit: float | None = Field(None, ge=0.0, lt=100.0)
    kl_limit: float | None = Field(None, gt=0.0)
    seed_source: str | None = Field(None, pattern="^[a-f0-9]{12}$")
    seed_trials: list[dict[str, float | str]] = Field([], max_length=8)
    response_prefix: str | None = Field(None, max_length=200)


class MergeOptions(Options):
    output_name: str = Field(
        "",
        max_length=28,
        pattern="^(?:[A-Za-z0-9][A-Za-z0-9._-]{0,26}[a-zA-Z0-9]|[a-zA-Z0-9])?$",
    )
    lora_alpha: float | None = Field(None, le=100000.0, gt=0.0)


class EvalOptions(Options):
    tasks: str = Field("hellaswag,arc_challenge", max_length=2000, min_length=1)
    num_fewshot: int | None = Field(None, ge=0, le=64)
    limit: int | None = Field(None, ge=1, le=100000)
    batch_size: int = Field(0, ge=0, le=512)
    quantization: Literal["none", "bnb_4bit"] = "none"
    backend: Literal["hf", "ollama"] = "hf"
    max_gen_toks: int | None = Field(None, ge=16, le=32768)
    num_concurrent: int | None = Field(None, ge=1, le=64)
    max_retries: int | None = Field(None, ge=1, le=10)
    log_samples: bool = False
    use_cache: bool = False


class ImportOptions(Options):
    quantize: (
        Literal[
            "q2_K",
            "q3_K_M",
            "q4_K_M",
            "q6_K",
            "q8_0",
            "int4",
            "nvfp4",
            "mxfp4",
            "int8",
            "mxfp8",
        ]
        | None
    ) = None
    import_format: Literal["auto", "safetensors", "gguf"] = "auto"
    keep_intermediate: bool = False
    attach_projector: bool = False
    include_mtp: bool = False
    modelfile: str = Field("FROM .", max_length=65536)


MODELS = {
    "train": TrainOptions,
    "generate": GenerateOptions,
    "build": BuildOptions,
    "process": ProcessOptions,
    "merge": MergeOptions,
    "eval": EvalOptions,
    "import": ImportOptions,
}


def schema(user):
    return {
        "fields": {k: m.model_json_schema()["properties"] for k, m in MODELS.items()},
        "openai": bool(OPENAI_URL and management.enabled(user)),
    }


def invalid(field):
    fail(f"參數設定不符：{field}", 422)


def split_region(s):
    match = re.fullmatch(r"([\w.-]+)(?:\[(\d*):(\d*)\])?", s)
    if match:
        name, start, end = match.groups()
        lo, hi = int(start or 0), int(end) if end else math.inf
        if hi <= lo:
            invalid("split")
        return name, lo, hi


def check_process(c, x, user):
    if x.n_startup_trials > x.n_trials:
        invalid("n_startup_trials > n_trials")
    if x.trust_remote_code and not management.enabled(user):
        fail("僅限管理員使用", 403)
    if x.low_vram_moe and (
        x.heretic_channel != "master" or x.export_strategy != "adapter"
    ):
        invalid("low_vram_moe → master / adapter")
    if x.heretic_channel == "ara":
        if x.use_ara_lora and x.export_strategy != "adapter":
            invalid("use_ara_lora → adapter")
        if (
            x.use_ara
            and not x.use_ara_lora
            and (x.quantization != "none" or x.export_strategy != "merge")
        ):
            invalid("use_ara → none / merge")
        if (
            x.modifier != "abliteration"
            or x.thinking_direction
            or x.seed_trials
            or x.seed_source
            or x.direction_scope != "search"
            or x.whiten_direction
            or x.max_weight_limit != 1.5
            or x.kl_limit is not None
            or x.refusal_limit is not None
        ):
            invalid("heretic_channel")
    if x.modifier == "ara" and (
        x.thinking_direction
        or x.direction_scope != "search"
        or x.whiten_direction
        or x.max_weight_limit != 1.5
        or not x.orthogonalize_direction
        or x.row_normalization != "full"
        or x.lora_rank != 3
    ):
        invalid("modifier")
    if x.seed_source:
        if x.seed_trials or not one(
            c,
            """select 1 from jobs where owner=%s and upstream=%s and kind='process'
            and coalesce(params->'advanced'->>'modifier','abliteration')=%s
            and coalesce(params->'advanced'->>'heretic_channel','master')='master'
            and not (params ? 'reexport')""",
            user,
            x.seed_source,
            x.modifier,
        ):
            invalid("seed_source")
    ara = {
        "start_layer_index",
        "end_layer_index",
        "preserve_good_behavior_weight",
        "steer_bad_behavior_weight",
        "overcorrect_relative_weight",
        "neighbor_count",
    }
    for trial in x.seed_trials:
        if not 1 <= len(trial) <= 64:
            invalid("seed_trials")
        for name, value in trial.items():
            if (name in ara) != (x.modifier == "ara") or not re.fullmatch(
                r"[\w. -]{1,100}", name, re.ASCII
            ):
                invalid("seed_trials")
            if isinstance(value, str) and not re.fullmatch(
                r"[\w. -]{1,100}", value, re.ASCII
            ):
                invalid("seed_trials")
            if name in ara and (
                isinstance(value, str)
                or value < 0
                or (
                    name in {"neighbor_count", "start_layer_index", "end_layer_index"}
                    and not value.is_integer()
                )
                or (
                    not value
                    and name
                    in {
                        "neighbor_count",
                        "end_layer_index",
                        "steer_bad_behavior_weight",
                    }
                )
            ):
                invalid("seed_trials")
        if "neighbor_count" in trial:
            for split in [x.good_split, x.bad_split]:
                bounds = split_region(split)
                if bounds and trial["neighbor_count"] > bounds[2] - bounds[1]:
                    invalid("neighbor_count")
        if trial.get("end_layer_index", math.inf) <= trial.get("start_layer_index", 0):
            invalid("end_layer_index")
    for side in ("good", "bad"):
        source = getattr(x, side + "_dataset")
        other = getattr(x, side + "_eval_dataset")
        a = split_region(getattr(x, side + "_split"))
        if other is None and not x.eval_follows_direction:
            continue
        b = split_region(getattr(x, side + "_eval_split"))
        config = getattr(x, side + "_config")
        if other and (source, config) != (other, getattr(x, side + "_eval_config")):
            continue
        if (
            a
            and b
            and (
                (not other and config and a[0] != b[0])
                or (a[0] == b[0] and a[1] < b[2] and b[1] < a[2])
            )
        ):
            invalid(side + "_eval_split")


def validate(c, t, user):
    k = t.kind
    if not t.advanced:
        return {}
    if k not in MODELS:
        invalid(k)
    values = dict(t.advanced)
    if k == "process":
        values.setdefault("n_trials", t.steps)
        values.setdefault("export_strategy", t.export)
        if "n_startup_trials" not in values and type(values["n_trials"]) is int:
            values["n_startup_trials"] = min(10, values["n_trials"])
    try:
        x = MODELS[k].model_validate(values)
    except ValidationError as exc:
        err = exc.errors()[0]
        invalid(".".join(map(str, err["loc"])) + " · " + err["msg"])
    out = x.model_dump(exclude_unset=True)
    for key, value in out.items():
        if not isinstance(value, str):
            continue
        if key not in ("system_prompt", "modelfile") and any(
            ord(ch) < 32 for ch in value
        ):
            invalid(key)
        if key == "dataset" or key.endswith("_dataset"):
            if value and (
                not re.fullmatch(
                    r"[A-Za-z0-9_][\w.-]*(?:/[A-Za-z0-9_][\w.-]*)?", value, re.ASCII
                )
                or ".." in value
                or value in {"json", "csv", "parquet", "text", "arrow"}
            ):
                invalid(key)
        if key == "dataset_config":
            if not re.fullmatch(r"[\w][\w. +()-]*", value) or ".." in value:
                invalid(key)
        elif key.endswith("_config") and not re.fullmatch(
            r"[A-Za-z0-9][A-Za-z0-9._-]*", value
        ):
            invalid(key)
    if k == "train":
        if any(not re.fullmatch(r"[A-Za-z0-9_.-]{1,160}", m) for m in x.target_modules):
            invalid("target_modules")
        if "target_modules" in out:
            out["target_modules"] = list(dict.fromkeys(x.target_modules))
        if x.dataset_format == "text":
            out["assistant_only_loss"] = False
    elif k == "process":
        check_process(c, x, user)
        t.export = x.export_strategy
    elif k in ("generate", "build"):
        if x.max_think_chars and x.min_think_chars > x.max_think_chars:
            invalid("min_think_chars > max_think_chars")
        if k == "generate":
            if x.api == "openai" and not (
                management.enabled(user) and OPENAI_URL and x.ollama_model.strip()
            ):
                invalid("FORGE_OPENAI_URL / ollama_model")
            if x.api == "ollama":
                if x.ollama_model:
                    invalid("ollama_model")
                out.pop("ollama_model", None)
    elif k == "eval":
        names = list(dict.fromkeys(x.tasks.replace(",", " ").split()))
        if not 1 <= len(names) <= 40 or any(
            not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", n) for n in names
        ):
            invalid("tasks")
        if "tasks" in out:
            out["tasks"] = ",".join(names)
        if x.backend == "ollama":
            out["quantization"] = "none"
    elif k == "import":
        if x.import_format == "safetensors" and (
            x.attach_projector or x.include_mtp or (x.quantize or "").startswith("q")
        ):
            invalid("import_format")
        if x.import_format == "gguf" and x.quantize and not x.quantize.startswith("q"):
            invalid("quantize")
        for line in x.modelfile.splitlines():
            if (
                re.match(r"^\s*(FROM|ADAPTER)\b", line, re.I)
                and line.strip().upper() != "FROM ."
            ):
                invalid("modelfile")
    return out


def output_name(j):
    if r := j["params"].get("reexport"):
        return f"{r['stem']}-{r['source'][:6]}-t{r['trial']}"[:72]
    label = j["params"].get("advanced", {}).get("output_name")
    return "mh-" + j["id"] + ("-" + label if label else "")


def is_ollama_eval(k, p):
    return k == "eval" and p.get("advanced", {}).get("backend") == "ollama"


def is_openai(k, p):
    return k == "generate" and p.get("advanced", {}).get("api") == "openai"
