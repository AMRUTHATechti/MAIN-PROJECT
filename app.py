from flask import Flask, render_template, request
from ml.assessment_scoring import load_questions, score_assessment

app = Flask(__name__)

# The cards shown in the "Features" section of the home page.
FEATURES = [
    {"icon": "bi-person-badge", "title": "Smart Student Profile",
     "text": "Keep your academics, skills, certificates, projects and internships in one place."},
    {"icon": "bi-clipboard-check", "title": "Aptitude and Interest Assessment",
     "text": "Discover your strengths, personality and interests with a guided assessment."},
    {"icon": "bi-stars", "title": "Personalised Recommendations",
     "text": "Get career domains, courses and project ideas that match your profile."},
    {"icon": "bi-puzzle", "title": "Skill Gap Analysis",
     "text": "See which skills your dream career needs and which ones you are missing."},
    {"icon": "bi-graph-up-arrow", "title": "Progress Dashboard",
     "text": "Track grades, skills and goals semester by semester with clear charts."},
    {"icon": "bi-chat-dots", "title": "AI Career Assistant",
     "text": "Ask about placements, resumes, interviews and higher studies, any time."},
]

# The steps shown in the "How it works" section.
STEPS = [
    {"title": "Register", "text": "Create your free account and build your student profile."},
    {"title": "Assess", "text": "Take the aptitude, personality and interest assessment."},
    {"title": "Get Your Roadmap", "text": "Receive personalised career recommendations."},
    {"title": "Grow", "text": "Close skill gaps, track progress and ask the AI assistant."},
]


@app.route("/")
def home():
    return render_template("index.html", features=FEATURES, steps=STEPS)


@app.route("/login")
def login():
    return render_template("placeholder.html", title="Login",
                           message="The login form will be built on Day 9.")


@app.route("/register")
def register():
    return render_template("placeholder.html", title="Register",
                           message="The registration form will be built on Day 8.")

@app.route("/assessment", methods=["GET", "POST"])
def assessment():
    questions = load_questions()
    if request.method == "POST":
        result = score_assessment(questions, request.form)
        return render_template("assessment_result.html", result=result)
    return render_template("assessment.html", questions=questions)

if __name__ == "__main__":
    app.run(debug=True)