import json
from pathlib import Path

# data/questions.json sits one folder above this file's folder (ml/).
DATA_FILE = Path(__file__).resolve().parent.parent / "data" / "questions.json"


def load_questions():
    """Read the question bank from the JSON file."""
    with open(DATA_FILE, encoding="utf-8") as f:
        return json.load(f)

def questions_for_branch(bank, branch_key):
    """Pick the question set for one branch: the shared career interests
    plus the interests of that branch."""
    branch = bank["branches"][branch_key]
    wanted = bank["shared_domains"] + branch["domains"]
    interest = [q for q in bank["interest"] if q["domain"] in wanted]
    return {**bank, "interest": interest}      # a copy of the bank with fewer interest questions

def to_int(value, default):
    """Turn text like "3" into the number 3. Use the default if that is impossible."""
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def likert_percent(questions, group_key, form):
    """Average the 1-5 answers of each group (trait or domain) and convert to 0-100%."""
    sums, counts = {}, {}
    for q in questions:
        group = q[group_key]
        value = to_int(form.get(q["id"]), 3)
        value = max(1, min(5, value))          # keep it between 1 and 5
        sums[group] = sums.get(group, 0) + value
        counts[group] = counts.get(group, 0) + 1
    # An average of 1 gives 0% and an average of 5 gives 100%.
    return {g: round((sums[g] / counts[g] - 1) / 4 * 100) for g in sums}


def as_rows(scores, labels, biggest_first=False):
    """Turn {"logical": 67} into [{"label": "Logical reasoning", "value": 67}]."""
    rows = [{"key": key, "label": labels[key], "value": value} for key, value in scores.items()]
    if biggest_first:
        rows.sort(key=lambda row: row["value"], reverse=True)
    return rows


def score_assessment(bank, form):
    """Rule-based scoring. `form` holds the student's answers, keyed by question id."""
    labels = bank["labels"]

    # 1. Aptitude: percentage of correct answers in each category
    right, total = {}, {}
    for q in bank["aptitude"]:
        cat = q["category"]
        total[cat] = total.get(cat, 0) + 1
        if to_int(form.get(q["id"]), -1) == q["answer"]:
            right[cat] = right.get(cat, 0) + 1
    aptitude = {cat: round(100 * right.get(cat, 0) / total[cat]) for cat in total}
    overall = round(100 * sum(right.values()) / sum(total.values()))

    # 2. Personality traits and 3. career interests (both use the 1-5 scale)
    personality = likert_percent(bank["personality"], "trait", form)
    interest = likert_percent(bank["interest"], "domain", form)

    return {
        "aptitude_overall": overall,
        "aptitude": as_rows(aptitude, labels),
        "personality": as_rows(personality, labels),
        "interests": as_rows(interest, labels, biggest_first=True),
    }