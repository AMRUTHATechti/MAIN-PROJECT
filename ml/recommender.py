import json
import re
from pathlib import Path

from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS, TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

DATA_DIR = Path(__file__).resolve().parent.parent / "data"

# How much each part counts in the career match (they add up to 1.00).
MATCH_WEIGHTS = {"interest": 0.60, "aptitude": 0.25, "personality": 0.15}
COURSE_TYPES = ("course", "certification")
YEARS = ("1", "2", "3", "4")
MIN_RELEVANCE = 30           # hide courses that are less than 30% as relevant as the best one


def load_json(file_name):
    with open(DATA_DIR / file_name, encoding="utf-8") as f:
        return json.load(f)


def scores_by_key(rows):
    """[{"key": "logical", "value": 67}, ...] becomes {"logical": 67, ...}."""
    return {row["key"]: row["value"] for row in rows}


def weighted_average(weights, scores):
    """Average of the student's scores, where each item counts as much as its weight.
    Items the student was not asked about (other departments) are skipped."""
    pairs = [(weight, scores[key]) for key, weight in weights.items() if key in scores]
    total_weight = sum(weight for weight, _ in pairs)
    if total_weight == 0:
        return 0.0
    return sum(weight * score for weight, score in pairs) / total_weight


def has_keys(result):
    """Results saved before the 'key' field existed cannot be analysed."""
    return all("key" in row for row in result["interests"])


def is_flat(result):
    """True when all interest scores are nearly the same (for example, 'agree' to everything)."""
    values = [row["value"] for row in result["interests"]]
    return max(values) - min(values) < 20


# ---------------------------------------------------------------- 1. career matching
def rank_careers(result, department, labels, top_n=5):
    interest = scores_by_key(result["interests"])
    aptitude = scores_by_key(result["aptitude"])
    personality = scores_by_key(result["personality"])

    ranked = []
    for career in load_json("careers.json")["careers"]:
        if "all" not in career["branches"] and department not in career["branches"]:
            continue                                    # not a career for this department

        interest_fit = weighted_average(career["interest"], interest)
        aptitude_fit = weighted_average(career["aptitude"], aptitude)
        personality_fit = weighted_average(career["personality"], personality)
        match = (MATCH_WEIGHTS["interest"] * interest_fit
                 + MATCH_WEIGHTS["aptitude"] * aptitude_fit
                 + MATCH_WEIGHTS["personality"] * personality_fit)

        # Interest areas this career needs where the student scored well (at least 50%)
        strong = [key for key in career["interest"] if interest.get(key, 0) >= 50]
        strong.sort(key=lambda key: interest[key], reverse=True)

        ranked.append({
            "id": career["id"], "title": career["title"], "summary": career["summary"],
            "keywords": career["keywords"], "match": round(match),
            "interest_fit": round(interest_fit), "aptitude_fit": round(aptitude_fit),
            "personality_fit": round(personality_fit),
            "reasons": [labels[key] for key in strong[:2]],
        })

    ranked.sort(key=lambda career: career["match"], reverse=True)
    return ranked[:top_n]


# ---------------------------------------------------------------- 2. the 4-year plan
def build_plan(career_id, department):
    """Combine three layers for each year: the career, the department and general items."""
    data = load_json("activities.json")
    career = next(c for c in load_json("careers.json")["careers"] if c["id"] == career_id)

    plan = []
    for year in YEARS:
        layers = [("Career", career["plan"][year]),
                  ("Department", data["departments"][department][year]),
                  ("General", data["universal"][year])]
        items, seen = [], set()
        for layer, ids in layers:
            for activity_id in ids:
                if activity_id not in seen:               # never show the same item twice
                    seen.add(activity_id)
                    items.append({**data["activities"][activity_id],
                                  "id": activity_id, "layer": layer})
        plan.append({"year": int(year), "title": data["years"][year]["title"],
                     "theme": data["years"][year]["theme"], "activities": items})
    return plan


# ---------------------------------------------------------------- 3. best courses (machine learning)
def course_pool(department):
    """Every course or certification that could appear in a plan for this department."""
    data = load_json("activities.json")
    ids = []
    for year in YEARS:
        ids += data["universal"][year] + data["departments"][department][year]
    for career in load_json("careers.json")["careers"]:
        if "all" in career["branches"] or department in career["branches"]:
            for year in YEARS:
                ids += career["plan"][year]
    unique_ids = list(dict.fromkeys(ids))                 # remove repeats, keep the order
    return [(i, data["activities"][i]) for i in unique_ids
            if data["activities"][i]["type"] in COURSE_TYPES]


def tokenize(text):
    """Split text into lower-case words, drop filler words, and strip a plural 's'
    so that 'microcontrollers' and 'microcontroller' count as the same word."""
    words = re.findall(r"[a-z0-9]+", text.lower())
    words = [w for w in words if w not in ENGLISH_STOP_WORDS and len(w) > 1]
    return [w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w
            for w in words]


def rank_courses(query_text, department, year_in_plan, top_n=6):
    """TF-IDF turns every course description into a vector of word weights.
    Cosine similarity then measures how close each course is to the student's profile text."""
    pool = course_pool(department)
    documents = [activity["title"] + ". " + activity["what"] for _, activity in pool]

    # sublinear_tf: a word repeated 3 times counts a little more than once, not 3 times more
    vectorizer = TfidfVectorizer(tokenizer=tokenize, lowercase=False, token_pattern=None,
                                 sublinear_tf=True)
    course_vectors = vectorizer.fit_transform(documents)
    query_words = " ".join(dict.fromkeys(tokenize(query_text)))      # each word only once
    student_vector = vectorizer.transform([query_words])
    similarity = cosine_similarity(student_vector, course_vectors).ravel()

    best = similarity.max() if len(similarity) else 0
    if best == 0:
        return []
    order = similarity.argsort()[::-1][:top_n]
    courses = []
    for i in order:
        relevance = round(100 * similarity[i] / best)               # 100 = closest course
        if relevance >= MIN_RELEVANCE:
            courses.append({**pool[i][1], "id": pool[i][0], "relevance": relevance,
                            "year": year_in_plan.get(pool[i][0])})
    return courses


# ---------------------------------------------------------------- everything for the dashboard
def analyse(result, department, labels, wanted_career=None):
    top = rank_careers(result, department, labels)
    chosen = next((c for c in top if c["id"] == wanted_career), top[0])
    plan = build_plan(chosen["id"], department)

    year_in_plan = {}
    for year in plan:
        for item in year["activities"]:
            year_in_plan.setdefault(item["id"], year["year"])

    top_interests = [row["label"] for row in result["interests"][:3]]
    query_text = " ".join([chosen["title"], chosen["keywords"]] + top_interests)
    return {
        "top_careers": top,
        "chosen": chosen,
        "plan": plan,
        "courses": rank_courses(query_text, department, year_in_plan),
        "flat": is_flat(result),
    }


def chart_data(result):
    """The numbers for the two charts, ready to be sent as JSON."""
    strengths = result["aptitude"] + result["personality"]
    return {
        "interests": {"labels": [r["label"] for r in result["interests"]],
                      "values": [r["value"] for r in result["interests"]]},
        "strengths": {"labels": [r["label"] for r in strengths],
                      "values": [r["value"] for r in strengths]},
    }