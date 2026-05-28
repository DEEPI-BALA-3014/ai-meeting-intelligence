from flask import Flask, request, jsonify, render_template
import whisper
import os
import re
import psycopg2

app = Flask(__name__)

UPLOAD_FOLDER = "uploads"
app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER

if not os.path.exists(UPLOAD_FOLDER):
    os.makedirs(UPLOAD_FOLDER)


def get_db_connection():
    return psycopg2.connect(
        host="localhost",
        database="meeting_ai",
        user="postgres",
        password="3014",
        port="5432"
    )


print("Loading Whisper AI model...")
model = whisper.load_model("base")
print("Whisper model loaded!")


@app.route("/")
def home():
    return render_template("index.html")


def create_summary(transcript):
    sentences = re.split(r"[.\n]+", transcript)
    sentences = [s.strip() for s in sentences if s.strip()]

    if len(sentences) == 0:
        return "No summary available."

    important = []

    for s in sentences:
        if "will" in s.lower() or "should" in s.lower():
            important.append(s)

    if len(important) == 0:
        return "The meeting discussion was recorded and transcribed successfully."

    return " ".join(important[:3])


@app.route("/process-audio", methods=["POST"])
def process_audio():
    try:
        if "audio" not in request.files:
            return jsonify({
                "success": False,
                "error": "No audio file uploaded"
            })

        file = request.files["audio"]

        if file.filename == "":
            return jsonify({
                "success": False,
                "error": "No selected file"
            })

        filepath = os.path.join(app.config["UPLOAD_FOLDER"], file.filename)
        file.save(filepath)

        result = model.transcribe(filepath)
        transcript = result["text"]

        summary = create_summary(transcript)

        sentences = re.split(r"[.\n]+", transcript)
        action_items = []

        for sentence in sentences:
            sentence = sentence.strip()

            if not sentence:
                continue

            pattern = r"(\w+)\s+(will|should)\s+(.+?)\s+(by|before)\s+([\w\s]+)"
            match = re.search(pattern, sentence, re.IGNORECASE)

            if match:
                person = match.group(1)
                task = match.group(3).strip()
                deadline = match.group(5).strip()

                action_items.append(
                    f"Person: {person}\n"
                    f"Task: {task.capitalize()}\n"
                    f"Deadline: {deadline.capitalize()}"
                )

        if not action_items:
            output = "No clear action items found."
        else:
            output = "\n\n".join(action_items)

        conn = get_db_connection()
        cur = conn.cursor()

        cur.execute(
            """
            INSERT INTO meetings
            (filename, transcript, summary, action_items)
            VALUES (%s, %s, %s, %s)
            """,
            (file.filename, transcript, summary, output)
        )

        conn.commit()
        cur.close()
        conn.close()

        return jsonify({
            "success": True,
            "transcript": transcript,
            "summary": summary,
            "action_items": output
        })

    except Exception as e:
        return jsonify({
            "success": False,
            "error": str(e)
        })


@app.route("/history")
def history():
    search = request.args.get("search", "")

    conn = get_db_connection()
    cur = conn.cursor()

    if search:
        cur.execute(
            """
            SELECT id, filename, summary, created_at
            FROM meetings
            WHERE filename ILIKE %s
               OR transcript ILIKE %s
               OR summary ILIKE %s
               OR action_items ILIKE %s
            ORDER BY created_at DESC
            """,
            (f"%{search}%", f"%{search}%", f"%{search}%", f"%{search}%")
        )
    else:
        cur.execute(
            """
            SELECT id, filename, summary, created_at
            FROM meetings
            ORDER BY created_at DESC
            """
        )

    meetings = cur.fetchall()

    cur.close()
    conn.close()

    return render_template(
        "history.html",
        meetings=meetings,
        search=search
    )


@app.route("/meeting/<int:meeting_id>")
def meeting_details(meeting_id):
    conn = get_db_connection()
    cur = conn.cursor()

    cur.execute(
        """
        SELECT filename, transcript, summary, action_items, created_at
        FROM meetings
        WHERE id = %s
        """,
        (meeting_id,)
    )

    meeting = cur.fetchone()

    cur.close()
    conn.close()

    return render_template("details.html", meeting=meeting)


if __name__ == "__main__":
    app.run(debug=True)