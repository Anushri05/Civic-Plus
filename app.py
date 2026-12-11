
import os
import re
import math
import sqlite3
from datetime import datetime
from functools import wraps
from difflib import SequenceMatcher

import joblib
from flask import Flask, render_template, request, jsonify, session, g
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline


# =====================================================
# CONFIGURATION
# =====================================================

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
DATABASE = os.path.join(BASE_DIR, "civic_plus.db")
UPLOAD_FOLDER = os.path.join(BASE_DIR, "static", "uploads")
AI_MODEL_PATH = os.path.join(BASE_DIR, "civic_ai_model.joblib")

os.makedirs(UPLOAD_FOLDER, exist_ok=True)

app = Flask(__name__)
app.secret_key = os.environ.get(
    "SECRET_KEY", "change-this-secret-before-deployment"
)

app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER
app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024

ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "webp"}

CATEGORIES = [
    "Pothole",
    "Garbage",
    "Drainage",
    "Streetlight",
    "Water Supply",
    "Road Damage",
    "Other"
]

STATUSES = [
    "Submitted",
    "Verified",
    "Assigned",
    "In Progress",
    "Resolved",
    "Rejected"
]


# =====================================================
# AI TRAINING DATA
# =====================================================

TRAINING_DATA = {
    "Pothole": [
        "There is a large pothole on the road",
        "A deep hole has formed near the bus stop",
        "Vehicles are struggling because of road holes",
        "The road has dangerous potholes",
        "There is a broken patch on the road surface",
        "A crater has formed in the street",
        "The road is damaged with several holes",
        "There are many potholes near our school",
        "A hole in the road is causing accidents",
        "The road surface has a dangerous hole"
    ],

    "Garbage": [
        "Garbage is dumped on the roadside",
        "Waste has not been collected",
        "The dustbin is overflowing",
        "There is a bad smell from accumulated rubbish",
        "Plastic waste is scattered everywhere",
        "The garbage truck has not visited our area",
        "A pile of trash is lying near my house",
        "Garbage is scattered near the market",
        "The public bin is full of waste",
        "Uncollected rubbish is creating a problem"
    ],

    "Drainage": [
        "Drain water is overflowing onto the street",
        "The sewage pipe is blocked",
        "Dirty water is stagnating near the house",
        "The drainage system is clogged",
        "Wastewater is flowing on the road",
        "The storm water drain is blocked",
        "There is waterlogging after rain",
        "The roadside drain is overflowing",
        "Sewage water is coming out of the drain",
        "The drainage channel is full of dirty water"
    ],

    "Streetlight": [
        "Street lights are not working",
        "The road is dark because the lamp is broken",
        "The streetlight has stopped working",
        "There is no lighting on this road at night",
        "The electric street lamp is damaged",
        "Several street lights are switched off",
        "The public road has poor lighting",
        "Street lamps are not turning on",
        "The streetlight near my house is broken",
        "There is no street lighting in our area"
    ],

    "Water Supply": [
        "There is no water supply in our area",
        "The water pipe is leaking",
        "Tap water is not coming",
        "Our neighbourhood has had no drinking water",
        "The public water connection is damaged",
        "Water is being wasted due to a broken pipe",
        "The municipal water supply is interrupted",
        "No water is coming from the public tap",
        "There is a water shortage in our street",
        "The drinking water pipeline is leaking"
    ],

    "Road Damage": [
        "The road surface is cracked and damaged",
        "The asphalt has broken apart",
        "The road is deteriorating badly",
        "The street surface is uneven and broken",
        "The road has severe cracks",
        "Road construction has left the surface damaged",
        "The pavement is crumbling",
        "The road is badly damaged",
        "The street surface has cracks",
        "The road pavement is broken"
    ],

    "Other": [
        "A public park bench is broken",
        "There is a fallen tree blocking the footpath",
        "A public property has been damaged",
        "The footpath is obstructed",
        "A public signboard is broken",
        "There is an issue with a community facility",
        "A damaged public facility needs attention",
        "A public toilet is not maintained",
        "A tree branch is blocking the walkway",
        "A public playground facility is broken"
    ]
}


# =====================================================
# DATABASE
# =====================================================

def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DATABASE)
        g.db.row_factory = sqlite3.Row
    return g.db


@app.teardown_appcontext
def close_db(exception=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    db = sqlite3.connect(DATABASE)

    db.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'citizen',
            created_at TEXT NOT NULL
        )
    """)

    db.execute("""
        CREATE TABLE IF NOT EXISTS reports (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            title TEXT NOT NULL,
            description TEXT NOT NULL,
            category TEXT NOT NULL,
            latitude REAL,
            longitude REAL,
            manual_location TEXT,
            image TEXT,
            status TEXT NOT NULL DEFAULT 'Submitted',
            duplicate_of INTEGER,
            created_at TEXT NOT NULL,
            FOREIGN KEY(user_id) REFERENCES users(id)
        )
    """)

    # Migrate databases created by earlier versions.
    columns = {
        row[1]
        for row in db.execute("PRAGMA table_info(reports)").fetchall()
    }

    if "manual_location" not in columns:
        db.execute(
            "ALTER TABLE reports ADD COLUMN manual_location TEXT"
        )

    if "duplicate_of" not in columns:
        db.execute(
            "ALTER TABLE reports ADD COLUMN duplicate_of INTEGER"
        )

    # Create the default admin account if it does not exist.
    admin = db.execute(
        "SELECT id FROM users WHERE email = ?",
        ("admin@civicplus.in",)
    ).fetchone()

    if not admin:
        db.execute("""
            INSERT INTO users
            (name, email, password, role, created_at)
            VALUES (?, ?, ?, ?, ?)
        """, (
            "Civic Plus Admin",
            "admin@civicplus.in",
            generate_password_hash("Admin@123"),
            "admin",
            datetime.now().isoformat(timespec="seconds")
        ))

    db.commit()
    db.close()


# =====================================================
# AI MODEL
# =====================================================

def train_ai_model():
    texts = []
    labels = []

    for category, examples in TRAINING_DATA.items():
        for example in examples:
            texts.append(example)
            labels.append(category)

    model = Pipeline([
        (
            "tfidf",
            TfidfVectorizer(
                lowercase=True,
                ngram_range=(1, 2),
                sublinear_tf=True
            )
        ),
        (
            "classifier",
            LogisticRegression(
                max_iter=1000,
                class_weight="balanced"
            )
        )
    ])

    model.fit(texts, labels)

    joblib.dump(model, AI_MODEL_PATH)

    return model


def load_ai_model():
    if os.path.exists(AI_MODEL_PATH):
        try:
            return joblib.load(AI_MODEL_PATH)
        except Exception:
            return train_ai_model()

    return train_ai_model()


ai_model = None


def classify_issue(text):
    global ai_model

    if ai_model is None:
        ai_model = load_ai_model()

    probabilities = ai_model.predict_proba([text])[0]
    classes = ai_model.classes_

    best_index = probabilities.argmax()

    return {
        "category": str(classes[best_index]),
        "confidence": round(float(probabilities[best_index]) * 100, 2)
    }


# =====================================================
# AUTHENTICATION
# =====================================================

def current_user():
    user_id = session.get("user_id")

    if not user_id:
        return None

    return get_db().execute(
        """
        SELECT id, name, email, role
        FROM users
        WHERE id = ?
        """,
        (user_id,)
    ).fetchone()


def login_required(function):
    @wraps(function)
    def wrapper(*args, **kwargs):
        if not current_user():
            return jsonify({"error": "Please log in first."}), 401

        return function(*args, **kwargs)

    return wrapper


def admin_required(function):
    @wraps(function)
    def wrapper(*args, **kwargs):
        user = current_user()

        if not user:
            return jsonify({"error": "Please log in first."}), 401

        if user["role"] != "admin":
            return jsonify({"error": "Admin access only."}), 403

        return function(*args, **kwargs)

    return wrapper


# =====================================================
# IMAGE UPLOAD
# =====================================================

def allowed_file(filename):
    return (
        "." in filename
        and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS
    )


# =====================================================
# DISTANCE AND DUPLICATE DETECTION
# =====================================================

def distance_meters(lat1, lon1, lat2, lon2):
    if None in (lat1, lon1, lat2, lon2):
        return None

    radius = 6371000

    p1 = math.radians(lat1)
    p2 = math.radians(lat2)

    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)

    a = (
        math.sin(dp / 2) ** 2
        + math.cos(p1) * math.cos(p2)
        * math.sin(dl / 2) ** 2
    )

    return radius * 2 * math.atan2(
        math.sqrt(a),
        math.sqrt(1 - a)
    )


def normalize_text(text):
    text = (text or "").lower()
    return " ".join(re.findall(r"[a-z0-9]+", text))


def text_similarity(text1, text2):
    text1 = normalize_text(text1)
    text2 = normalize_text(text2)

    if not text1 or not text2:
        return 0

    words1 = set(text1.split())
    words2 = set(text2.split())

    jaccard = len(words1 & words2) / len(words1 | words2)

    sequence_score = SequenceMatcher(
        None, text1, text2
    ).ratio()

    return max(jaccard, sequence_score)


def find_duplicate(
    category,
    title,
    description,
    latitude,
    longitude,
    manual_location=None
):
    reports = get_db().execute("""
        SELECT id, title, description,
               latitude, longitude, manual_location
        FROM reports
        WHERE category = ?
          AND duplicate_of IS NULL
          AND status != 'Rejected'
        ORDER BY id DESC
        LIMIT 500
    """, (category,)).fetchall()

    new_text = title + " " + description

    for report in reports:

        # CHECK LOCATION SIMILARITY

        location_match = False

        if (
            latitude is not None
            and longitude is not None
            and report["latitude"] is not None
            and report["longitude"] is not None
        ):
            distance = distance_meters(
                latitude,
                longitude,
                report["latitude"],
                report["longitude"]
            )

            location_match = distance <= 250

        elif manual_location and report["manual_location"]:

            loc1 = normalize_text(manual_location)
            loc2 = normalize_text(report["manual_location"])

            location_score = SequenceMatcher(
                None, loc1, loc2
            ).ratio()

            location_match = location_score >= 0.70

        if not location_match:
            continue

        # CHECK DESCRIPTION SIMILARITY

        old_text = (
            report["title"] + " " +
            report["description"]
        )

        similarity = text_similarity(
            new_text,
            old_text
        )

        if similarity >= 0.30:
            return report["id"]

    return None


# =====================================================
# TRUST SCORE
# =====================================================

def trust_score(user_id):
    reports = get_db().execute(
        """
        SELECT status, duplicate_of
        FROM reports
        WHERE user_id = ?
        """,
        (user_id,)
    ).fetchall()

    score = 50

    for report in reports:
        if report["duplicate_of"] is not None:
            continue

        if report["status"] in (
            "Verified", "Assigned", "In Progress", "Resolved"
        ):
            score += 5

        elif report["status"] == "Rejected":
            score -= 10

    return max(0, min(100, score))


# =====================================================
# REPORT SERIALIZATION
# =====================================================

def report_dict(report):
    return {
        "id": report["id"],
        "user_id": report["user_id"],
        "citizen_name": report["citizen_name"],
        "title": report["title"],
        "description": report["description"],
        "category": report["category"],
        "latitude": report["latitude"],
        "longitude": report["longitude"],
        "manual_location": report["manual_location"],
        "image": report["image"],
        "status": report["status"],
        "duplicate_of": report["duplicate_of"],
        "created_at": report["created_at"]
    }


# =====================================================
# HOME PAGE
# =====================================================

@app.route("/")
def home():
    return render_template("index.html")


# =====================================================
# STATISTICS
# =====================================================

@app.route("/api/stats")
def stats():
    db = get_db()

    total = db.execute("""
        SELECT COUNT(*) FROM reports
        WHERE duplicate_of IS NULL
    """).fetchone()[0]

    resolved = db.execute("""
        SELECT COUNT(*) FROM reports
        WHERE status = 'Resolved'
          AND duplicate_of IS NULL
    """).fetchone()[0]

    progress = db.execute("""
        SELECT COUNT(*) FROM reports
        WHERE status IN ('Verified', 'Assigned', 'In Progress')
          AND duplicate_of IS NULL
    """).fetchone()[0]

    return jsonify({
        "total": total,
        "resolved": resolved,
        "progress": progress
    })


# =====================================================
# CITIZEN REGISTRATION
# =====================================================

@app.route("/api/register", methods=["POST"])
def register():
    data = request.get_json(silent=True) or {}

    name = data.get("name", "").strip()
    email = data.get("email", "").strip().lower()
    password = data.get("password", "")

    if not name or not email or len(password) < 8:
        return jsonify({
            "error": "Enter your name, email and a password of at least 8 characters."
        }), 400

    try:
        db = get_db()

        cursor = db.execute("""
            INSERT INTO users
            (name, email, password, role, created_at)
            VALUES (?, ?, ?, 'citizen', ?)
        """, (
            name,
            email,
            generate_password_hash(password),
            datetime.now().isoformat(timespec="seconds")
        ))

        db.commit()

        session["user_id"] = cursor.lastrowid

        return jsonify({
            "message": "Account created successfully."
        })

    except sqlite3.IntegrityError:
        return jsonify({
            "error": "An account with this email already exists."
        }), 409


# =====================================================
# LOGIN
# =====================================================

@app.route("/api/login", methods=["POST"])
def login():
    data = request.get_json(silent=True) or {}

    email = data.get("email", "").strip().lower()
    password = data.get("password", "")

    user = get_db().execute(
        "SELECT * FROM users WHERE email = ?",
        (email,)
    ).fetchone()

    if not user or not check_password_hash(user["password"], password):
        return jsonify({
            "error": "Incorrect email or password."
        }), 401

    session["user_id"] = user["id"]

    return jsonify({
        "message": "Login successful."
    })


# =====================================================
# LOGOUT
# =====================================================

@app.route("/api/logout", methods=["POST"])
def logout():
    session.clear()

    return jsonify({
        "message": "Logged out successfully."
    })


# =====================================================
# CURRENT USER
# =====================================================

@app.route("/api/me")
def me():
    user = current_user()

    if not user:
        return jsonify({"user": None})

    return jsonify({
        "user": dict(user),
        "trust_score": (
            trust_score(user["id"])
            if user["role"] == "citizen"
            else None
        )
    })


# =====================================================
# AI CLASSIFICATION API
# =====================================================

@app.route("/api/classify", methods=["POST"])
def classify_api():
    data = request.get_json(silent=True) or {}

    title = data.get("title", "").strip()
    description = data.get("description", "").strip()

    text = (title + " " + description).strip()

    if len(text) < 5:
        return jsonify({
            "error": "Please enter more details about the issue."
        }), 400

    try:
        result = classify_issue(text)

        return jsonify({
            "category": result["category"],
            "confidence": result["confidence"],
            "message": "AI classification completed."
        })

    except Exception:
        app.logger.exception("AI classification failed")

        return jsonify({
            "error": "AI classification could not be completed."
        }), 500


# =====================================================
# REPORTS: GET AND POST
# =====================================================

@app.route("/api/reports", methods=["GET", "POST"])
@login_required
def reports():
    user = current_user()
    db = get_db()

    # GET REPORTS
    if request.method == "GET":

        if user["role"] == "admin":
            rows = db.execute("""
                SELECT reports.*, users.name AS citizen_name
                FROM reports
                JOIN users ON users.id = reports.user_id
                ORDER BY reports.id DESC
            """).fetchall()

        else:
            rows = db.execute("""
                SELECT reports.*, users.name AS citizen_name
                FROM reports
                JOIN users ON users.id = reports.user_id
                WHERE reports.user_id = ?
                ORDER BY reports.id DESC
            """, (user["id"],)).fetchall()

        return jsonify({
            "reports": [report_dict(row) for row in rows],
            "trust_score": (
                trust_score(user["id"])
                if user["role"] == "citizen"
                else None
            )
        })

    # POST NEW REPORT
    title = request.form.get("title", "").strip()
    description = request.form.get("description", "").strip()
    category = request.form.get("category", "Auto detect").strip()

    if not title or not description:
        return jsonify({
            "error": "Please enter an issue title and description."
        }), 400

    if len(title) > 120 or len(description) > 5000:
        return jsonify({
            "error": "Title or description is too long."
        }), 400

    if category == "Auto detect":
        ai_result = classify_issue(title + " " + description)
        category = ai_result["category"]

    if category not in CATEGORIES:
        return jsonify({
            "error": "Please select a valid issue category."
    }), 400

    try:
        latitude_value = request.form.get("latitude", "").strip()
        longitude_value = request.form.get("longitude", "").strip()

        latitude = float(latitude_value) if latitude_value else None
        longitude = float(longitude_value) if longitude_value else None

        if latitude is not None and not -90 <= latitude <= 90:
            raise ValueError

        if longitude is not None and not -180 <= longitude <= 180:
            raise ValueError

        if (latitude is None) != (longitude is None):
            raise ValueError

    except ValueError:
        return jsonify({
            "error": "Invalid GPS coordinates."
        }), 400

    manual_location = request.form.get(
        "manual_location", ""
    ).strip()

    location_mode = request.form.get("location_mode", "").strip()

    if len(manual_location) > 250:
        return jsonify({
            "error": "Location must be under 250 characters."
        }), 400

    if location_mode == "manual":
        if not manual_location:
            return jsonify({
                "error": "Please enter the issue location."
            }), 400

        latitude = None
        longitude = None

    elif location_mode == "gps":
        if latitude is None or longitude is None:
            return jsonify({
                "error": "Please capture your GPS location."
            }), 400

        manual_location = ""

    else:
        return jsonify({
            "error": "Please select GPS or manual location."
        }), 400

    # IMAGE UPLOAD
    image_path = None
    uploaded = request.files.get("image")

    if uploaded and uploaded.filename:
        if not allowed_file(uploaded.filename):
            return jsonify({
                "error": "Only PNG, JPG, JPEG and WEBP images are allowed."
            }), 400

        safe_name = secure_filename(uploaded.filename)

        unique_name = (
            f"{user['id']}_"
            f"{datetime.now().strftime('%Y%m%d%H%M%S%f')}_"
            f"{safe_name}"
        )

        uploaded.save(
            os.path.join(UPLOAD_FOLDER, unique_name)
        )

        image_path = f"/static/uploads/{unique_name}"

    # DUPLICATE DETECTION
    duplicate_id = find_duplicate(
    category,
    title,
    description,
    latitude,
    longitude,
    manual_location
)

    cursor = db.execute("""
        INSERT INTO reports (
            user_id,
            title,
            description,
            category,
            latitude,
            longitude,
            manual_location,
            image,
            status,
            duplicate_of,
            created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'Submitted', ?, ?)
    """, (
        user["id"],
        title,
        description,
        category,
        latitude,
        longitude,
        manual_location if location_mode == "manual" else None,
        image_path,
        duplicate_id,
        datetime.now().isoformat(timespec="seconds")
    ))

    db.commit()

    if duplicate_id:
            message = (
            f"Complaint saved successfully and marked as a duplicate "
            f"of complaint #{duplicate_id}."
            )
    else:
        message = "Complaint submitted successfully."

    return jsonify({
        "message": message,
        "report_id": cursor.lastrowid,
        "category": category,
        "duplicate_of": duplicate_id
    }), 201


# =====================================================
# ADMIN UPDATE REPORT STATUS
# =====================================================

@app.route("/api/admin/reports/<int:report_id>", methods=["PATCH"])
@admin_required
def update_report(report_id):
    data = request.get_json(silent=True) or {}

    status = data.get("status", "")

    if status not in STATUSES:
        return jsonify({
            "error": "Invalid report status."
        }), 400

    db = get_db()

    cursor = db.execute(
        "UPDATE reports SET status = ? WHERE id = ?",
        (status, report_id)
    )

    db.commit()

    if cursor.rowcount == 0:
        return jsonify({
            "error": "Report not found."
        }), 404

    return jsonify({
        "message": "Report status updated successfully."
    })

# =====================================================
# ADMIN DELETE REPORT
# =====================================================

@app.route("/api/admin/reports/<int:report_id>", methods=["DELETE"])
@admin_required
def delete_report(report_id):
    db = get_db()

    report = db.execute(
        "SELECT image FROM reports WHERE id = ?",
        (report_id,)
    ).fetchone()

    if not report:
        return jsonify({"error": "Report not found."}), 404

    # Remove references from reports marked as duplicates of this report.
    db.execute(
        "UPDATE reports SET duplicate_of = NULL WHERE duplicate_of = ?",
        (report_id,)
    )

    db.execute(
        "DELETE FROM reports WHERE id = ?",
        (report_id,)
    )

    db.commit()

    # Delete the uploaded image only if it is inside the uploads folder.
    if report["image"]:
        image_path = os.path.abspath(
            os.path.join(BASE_DIR, report["image"].lstrip("/\\"))
        )
        upload_folder = os.path.abspath(UPLOAD_FOLDER)

        try:
            is_inside_uploads = (
                os.path.commonpath([image_path, upload_folder])
                == upload_folder
            )
        except ValueError:
            is_inside_uploads = False

        if is_inside_uploads and os.path.isfile(image_path):
            os.remove(image_path)

    return jsonify({
        "message": "Report deleted successfully."
    })

# =====================================================
# FILE TOO LARGE ERROR
# =====================================================

@app.errorhandler(413)
def file_too_large(error):
    return jsonify({
        "error": "Image is too large. Maximum size is 5 MB."
    }), 413


# =====================================================
# RUN APPLICATION
# =====================================================

if __name__ == "__main__":
    init_db()
    app.run(debug=True)
