"""Groundedness scoring when the grader's model runs out of GPU memory: a sentence too long to score even alone is
left unscored and the run goes on (the calc2 run stopped in grading on one very long context). No model is loaded:
a stand-in model and torch are used."""
import contextlib
import sys
import types

import pytest

import policy_rag.evaluation.grounding as grounding
from policy_rag.evaluation.grounding import HHEMGrounder


class OOM(Exception):
    pass


class Model:
    """Scores 0.9 per pair; runs out of memory on a batch of more than one pair with a long context, and on any pair
    whose context is "huge"."""

    def predict(self, pairs):
        if any(c == "huge" for c, _ in pairs) and (len(pairs) > 1 or pairs[0][0] == "huge"):
            raise OOM()
        if len(pairs) > 1 and any(c == "long" for c, _ in pairs):
            raise OOM()
        return [0.9 if "fine" in s else 0.1 for _, s in pairs]


@pytest.fixture
def grounder(monkeypatch):
    torch = types.ModuleType("torch")
    torch.no_grad = contextlib.nullcontext
    monkeypatch.setitem(sys.modules, "torch", torch)
    monkeypatch.setattr(grounding, "is_oom", lambda e: isinstance(e, OOM))
    monkeypatch.setattr(grounding, "free_gpu", lambda: None)
    g = HHEMGrounder(batch_size=4, device="cpu")
    g.model = Model()
    return g


def test_a_batch_out_of_memory_is_scored_one_sentence_at_a_time(grounder):
    assert grounder.scores([("long", "a fine one"), ("long", "a bad one")]) == [0.9, 0.1]


def test_a_sentence_too_long_even_alone_is_left_unscored_and_the_run_goes_on(grounder):
    assert grounder.scores([("huge", "a fine one")]) == [None]
    rec = {"answer": "This sentence is fine and supported. This other sentence is bad and unsupported.",
           "context": "huge"}
    grounder.ground_record(rec)
    assert rec["grounding"] == {"units": 2, "supported": None, "groundedness": None, "hallucinated": False,
                                "not_scored": 2}
    rec = {"answer": "This sentence is fine and supported. This other sentence is bad and unsupported.",
           "context": "short"}
    grounder.ground_record(rec)
    assert rec["grounding"]["groundedness"] == 0.5 and "not_scored" not in rec["grounding"]


def test_another_error_still_stops_the_run(grounder):
    grounder.model = types.SimpleNamespace(predict=lambda pairs: (_ for _ in ()).throw(ValueError("broken")))
    with pytest.raises(ValueError):
        grounder.scores([("short", "a fine one")])
