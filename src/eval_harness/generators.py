"""Answer generators: a labelled mock for offline demo/CI, and an optional
OpenAI-compatible adapter enabled purely by environment variables."""
from __future__ import annotations
import json, os, urllib.request
from .dataset import EvalCase
from .text import sentences, tf_cosine

class MockGenerator:
    """Extractive mock LLM (clearly labelled): picks the source sentences
    most relevant to the question and cites them. Deterministic, no keys,
    and faithful by construction -- useful as a regression baseline."""
    name="mock-extractive"
    def generate(self, case: EvalCase) -> str:
        ranked=[]
        for i, src in enumerate(case.sources, 1):
            for sent in sentences(src):
                ranked.append((tf_cosine(case.question, sent), i, sent.rstrip(".!?")))
        ranked.sort(key=lambda x: -x[0])
        picked=ranked[:2] if ranked else []
        if not picked:
            return "I do not have enough information to answer."
        return " ".join(f"{text} [{i}]." for _, i, text in picked)

class OpenAICompatibleGenerator:
    """Optional real-LLM adapter. Uses only urllib so the core stays
    dependency-free. Configure OPENAI_API_KEY, OPENAI_BASE_URL, MODEL."""
    def __init__(self, api_key: str, base_url: str="https://api.openai.com/v1",
                 model: str="gpt-4o-mini", timeout: float=30.0):
        self.api_key, self.base_url, self.model, self.timeout = api_key, base_url.rstrip("/"), model, timeout
        self.name=f"openai-compatible:{model}"
    @classmethod
    def from_env(cls) -> "OpenAICompatibleGenerator | None":
        key=os.environ.get("OPENAI_API_KEY")
        if not key:
            return None
        return cls(key, os.environ.get("OPENAI_BASE_URL","https://api.openai.com/v1"),
                   os.environ.get("MODEL","gpt-4o-mini"))
    def generate(self, case: EvalCase) -> str:
        numbered="\n".join(f"[{i}] {s}" for i,s in enumerate(case.sources,1))
        payload={"model":self.model,"temperature":0,"messages":[
            {"role":"system","content":"Answer only from the sources. Cite every sentence like [1]."},
            {"role":"user","content":f"Sources:\n{numbered}\n\nQuestion: {case.question}"}]}
        req=urllib.request.Request(f"{self.base_url}/chat/completions",
            data=json.dumps(payload).encode(),
            headers={"Content-Type":"application/json","Authorization":f"Bearer {self.api_key}"})
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:  # noqa: S310 (configured base URL)
            data=json.loads(resp.read())
        return data["choices"][0]["message"]["content"].strip()
