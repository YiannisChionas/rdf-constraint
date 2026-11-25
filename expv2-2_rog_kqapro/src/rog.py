"""Reasoning on Graphs (RoG), ICLR 2024 (Luo et al., arXiv:2310.01061,
github.com/RManLuo/reasoning-on-graphs) — planning -> retrieval -> reasoning.

Official method: a fine-tuned LLM ("RoG planner") generates relation-path
plans; a deterministic BFS (`bfs_with_rule` in their utils.py) retrieves
concrete paths from the KG that match each plan; an LLM (any off-the-shelf
model, their "plug-and-play" mode) answers from the retrieved paths. We
have no fine-tuned planner, so the planning step here is qwen3:14b via
few-shot prompting instead — everything else (deterministic BFS retrieval,
plug-and-play-style reasoning) follows their design.

Key structural difference from our ToG implementation (src/tog.py, same
repo): RoG plans the *entire* path upfront in one LLM call, then retrieves
deterministically with no further LLM involvement in exploration, then
answers once — no iterative hop-by-hop pruning/scoring/sufficiency-check
loop. Fewer LLM calls per question (2 vs ToG's ~5-7).

Reasoning-step instruction text is their own SAQ_RULE_INSTRUCTION from
build_qa_input.py, adapted to our ANSWER: tag (for comparability with
src/tog.py's scoring) instead of their "return as a list" format.
"""
from __future__ import annotations

import re

from .kb import KB
from .llm import OllamaClient

NAIVE_PLANNING_PROMPT = """Please generate a valid relation path that can be helpful for answering the following question.

A relation path is a short chain of 1 to {max_len} relation names, in the
order you would follow them in a knowledge graph starting from an entity
named in the question, to reach the answer.

Few-shot examples:

Question: What is the capital of the country where the Eiffel Tower is located?
PATH: location -> capital of

Question: What nationality is the director of the film Titanic?
PATH: director -> country of citizenship

Question: Which company manufactures the car driven by the winner of the 2008 Formula One championship?
PATH: winner -> manufacturer

Now generate up to {k} candidate relation paths for this question. Reply
with ONLY the paths, one per line, each in this exact format (use "->" to
separate relation names):
PATH: relation1 -> relation2

Question: {question}
"""

SCHEMA_AWARE_PLANNING_PROMPT = """Please generate a valid relation path that can be helpful for answering the following question.

A relation path is a short chain of 1 to {max_len} relation names, in the
order you would follow them in a knowledge graph starting from an entity
named in the question, to reach the answer.

The FIRST relation in every path MUST be chosen from this list — these are
the actual relations that exist on the entity/entities this question
starts from in our knowledge graph (do not invent a first relation that
isn't in this list; an attribute like an ID code is NOT a relation):
{available_relations}

If a path needs a second hop, you may use your general knowledge to guess
a plausible second relation name (it will be checked against the graph;
if it doesn't exist there, that path is simply dropped).

Few-shot examples (illustrative only — the relation names available to you
for this question are the list above, not these):

Question: What is the capital of the country where the Eiffel Tower is located?
PATH: location -> capital of

Question: What nationality is the director of the film Titanic?
PATH: director -> country of citizenship

Now generate up to {k} candidate relation paths for this question. Reply
with ONLY the paths, one per line, each in this exact format (use "->" to
separate relation names):
PATH: relation1 -> relation2

Question: {question}
"""

REASONING_PROMPT = """Based on the reasoning paths, please answer the given question.

Reasoning Paths:
{paths}

Question: {question}

End your response with the final answer on its own line, in this exact
format:
ANSWER: <answer>
The <answer> must be ONLY the bare answer itself (a name, number, date,
or yes/no) — do not restate the question or add any other words.
Example: if the question is "Which city is bigger?" and the answer is
Paris, write exactly "ANSWER: Paris", not "ANSWER: Paris is bigger".
"""

_PATH_RE = re.compile(r"PATH:\s*(.+)", re.IGNORECASE)
_ANSWER_RE = re.compile(r"ANSWER:\s*(.+)", re.IGNORECASE)


def _extract_answer(raw_content: str) -> str:
    matches = _ANSWER_RE.findall(raw_content)
    if matches:
        return matches[-1].strip().strip(".")
    return raw_content.strip().splitlines()[-1].strip() if raw_content.strip() else ""


def parse_paths(raw_content: str, max_len: int = 3) -> list[list[str]]:
    paths = []
    for line in _PATH_RE.findall(raw_content):
        rels = [r.strip() for r in line.split("->") if r.strip()]
        if rels:
            paths.append(rels[:max_len])
    return paths


def _rel_matches(predicted: str, actual: str) -> bool:
    p, a = predicted.strip().lower(), actual.strip().lower()
    return p == a or p in a or a in p


def retrieve_reasoning_paths(
    kb: KB,
    topic_entities: list[tuple[str, str]],
    plans: list[list[str]],
    max_branch: int = 8,
    max_paths: int = 20,
) -> list[list[tuple[str, str, str]]]:
    """Deterministic BFS matching each plan's relation sequence, starting
    from each topic entity (RoG's `bfs_with_rule`, reimplemented here)."""
    all_paths: list[list[tuple[str, str, str]]] = []
    for _, eid in topic_entities:
        for plan in plans:
            frontier = [(eid, [])]  # (current_entity_id, chain_so_far)
            for rel in plan:
                next_frontier = []
                for cur_id, chain in frontier:
                    cur_name = kb.name(cur_id)
                    matches = [n for n in kb.neighbors(cur_id) if _rel_matches(rel, n["predicate"])]
                    for n in matches[:max_branch]:
                        subj, obj = (cur_name, n["target_name"]) if n["direction"] == "forward" else (n["target_name"], cur_name)
                        next_frontier.append((n["target_id"], chain + [(subj, n["predicate"], obj)]))
                frontier = next_frontier
                if not frontier:
                    break
            for _, chain in frontier:
                if chain:
                    all_paths.append(chain)
            if len(all_paths) >= max_paths:
                return all_paths[:max_paths]
    return all_paths


def _fmt_paths(paths: list[list[tuple[str, str, str]]]) -> str:
    if not paths:
        return "(none)"
    lines = []
    for chain in paths:
        lines.append(" -> ".join([chain[0][0]] + [f"{p} -> {o}" for _, p, o in chain]))
    return "\n".join(f"- {line}" for line in lines)


def answer_with_rog(
    client: OllamaClient,
    model: str,
    kb: KB,
    question: str,
    k: int = 3,
    max_path_len: int = 2,
    schema_aware: bool = True,
) -> dict:
    calls = 0
    topic_entities = kb.find_topic_entities(question)
    if not topic_entities:
        result = client.chat(
            model=model,
            messages=[{"role": "user", "content": REASONING_PROMPT.format(
                question=question, paths="(none)")}],
            temperature=0.0, think=False,
        )
        calls += 1
        return {"answer": _extract_answer(result.content), "raw_content": result.content,
                "no_topic_entity": True, "llm_calls": calls, "plans": [], "reasoning_paths": [],
                "topic_entities": []}

    if schema_aware:
        available_relations = sorted({
            n["predicate"] for _, eid in topic_entities for n in kb.neighbors(eid)
        })
        rel_list = "\n".join(f"- {r}" for r in available_relations) if available_relations else "(none found)"
        prompt = SCHEMA_AWARE_PLANNING_PROMPT.format(
            question=question, k=k, max_len=max_path_len, available_relations=rel_list)
    else:
        prompt = NAIVE_PLANNING_PROMPT.format(question=question, k=k, max_len=max_path_len)

    plan_result = client.chat(
        model=model,
        messages=[{"role": "user", "content": prompt}],
        temperature=0.0, think=False,
    )
    calls += 1
    plans = parse_paths(plan_result.content, max_len=max_path_len)

    reasoning_paths = retrieve_reasoning_paths(kb, topic_entities, plans) if plans else []

    result = client.chat(
        model=model,
        messages=[{"role": "user", "content": REASONING_PROMPT.format(
            question=question, paths=_fmt_paths(reasoning_paths))}],
        temperature=0.0, think=False,
    )
    calls += 1
    return {
        "answer": _extract_answer(result.content),
        "raw_content": result.content,
        "no_topic_entity": False,
        "llm_calls": calls,
        "plans": plans,
        "reasoning_paths": reasoning_paths,
        "topic_entities": [name for name, _ in topic_entities],
    }
