"""Configuration: one YAML file per system variant, read into typed dataclasses.

A config file may start with ``extends: other.yaml`` and then list only what differs. Values can also be
overridden from the command line with dotted keys (``--set generator.think_budget=1536``). Unknown keys are
errors, so a misspelled setting cannot be silently ignored in an experiment.
"""
from __future__ import annotations

import copy
import dataclasses
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Union, get_args, get_origin, get_type_hints

import yaml


@dataclass
class DocumentConfig:
    id: str                              # short, unique, stable: it is stored with every chunk and every result
    chunks: str                          # path to the chunk file (.json or .csv)
    name: str = ""                       # shown to the answer model when more than one document is loaded


@dataclass
class EmbedderConfig:
    type: str = "sentence_transformers"
    model: str = "BAAI/bge-small-en-v1.5"
    query_prefix: str = "Represent this sentence for searching relevant passages: "
    batch_size: int = 32
    device: Optional[str] = None         # None = CUDA if available, else CPU
    revision: Optional[str] = None       # pin the model files to a Hub commit; None = the latest
    dtype: Optional[str] = None          # weights precision, e.g. "float16"; None = the library default (float32)
    normalize: bool = False              # return unit-length float32 vectors (as stored in the database)
    padding_side: Optional[str] = None   # "left" for last-token pooling (Qwen3-Embedding); None = the tokenizer's own


@dataclass
class RerankerConfig:
    type: str = "cross_encoder"
    model: str = "BAAI/bge-reranker-v2-m3"
    max_length: int = 1024
    batch_size: int = 8
    use_label: bool = True               # score "label: text" (labels carry section and clause names)
    device: Optional[str] = None


@dataclass
class RoutedIndexConfig:
    """Chunks whose ``index`` field has this name form their own search index, searched only when the question
    matches ``query_pattern`` (and not ``exclude_pattern``). Used for the premium tables: hundreds of near-identical
    rows would otherwise crowd the policy text out of the candidate lists."""
    k: int = 12                          # candidates from each search leg of this index
    query_pattern: str = ""
    exclude_pattern: str = ""


_PREMIUM_QUERY = (r"\bhow much\b[^?]*\b(cost|premium|pay for (the|this) (policy|plan|cover))|\b(annual|yearly) premium"
                  r"|\bpremium (for|of|amount|rates?|payable for)\b|\bwhat (is|are|would be) the premium"
                  r"|\b(cost|price)s? (of|for)\b|\bcost (more|less)\b|\b(cheaper|expensive)\b")
_PREMIUM_EXCLUDE = r"instal+ment|grace period|refund|deduction|income tax|discount|loading"


@dataclass
class RetrievalConfig:
    k_dense: int = 32
    k_bm25: int = 32
    use_bm25: bool = True
    rrf_k: int = 60                      # reciprocal rank fusion only orders the union; nothing is cut
    dense_backend: str = "faiss"         # "faiss": vectors computed at start-up and kept in memory;
                                         # "pgvector": vectors stored in Postgres (see ``database``)
    routing: bool = True                 # False = routed-index chunks are searched like all others
    routed_indexes: Dict[str, RoutedIndexConfig] = field(default_factory=lambda: {
        "premium": RoutedIndexConfig(k=12, query_pattern=_PREMIUM_QUERY, exclude_pattern=_PREMIUM_EXCLUDE)})


@dataclass
class ContextConfig:
    token_budget: int = 1500             # hard cap, counted with the answer model's tokenizer, labels included
    title_pinning: bool = True           # sections whose heading words all appear in the question go first
    max_pinned_sections: int = 2
    neighbour_expansion: bool = True     # add the chunk a selected chunk continues into or depends on
    seed_score_floor: float = -5.0       # reranked chunks below this do not fill the context


@dataclass
class GateConfig:
    min_score: float = -5.0              # refuse when the best reranker score is below this


@dataclass
class PromptConfig:
    template: str = "policy_analyst_v2_3"


@dataclass
class MemoryConfig:
    """Conversation memory: a follow-up question ("and for Super Secure?") is rewritten into a standalone question from
    the last turns, then searched and answered like any question. It acts only when a conversation is passed
    (``rag.ask(..., conversation=...)``, ``policy-rag chat``); single questions and the test-set evaluation are
    unchanged. The rewrite uses the answer model with its configured settings (thinking included).
    Off by default: three evaluations did not show a significant gain (docs/evaluation.md#conversation-memory)."""
    enabled: bool = False
    max_turns: int = 3                   # previous turns shown to the rewriter
    answer_chars: int = 400              # characters of each previous answer shown to the rewriter
    max_question_chars: int = 400        # a longer rewrite is rejected (the original question is used)
    copy_words: int = 8                  # a rewrite repeating this many words of an earlier answer is rejected (0: off)
    skip_complete: bool = True           # questions that do not point back ("it", "that", "And ...") are not rewritten
    max_new_tokens: int = 64             # answer length of a rewrite (one line); thinking settings are unchanged
    template: str = "condense_v3"        # prompts.CONDENSE_TEMPLATES (v1, v2: first and second dialogue runs)


@dataclass
class GeneratorConfig:
    type: str = "hf_causal_lm"
    model: str = "Qwen/Qwen3-8B"
    load_in_4bit: bool = True            # NF4 with fp16 compute: about 6.5 GB on a T4
    enable_thinking: bool = True
    think_budget: int = 1024             # thinking tokens; then the model is told to stop thinking and answer
    max_new_tokens: int = 1000           # answer tokens, after the thinking
    sampling: bool = True                # Qwen's recommended sampling, seeded from the prompt; False = greedy
    oom_retry_context_tokens: int = 1000  # on CUDA out-of-memory, retry once with a context of this size
    device: Optional[str] = None


@dataclass
class CacheConfig:
    enabled: bool = True
    path: str = "runs/answer_cache.jsonl"  # shared by all runs: keys include the prompt and generation settings


@dataclass
class EvaluationConfig:
    testset: str = "testsets/optima_secure_v3.json"
    dialogues: str = "testsets/optima_secure_followups.json"   # follow-up conversations (evaluate-dialogues)
    splits: List[str] = field(default_factory=lambda: ["dev", "test"])
    output_dir: str = "runs"
    groundedness: bool = True
    grounding_model: str = "vectara/hallucination_evaluation_model"
    grounding_revision: Optional[str] = "de9a5e6ba9ba49531a022dba17e35ffeb2a6fad8"  # HHEM runs code from its repo:
    # pinned to the commit that graded the Step 8b run; None = latest
    hhem_threshold: float = 0.5          # a sentence is supported when HHEM scores it at or above this
    evidence_removed_test: bool = True   # up to 4 extra answers with the evidence taken out of the context
    repeat_check: bool = True            # 1 answer regenerated without the cache (determinism)


@dataclass
class DecisionConfig:
    """Fixed before results are seen: when does a candidate replace the baseline?"""
    alpha: float = 0.05                  # McNemar exact test on "fully correct", held-out test split
    n_bootstrap: int = 10_000
    max_median_seconds: float = 150.0    # per generated answer
    max_peak_gpu_gb: float = 14.0
    kappa_target: float = 0.7            # agreement of the automatic verdict with human labels


@dataclass
class DatabaseConfig:
    """Postgres with pgvector, used when ``retrieval.dense_backend`` is ``pgvector`` and by the table route
    (``tables.enabled``). The connection string is never
    written in a config file: it is read from the environment variable named here. The database is only read
    (every session is set read-only)."""
    url_env: str = "DATABASE_URL"
    model_key: str = ""                  # which stored vectors to search (rag.embedding_models.model_key)
    connect_timeout: int = 30            # seconds; a suspended Neon compute needs a moment to start
    statement_timeout_ms: int = 30000


TABLE_FALLBACKS = ("table_answer", "keep")


@dataclass
class TablesConfig:
    """The table route (policy_rag/tables.py): questions about the policy's printed tables are answered from the
    typed tables in the database (connection as in ``database``), and the exact values go into the answer model's
    context ahead of the text passages."""
    enabled: bool = False
    doc_id: str = ""                     # the document whose tables are used ("" = the only configured document)
    max_tokens: int = 1500               # longest table passage in the context (longer lists are shortened, and say so)
    link_chunks: bool = True             # text chunks linked to the tables used become search candidates
    pin_linked_chunks: bool = True       # ... and go into the context after the table passage, whatever their score
    max_linked_tokens: int = 600         # at most this many tokens of linked chunks are pinned
    # when the answer has a figure that is in neither the context nor the question, and the tables gave the whole
    # answer (a premium, a limit, ...): "table_answer" replaces it with the answer written from the tables; "keep" keeps it
    on_unsupported_figures: str = "table_answer"


@dataclass
class SqlConfig:
    """The SQL step (policy_rag/sql_step.py, v3.5): questions about the policy's numeric tables (premiums, check-up
    limits, deductible discounts) are answered from SQL the answer model writes over schema ``policy_sql``
    (migration 003). The login must be a member of group ``rag_sql``, which reads ``policy_sql`` and nothing else;
    its connection string is read from the environment variable named here, never from a config file. The SQL is
    written by the answer model with its configured generation settings (thinking included)."""
    enabled: bool = False
    url_env: str = "SQL_DATABASE_URL"
    connect_timeout: int = 30            # seconds; a suspended Neon compute needs a moment to start
    statement_timeout_ms: int = 5000     # a longer query is cancelled (and the model told so)
    max_rows: int = 50                   # a query may return at most this many rows
    max_retries: int = 2                 # corrected replies after one that could not be used (not JSON, refused SQL, ...)
    max_new_tokens: int = 400            # answer tokens of one SQL reply; the thinking settings are unchanged
    template: str = "sql_v2"             # prompts.SQL_TEMPLATES (sql_v1: the first dev run)
    examples: int = 2                    # example rows per table in the schema card
    # after a query runs, code compares its choices (columns, plan, age, place) with the question (sql_checks.py)
    check_question: bool = True
    # v3.6 (needs template sql_v3): the reply's "reading" (each value used, with the question's words it comes
    # from) is verified by code instead (sql_reading.py); check_question is then not used
    reading_check: bool = False
    # closeness (cosine, with the configured embedder) to the tables' reference text that also passes the gate;
    # None: words only. Set by a fixed rule on the dev questions (policy-rag evaluate-sql --calibrate-gate)
    gate_similarity: Optional[float] = None
    # in the pipeline (policy_rag/pipeline.py)
    max_tokens: int = 1200               # longest SQL passage in the context (longer results lose rows, and say so)
    pin_linked_chunks: bool = True       # the text linked to the tables used goes into the context, whatever its score
    max_linked_tokens: int = 600         # ... at most this many tokens of it
    # an answer with a figure that is in neither the context nor the question, when the SQL step answered:
    # "rows" replaces it with the rows written out plainly; "keep" keeps it (the check is recorded either way)
    on_unsupported_figures: str = "rows"


@dataclass
class CalculatorConfig:
    """The policy calculator (policy_rag/calc_step.py, v3.7) in place of the SQL step: the answer model extracts the
    question's details with the question's words for each (prompt ``template``), code checks them, and the engine
    (calculator/engine.py) applies the policy's rules (the private rule file ``rules``) to the printed tables of
    schema policy_sql, read with the app login (``database``). The answer model then explains the result block."""
    enabled: bool = False
    rules: str = ""                      # the rule file (private: it quotes the policy), e.g. data/optima_secure_rules.yaml
    check_rules: bool = True             # at start-up, check the rule file against the policy's words (policy-rag check-rules)
    template: str = "calc_v1"            # prompts.CALC_TEMPLATES
    max_retries: int = 2                 # corrected replies after one that could not be used
    max_new_tokens: int = 700            # answer tokens of one reply; the thinking settings are unchanged
    max_listed: int = 8                  # a detail not stated is listed for every value while the figures fit this many
    # every question gets the extraction call ("all"): the model says whether the calculator is needed, so no word
    # list decides it
    gate: str = "all"
    # an answer with a figure that is in neither the context nor the question: "block" replaces it with the result
    # block written out plainly; "keep" keeps it (the check is recorded either way)
    on_unsupported_figures: str = "block"


@dataclass
class Config:
    documents: List[DocumentConfig] = field(default_factory=list)
    embedder: EmbedderConfig = field(default_factory=EmbedderConfig)
    reranker: RerankerConfig = field(default_factory=RerankerConfig)
    retrieval: RetrievalConfig = field(default_factory=RetrievalConfig)
    context: ContextConfig = field(default_factory=ContextConfig)
    gate: GateConfig = field(default_factory=GateConfig)
    prompt: PromptConfig = field(default_factory=PromptConfig)
    generator: GeneratorConfig = field(default_factory=GeneratorConfig)
    memory: MemoryConfig = field(default_factory=MemoryConfig)
    cache: CacheConfig = field(default_factory=CacheConfig)
    evaluation: EvaluationConfig = field(default_factory=EvaluationConfig)
    decision: DecisionConfig = field(default_factory=DecisionConfig)
    database: DatabaseConfig = field(default_factory=DatabaseConfig)
    tables: TablesConfig = field(default_factory=TablesConfig)
    sql: SqlConfig = field(default_factory=SqlConfig)
    calculator: CalculatorConfig = field(default_factory=CalculatorConfig)
    plugins: List[str] = field(default_factory=list)   # modules imported first (they can register new component types)
    source: Optional[str] = None         # the file this config was read from (set by load_config)

    def to_dict(self) -> dict:
        return dataclasses.asdict(self)

    def fingerprint(self) -> str:
        import hashlib
        d = self.to_dict()
        d.pop("source", None)
        return hashlib.sha256(json.dumps(d, sort_keys=True).encode()).hexdigest()[:12]


# ---------------------------------------------------------------------------------------------------- loading
DENSE_BACKENDS = ("faiss", "pgvector")


class ConfigError(ValueError):
    pass


def _build(cls, data: Any, where: str):
    """Dataclass ``cls`` from a dict, recursively; unknown keys are errors."""
    if not dataclasses.is_dataclass(cls):
        return data
    if data is None:
        data = {}
    if not isinstance(data, dict):
        raise ConfigError(f"{where}: expected a mapping, got {type(data).__name__}")
    hints = get_type_hints(cls)
    names = {f.name for f in dataclasses.fields(cls)}
    unknown = set(data) - names
    if unknown:
        raise ConfigError(f"{where}: unknown setting(s) {sorted(unknown)}; allowed: {sorted(names)}")
    kwargs = {}
    for f in dataclasses.fields(cls):
        if f.name not in data:
            continue
        kwargs[f.name] = _convert(hints[f.name], data[f.name], f"{where}.{f.name}")
    return cls(**kwargs)


def _convert(tp, value, where):
    origin, args = get_origin(tp), get_args(tp)
    if origin is Union:                                   # Optional[X]
        if value is None:
            return None
        tp = next(a for a in args if a is not type(None))
        origin, args = get_origin(tp), get_args(tp)
    if dataclasses.is_dataclass(tp):
        return _build(tp, value, where)
    if origin in (list, List):
        if not isinstance(value, list):
            raise ConfigError(f"{where}: expected a list")
        return [_convert(args[0], v, f"{where}[{i}]") for i, v in enumerate(value)]
    if origin in (dict, Dict):
        if not isinstance(value, dict):
            raise ConfigError(f"{where}: expected a mapping")
        return {k: _convert(args[1], v, f"{where}.{k}") for k, v in value.items()}
    if tp is float and isinstance(value, int) and not isinstance(value, bool):
        return float(value)
    if tp in (int, float, str, bool) and not isinstance(value, tp):
        raise ConfigError(f"{where}: expected {tp.__name__}, got {value!r}")
    return value


def _merge(base: dict, extra: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (extra or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict) and k != "routed_indexes":
            out[k] = _merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def _read_yaml(path: Path, seen=()) -> dict:
    path = Path(path)
    if path.resolve() in seen:
        raise ConfigError(f"{path}: circular 'extends'")
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    parent = data.pop("extends", None)
    if parent:
        base = _read_yaml((path.parent / parent), seen + (path.resolve(),))
        data = _merge(base, data)
    return data


def parse_override(text: str):
    """'generator.think_budget=1536' -> (['generator', 'think_budget'], 1536). The value is read as YAML."""
    if "=" not in text:
        raise ConfigError(f"override {text!r}: expected key=value")
    key, value = text.split("=", 1)
    return key.strip().split("."), yaml.safe_load(value)


def apply_overrides(data: dict, overrides) -> dict:
    data = copy.deepcopy(data)
    for item in overrides or []:
        keys, value = parse_override(item) if isinstance(item, str) else item
        cur = data
        for k in keys[:-1]:
            cur = cur.setdefault(k, {})
        cur[keys[-1]] = value
    return data


def load_config(path: Union[str, Path, None] = None, overrides=None, data: Optional[dict] = None) -> Config:
    """Read a YAML config (following ``extends``), apply ``key=value`` overrides and validate everything."""
    raw = dataclasses.asdict(Config())                    # defaults first, so overrides can reach every setting
    raw = _merge(raw, _read_yaml(Path(path)) if path else {})
    raw = _merge(raw, data or {})
    raw = apply_overrides(raw, overrides)
    cfg = _build(Config, raw, "config")
    cfg.source = str(path) if path else None
    import importlib
    for module in cfg.plugins:
        importlib.import_module(module)
    ids = [d.id for d in cfg.documents]
    if len(ids) != len(set(ids)):
        raise ConfigError(f"documents: ids must be unique, got {ids}")
    if cfg.retrieval.dense_backend not in DENSE_BACKENDS:
        raise ConfigError(f"retrieval.dense_backend: expected one of {list(DENSE_BACKENDS)}, "
                          f"got {cfg.retrieval.dense_backend!r}")
    if cfg.retrieval.dense_backend == "pgvector" and not cfg.database.model_key:
        raise ConfigError("database.model_key: required with retrieval.dense_backend: pgvector "
                          "(the key the vectors were stored under)")
    if cfg.tables.on_unsupported_figures not in TABLE_FALLBACKS:
        raise ConfigError(f"tables.on_unsupported_figures: expected one of {list(TABLE_FALLBACKS)}, "
                          f"got {cfg.tables.on_unsupported_figures!r}")
    if cfg.tables.enabled and not cfg.tables.doc_id and len(ids) != 1:
        raise ConfigError(f"tables.doc_id: required with tables.enabled when several documents are configured ({ids})")
    if cfg.tables.enabled and cfg.tables.doc_id and cfg.tables.doc_id not in ids:
        raise ConfigError(f"tables.doc_id: {cfg.tables.doc_id!r} is not a configured document ({ids})")
    if cfg.sql.enabled and cfg.tables.enabled:
        raise ConfigError("sql.enabled and tables.enabled cannot both be on: migration 003 replaced the typed tables "
                          "the table route reads (use the SQL step with a database at migration 003)")
    if cfg.sql.on_unsupported_figures not in ("rows", "keep"):
        raise ConfigError(f"sql.on_unsupported_figures: expected rows or keep, got {cfg.sql.on_unsupported_figures!r}")
    if cfg.sql.gate_similarity is not None and not -1 <= cfg.sql.gate_similarity <= 1:
        raise ConfigError("sql.gate_similarity: a cosine between -1 and 1, or null")
    if cfg.sql.max_rows < 1 or cfg.sql.max_retries < 0 or cfg.sql.statement_timeout_ms < 1 or cfg.sql.examples < 0:
        raise ConfigError("sql: max_rows and statement_timeout_ms must be at least 1, max_retries and examples at least 0")
    if cfg.calculator.enabled and (cfg.sql.enabled or cfg.tables.enabled):
        raise ConfigError("calculator.enabled cannot be on with sql.enabled or tables.enabled: the calculator takes the "
                          "SQL step's place")
    if cfg.calculator.enabled and not cfg.calculator.rules:
        raise ConfigError("calculator.rules: the rule file is required with calculator.enabled")
    if cfg.calculator.gate != "all":
        raise ConfigError(f"calculator.gate: expected all, got {cfg.calculator.gate!r}")
    if cfg.calculator.on_unsupported_figures not in ("block", "keep"):
        raise ConfigError("calculator.on_unsupported_figures: expected block or keep, got "
                          f"{cfg.calculator.on_unsupported_figures!r}")
    if cfg.calculator.max_retries < 0 or cfg.calculator.max_listed < 1:
        raise ConfigError("calculator: max_retries must be at least 0 and max_listed at least 1")
    if cfg.embedder.padding_side not in (None, "left", "right"):
        raise ConfigError(f"embedder.padding_side: expected left, right or null, got {cfg.embedder.padding_side!r}")
    return cfg


def resolve_input(path: Union[str, Path], cfg: Optional[Config] = None) -> Path:
    """An input path from a config: as given (relative to the working directory) if it exists, else relative to the
    config file's folder or one of its parents (so ``configs/experiments/x.yaml`` finds ``data/...`` at the root)."""
    p = Path(path)
    if p.is_absolute() or p.exists() or cfg is None or not cfg.source:
        return p
    here = Path(cfg.source).resolve().parent
    for folder in [here, *here.parents][:4]:
        if (folder / p).exists():
            return folder / p
    return p
