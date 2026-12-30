import hmac
import os
import re
import secrets
from datetime import date, datetime
from functools import wraps

from flask import (Flask, abort, flash, g, jsonify, redirect, render_template, request,
                   session, url_for)
from sqlalchemy.exc import IntegrityError

from ml.assessment_scoring import load_questions, questions_for_branch, score_assessment
from models import AssessmentResult, User, db
from ml.recommender import analyse, chart_data, has_keys

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "dev-only-change-me")
app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///elevateu.db"   # file: instance/elevateu.db
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

db.init_app(app)
with app.app_context():
    db.create_all()          # creates the tables the first time the app starts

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
    {"title": "Register", "text": "Create your account and build your profile."},
    {"title": "Assess", "text": "Take the aptitude, personality and interest assessment."},
    {"title": "Get Your Roadmap", "text": "Receive personalised career recommendations."},
    {"title": "Grow", "text": "Close skill gaps, track progress and ask the AI assistant."},
]

BOARDS = ["CBSE", "ICSE / ISC", "State Board", "Other"]
GENDERS = ["Female", "Male", "Other", "Prefer not to say"]
EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


# ---------------------------------------------------------------- security helpers
def csrf_token():
    """A secret random value stored in the session and placed in every form."""
    if "csrf_token" not in session:
        session["csrf_token"] = secrets.token_hex(16)
    return session["csrf_token"]


app.jinja_env.globals["csrf_token"] = csrf_token      # lets templates call csrf_token()


@app.before_request
def protect_from_csrf():
    """Reject any POST that does not carry the secret token of this session."""
    if request.method == "POST":
        sent = request.form.get("csrf_token", "")
        expected = session.get("csrf_token", "")
        if not expected or not hmac.compare_digest(sent.encode(), expected.encode()):
            abort(400, "Security token missing or wrong. Go back, refresh the page and try again.")


@app.before_request
def load_logged_in_user():
    """If the session cookie holds a user id, load that student into g.user."""
    g.user = None
    if request.endpoint == "static":
        return
    user_id = session.get("user_id")
    if user_id is not None:
        g.user = db.session.get(User, user_id)


@app.context_processor
def inject_user():
    return {"current_user": g.user}                  # templates can use current_user


def login_required(view):
    """Put @login_required under @app.route to protect a page."""
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.user is None:
            if request.path.startswith("/api/"):     # programs expect JSON, not a login page
                return jsonify({"error": "Please log in."}), 401
            flash("Please log in to continue.", "warning")
            return redirect(url_for("login", next=request.path))
        return view(*args, **kwargs)
    return wrapped


def safe_next(target):
    """Allow redirects only to pages on our own site."""
    if target and target.startswith("/") and not target.startswith("//") and "\\" not in target:
        return target
    return None


# ---------------------------------------------------------------- validation helpers
def parse_percent(text, label, errors):
    """Return a number between 0 and 100, or None (and add an error message)."""
    try:
        value = float(text)
    except (TypeError, ValueError):
        errors.append(f"{label} must be a number.")
        return None
    if not 0 <= value <= 100:
        errors.append(f"{label} must be between 0 and 100.")
        return None
    return value


def parse_date(text, label, errors):
    """Return a date from text like 2007-05-21, or None."""
    if not text:
        return None
    try:
        value = datetime.strptime(text, "%Y-%m-%d").date()
    except ValueError:
        errors.append(f"{label} is not a valid date.")
        return None
    if value >= date.today():
        errors.append(f"{label} must be in the past.")
        return None
    return value


# ---------------------------------------------------------------- pages
@app.route("/")
def home():
    return render_template("index.html", features=FEATURES, steps=STEPS)


@app.route("/register", methods=["GET", "POST"])
def register():
    if g.user:
        return redirect(url_for("dashboard"))

    branches = load_questions()["branches"]
    page = dict(branches=branches, boards=BOARDS, genders=GENDERS,
                today=date.today().isoformat())

    if request.method == "GET":
        return render_template("register.html", form={}, **page)

    form = request.form
    errors = []

    full_name = form.get("full_name", "").strip()
    email = form.get("email", "").strip().lower()
    password = form.get("password", "")
    confirm = form.get("confirm_password", "")
    department = form.get("department", "")
    board = form.get("twelfth_board", "")
    gender = form.get("gender", "")
    phone = form.get("phone", "").strip()

    if not full_name or len(full_name) > 100:
        errors.append("Please enter your full name (up to 100 characters).")
    if not EMAIL_PATTERN.match(email) or len(email) > 120:
        errors.append("Please enter a valid email address.")
    elif User.query.filter_by(email=email).first():
        errors.append("An account with this email already exists. Please log in.")
    if len(password) < 8 or len(password) > 128:
        errors.append("Password must be 8 to 128 characters long.")
    elif password != confirm:
        errors.append("The two passwords do not match.")
    if department not in branches:
        errors.append("Please choose your department.")
    if form.get("year_of_study") not in ("1", "2", "3", "4"):
        errors.append("Please choose your year of study.")
    if board not in BOARDS:
        errors.append("Please choose your 12th board.")
    if gender and gender not in GENDERS:
        errors.append("Please choose a gender from the list, or leave it empty.")
    if phone and not re.fullmatch(r"\+?\d{10,15}", phone.replace(" ", "")):
        errors.append("Phone number must have 10 to 15 digits.")

    tenth = parse_percent(form.get("tenth_percent"), "10th percentage", errors)
    twelfth = parse_percent(form.get("twelfth_percent"), "12th percentage", errors)
    birth_date = parse_date(form.get("date_of_birth", ""), "Date of birth", errors)

    if errors:
        for message in errors:
            flash(message, "danger")
        return render_template("register.html", form=form, **page)

    user = User(full_name=full_name, email=email, department=department,
                year_of_study=int(form["year_of_study"]), twelfth_board=board,
                gender=gender or None, phone=phone or None, date_of_birth=birth_date,
                tenth_percent=tenth, twelfth_percent=twelfth)
    user.set_password(password)
    db.session.add(user)
    try:
        db.session.commit()
    except IntegrityError:                 # two people registered the same email at once
        db.session.rollback()
        flash("An account with this email already exists. Please log in.", "danger")
        return render_template("register.html", form=form, **page)

    session.clear()
    session["user_id"] = user.id           # the student is now logged in
    flash("Welcome to ElevateU AI! Your account is ready. Now take the assessment.", "success")
    return redirect(url_for("assessment"))


@app.route("/login", methods=["GET", "POST"])
def login():
    if g.user:
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        user = User.query.filter_by(email=email).first()
        if user is None or not user.check_password(password):
            flash("Invalid email or password.", "danger")
            return render_template("login.html", email=email)
        session.clear()                    # start a fresh session for the logged-in student
        session["user_id"] = user.id
        flash(f"Welcome back, {user.first_name}!", "success")
        return redirect(safe_next(request.args.get("next")) or url_for("dashboard"))

    return render_template("login.html", email="")


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    flash("You have been logged out.", "info")
    return redirect(url_for("home"))


def usable_assessment(user):
    """The student's latest assessment, if it can be analysed. Assessments saved before
    the 'key' field existed, or for an unknown department, cannot be analysed."""
    latest = user.latest_assessment
    if latest and has_keys(latest.result) and user.department in load_questions()["branches"]:
        return latest
    return None


@app.route("/dashboard")
@login_required
def dashboard():
    bank = load_questions()
    department_name = bank["branches"].get(g.user.department, {}).get("name", g.user.department)
    latest = g.user.latest_assessment
    analysis = None
    if usable_assessment(g.user):
        analysis = analyse(latest.result, g.user.department, bank["labels"],
                           request.args.get("career"))
    return render_template("dashboard.html", latest=latest, analysis=analysis,
                           department_name=department_name)


@app.route("/api/assessment-data")
@login_required
def assessment_data():
    """JSON for the charts. The dashboard page asks for it with JavaScript fetch()."""
    latest = usable_assessment(g.user)
    if latest is None:
        return jsonify({"error": "No assessment to show yet."}), 404
    return jsonify(chart_data(latest.result))


@app.route("/assessment", methods=["GET", "POST"])
@login_required
def assessment():
    bank = load_questions()
    branch_key = g.user.department
    if branch_key not in bank["branches"]:
        flash("Your department is not supported yet.", "warning")
        return redirect(url_for("dashboard"))
    questions = questions_for_branch(bank, branch_key)

    if request.method == "POST":
        all_ids = [q["id"] for q in questions["aptitude"] + questions["personality"]
                   + questions["interest"]]
        if any(question_id not in request.form for question_id in all_ids):
            flash("Please answer every question before submitting.", "danger")
            return redirect(url_for("assessment"))
        result = score_assessment(questions, request.form)
        db.session.add(AssessmentResult(user_id=g.user.id, department=branch_key, result=result))
        db.session.commit()
        flash("Your assessment has been saved.", "success")
        return redirect(url_for("dashboard"))

    return render_template("assessment.html", questions=questions,
                           branch=bank["branches"][branch_key])


if __name__ == "__main__":
    app.run(debug=True)