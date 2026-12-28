from datetime import datetime, timezone

from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import check_password_hash, generate_password_hash

db = SQLAlchemy()


def utc_now():
    return datetime.now(timezone.utc)


class User(db.Model):
    """One row per registered student."""
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)

    # Account
    full_name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)

    # Biodata
    date_of_birth = db.Column(db.Date)
    gender = db.Column(db.String(20))
    phone = db.Column(db.String(20))

    # Academic background
    tenth_percent = db.Column(db.Float)
    twelfth_percent = db.Column(db.Float)
    twelfth_board = db.Column(db.String(30))
    department = db.Column(db.String(20), nullable=False)      # a key such as "ece"
    year_of_study = db.Column(db.Integer, nullable=False, default=1)

    created_at = db.Column(db.DateTime, default=utc_now)

    # All assessment attempts of this student, newest first
    assessments = db.relationship("AssessmentResult", backref="user",
                                  order_by="AssessmentResult.id.desc()")

    def set_password(self, password):
        """Store a salted hash, never the password itself."""
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    @property
    def first_name(self):
        return self.full_name.split()[0]

    @property
    def latest_assessment(self):
        return self.assessments[0] if self.assessments else None


class AssessmentResult(db.Model):
    """One row per assessment attempt. The scores are kept as JSON."""
    __tablename__ = "assessment_results"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    department = db.Column(db.String(20), nullable=False)      # department when it was taken
    taken_at = db.Column(db.DateTime, default=utc_now)
    result = db.Column(db.JSON, nullable=False)