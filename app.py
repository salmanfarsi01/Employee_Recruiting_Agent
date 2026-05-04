import os
import json
import smtplib
import logging
import traceback
from datetime import datetime
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
import httpx
import pdfplumber
from flask import Flask, request, jsonify
from groq import Groq
import gspread
from google.oauth2.service_account import Credentials
from slack_sdk import WebClient
from dotenv import load_dotenv

print("App starting...")
load_dotenv()

app = Flask(__name__)
logging.basicConfig(level=logging.INFO)

groq_client  = Groq(api_key=os.getenv("GROQ_API_KEY"))
slack_client = WebClient(token=os.getenv("SLACK_BOT_TOKEN"))
print("Clients initialized.")


# ══════════════════════════════════════════════════════════════════════════════
# JOB DESCRIPTIONS
# ══════════════════════════════════════════════════════════════════════════════
# The key (e.g. "Software Engineer") must exactly match what candidates
# select in your Tally "role" field (case-insensitive match is also tried).

JOB_DESCRIPTIONS = {

    "Software Engineer": {
        "title":      "Software Engineer",
        "department": "Engineering",
        "location":   "London, UK (Hybrid)",
        "salary":     "£60,000 – £80,000",
        "summary": """
            We are looking for a Software Engineer to join our product team.
            You will build and maintain scalable backend services and collaborate
            closely with product and design to ship features our users love.
        """,
        "must_have": [
            "Minimum 3 years of professional software engineering experience",
            "Strong Python or JavaScript/TypeScript skills",
            "Experience building and consuming REST APIs",
            "Comfortable working in an agile/scrum team",
            "Good written communication — we are partially remote",
        ],
        "nice_to_have": [
            "Experience with React or another modern frontend framework",
            "Familiarity with AWS, GCP, or Azure",
            "Experience with Docker or Kubernetes",
            "Open source contributions",
        ],
        "red_flag_criteria": [
            "Less than 2 years of experience",
            "Only academic projects — no real-world professional experience",
            "Vague pitch with no specific technologies or achievements mentioned",
            "No mention of teamwork or collaboration",
        ],
        "scoring_guide": """
            Score 9-10: Meets ALL must-have requirements, has 2+ nice-to-haves,
                        pitch is specific and shows clear impact in past roles.
            Score 7-8:  Meets most must-haves, pitch is solid and credible.
            Score 5-6:  Meets some must-haves but gaps exist, or pitch is vague.
            Score 3-4:  Missing key requirements, limited relevant experience.
            Score 1-2:  Completely wrong background for this role.
        """,
    },

    "Marketing Manager": {
        "title":      "Marketing Manager",
        "department": "Marketing",
        "location":   "Remote (UK-based)",
        "salary":     "£45,000 – £60,000",
        "summary": """
            We need a data-driven Marketing Manager to own our growth channels.
            You will run paid campaigns, manage SEO strategy, and report directly
            to the CMO. This is a hands-on role — you will be doing, not just managing.
        """,
        "must_have": [
            "Minimum 3 years in a B2B or SaaS marketing role",
            "Proven experience running Google Ads or Meta Ads campaigns",
            "Strong analytical skills — comfortable with Google Analytics",
            "Experience owning a marketing budget",
            "Excellent written English for copywriting and campaigns",
        ],
        "nice_to_have": [
            "Experience with HubSpot, Marketo, or similar CRM/marketing tools",
            "SEO and content marketing background",
            "Experience in a startup or scale-up environment",
        ],
        "red_flag_criteria": [
            "Only B2C experience when we need B2B",
            "No mention of measurable results or campaign performance",
            "Vague claims like 'grew the brand' with no numbers",
            "No paid advertising experience",
        ],
        "scoring_guide": """
            Score 9-10: Strong B2B/SaaS background, has run paid campaigns,
                        gives specific metrics in their pitch.
            Score 7-8:  Solid marketing background, most must-haves met.
            Score 5-6:  Some relevant experience but gaps in paid ads or analytics.
            Score 3-4:  Mostly B2C or junior experience, missing key requirements.
            Score 1-2:  Not a marketing background at all.
        """,
    },

    "Sales Development Representative": {
        "title":      "Sales Development Representative (SDR)",
        "department": "Sales",
        "location":   "London, UK (Office-based)",
        "salary":     "£30,000 base + £15,000 OTE",
        "summary": """
            We are hiring ambitious SDRs to join our growing sales team.
            You will prospect, cold call, and book demos for Account Executives.
            Hunger and drive matter more than years of experience.
        """,
        "must_have": [
            "Clear and confident communication skills",
            "Resilient and target-driven mindset",
            "Comfortable with outbound prospecting",
            "Based in or able to commute to London",
            "At least 1 year in a sales or customer-facing role",
        ],
        "nice_to_have": [
            "Experience with Salesforce, HubSpot, or a CRM tool",
            "Prior SDR or BDR experience",
            "Knowledge of SaaS or tech sales",
        ],
        "red_flag_criteria": [
            "No sales or customer-facing experience at all",
            "Pitch does not mention motivation or targets",
            "Located outside London with no mention of relocation",
        ],
        "scoring_guide": """
            Score 9-10: Sales background, high energy pitch, mentions quotas hit.
            Score 7-8:  Customer-facing experience, confident pitch, coachable tone.
            Score 5-6:  Limited sales but strong communication skills.
            Score 3-4:  Wrong background, pitch is flat or generic.
            Score 1-2:  No relevant experience whatsoever.
        """,
    },

    # ADD MORE ROLES HERE following the same pattern
}

DEFAULT_JOB_DESCRIPTION = {
    "title":             "General Application",
    "must_have":         ["Relevant professional experience", "Strong communication skills"],
    "nice_to_have":      [],
    "red_flag_criteria": ["No relevant experience", "Vague or generic pitch"],
    "scoring_guide":     """
        Score 7-10: Clear experience, specific pitch, strong communicator.
        Score 4-6:  Some relevant background but gaps or vague pitch.
        Score 1-3:  No relevant experience or very poor communication.
    """,
}


def get_job_description(role: str) -> dict:
    if role in JOB_DESCRIPTIONS:
        return JOB_DESCRIPTIONS[role]
    role_lower = role.lower().strip()
    for key, desc in JOB_DESCRIPTIONS.items():
        if key.lower().strip() == role_lower:
            print(f"Matched role '{role}' to '{key}' (case-insensitive)")
            return desc
    print(f"WARNING: Role '{role}' not found — using default")
    print(f"Available roles: {list(JOB_DESCRIPTIONS.keys())}")
    return DEFAULT_JOB_DESCRIPTION


# ══════════════════════════════════════════════════════════════════════════════
# STEP 1: Parse Tally fields
#
# IMPORTANT: These field names match YOUR actual Tally form:
#   "First Name", "Last Name", "Email address", "Phone number",
#   "Where do you work?", "role", "Experience", "Location", "CV Link", "Pitch"
#
# If you rename any field in Tally, update the matching line below.
# ══════════════════════════════════════════════════════════════════════════════

def parse_fields(payload: dict) -> dict:
    fields_list = payload.get("data", {}).get("fields", [])

    fields = {}
    for f in fields_list:
        label = f.get("label", "")
        value = f.get("value", "")
        if isinstance(value, list):
            value = ", ".join(str(v) for v in value if v)
        fields[label] = value

    # Print ALL fields received so you can see exactly what Tally sends
    print("\n--- TALLY FIELDS RECEIVED ---")
    for label, value in fields.items():
        print(f"  '{label}' = '{str(value)[:80]}'")
    print("-----------------------------\n")

    # Combine First Name + Last Name into one full name
    first_name = fields.get("First Name", "").strip()
    last_name  = fields.get("Last Name", "").strip()
    full_name  = f"{first_name} {last_name}".strip() or "Unknown"

    candidate = {
        # ── Personal details ──────────────────────────────────────────────────
        "name":         full_name,
        "email":        fields.get("Email address", ""),       # your Tally label
        "phone":        fields.get("Phone number", ""),        # your Tally label
        "company":      fields.get("Where do you work?", ""), # your Tally label
        "linkedin":     fields.get("LinkedIn URL", ""),

        # ── Role info ─────────────────────────────────────────────────────────
        "role":         fields.get("role", "General"),         # your Tally label
        "experience":   fields.get("Experience", 0),           # your Tally label
        "location":     fields.get("Location", ""),            # your Tally label

        # ── Application content ───────────────────────────────────────────────
        "cv_link":      fields.get("CV Link", ""),             # your Tally label
        "pitch":        fields.get("Pitch", ""),               # your Tally label

        "submitted_at": datetime.utcnow().isoformat(),
    }

    print(f"Parsed candidate: '{candidate['name']}' for role: '{candidate['role']}'")
    print(f"Email: '{candidate['email']}'")

    # Warn if critical fields are empty — this helps you catch label mismatches
    if not candidate["email"]:
        print("WARNING: Email is empty — check 'Email address' label in Tally matches exactly")
    if not candidate["name"] or candidate["name"] == " ":
        print("WARNING: Name is empty — check 'First Name' and 'Last Name' labels in Tally")
    if not candidate["pitch"]:
        print("WARNING: Pitch is empty — check 'Pitch' label in Tally matches exactly")

    return candidate

def extract_cv_text(cv_link: str) -> str:
    """Download CV PDF and extract all text from it."""
    if not cv_link:
        print("No CV link provided — skipping CV extraction")
        return ""
    try:
        import httpx, pdfplumber, tempfile

        # Convert Google Drive share link to a direct download URL
        if "drive.google.com" in cv_link and "/file/d/" in cv_link:
            file_id = cv_link.split("/file/d/")[1].split("/")[0]
            cv_link = f"https://drive.google.com/uc?export=download&id={file_id}"
            print(f"Google Drive link converted to: {cv_link}")

        print(f"Downloading CV from: {cv_link}")
        response = httpx.get(
            cv_link,
            follow_redirects=True,
            timeout=15,
            headers={"User-Agent": "Mozilla/5.0"}
        )

        if response.status_code != 200:
            print(f"Could not download CV — HTTP {response.status_code}")
            print("Make sure the CV link is public (anyone with the link can view)")
            return ""

        # Save to temp file then extract text with pdfplumber
        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
            tmp.write(response.content)
            tmp_path = tmp.name

        text_parts = []
        with pdfplumber.open(tmp_path) as pdf:
            print(f"CV has {len(pdf.pages)} page(s)")
            for i, page in enumerate(pdf.pages):
                page_text = page.extract_text()
                if page_text:
                    text_parts.append(page_text)
                    print(f"  Page {i+1}: {len(page_text)} characters extracted")

        os.unlink(tmp_path)

        full_text = "\n".join(text_parts)
        print(f"CV extraction complete — {len(full_text)} total characters")

        if not full_text.strip():
            print("WARNING: CV extracted but no text found — may be a scanned image PDF")
            return ""

        return full_text[:4000]  # limit keeps prompt size reasonable

    except Exception as e:
        print(f"CV extraction failed — scoring continues without it: {e}")
        return ""

# ══════════════════════════════════════════════════════════════════════════════
# STEP 2: Score candidate with Groq AI
# ══════════════════════════════════════════════════════════════════════════════

def score_candidate(candidate: dict, cv_text: str = "") -> dict:
    job = get_job_description(candidate["role"])

    must_have_text    = "\n".join(f"  {i+1}. {r}" for i, r in enumerate(job["must_have"]))
    nice_to_have_text = "\n".join(f"  - {r}"       for r in job.get("nice_to_have", []))
    red_flag_text     = "\n".join(f"  - {r}"       for r in job.get("red_flag_criteria", []))

    # Build CV section for the prompt
    cv_section = f"""
FULL CV TEXT (extracted directly from their PDF — use this as primary evidence):
{cv_text}
""" if cv_text else """
CV text could not be extracted — base your score on the pitch and stated experience only.
Mention in your summary that the CV could not be read.
"""

    prompt = f"""You are a senior recruitment specialist screening candidates for a specific role.

════════════════════════════════════════
JOB TITLE: {job['title']}
════════════════════════════════════════

JOB SUMMARY:
{job.get('summary', '').strip()}

MUST-HAVE REQUIREMENTS (score heavily against these):
{must_have_text}

NICE-TO-HAVE (bonus points if present):
{nice_to_have_text}

RED FLAGS (automatically lower the score if any apply):
{red_flag_text}

SCORING GUIDE:
{job.get('scoring_guide', '').strip()}

════════════════════════════════════════
CANDIDATE DETAILS
════════════════════════════════════════

Name:                {candidate['name']}
Current company:     {candidate['company']}
Years of experience: {candidate['experience']}
Current location:    {candidate['location']}
CV link:             {candidate['cv_link']}

CANDIDATE PITCH (their own words):
{candidate['pitch']}

{cv_section}

════════════════════════════════════════
INSTRUCTIONS
════════════════════════════════════════

1. Check EVERY must-have requirement — does the candidate meet it?
2. Check for red flags listed above
3. Is their pitch specific and credible, or vague and generic?
4. Use the scoring guide to assign a final score
5. Be honest — if they are not a good fit, say so clearly

Return ONLY this exact JSON — no extra text, no markdown fences:
{{
  "score": <integer from 1 to 10>,
  "fit": "High" or "Medium" or "Low",
  "summary": "2-3 honest sentences for the recruiter explaining the score",
  "strengths": ["specific strength 1", "specific strength 2"],
  "red_flags": ["specific concern — or empty list if none"],
  "requirements_met": ["requirement met 1", "requirement met 2"],
  "requirements_missing": ["requirement not met — empty list if all met"],
  "next_action": "specific recommended next step"
}}"""

    print(f"Scoring '{candidate['name']}' against job: {job['title']}")

    try:
        response = groq_client.chat.completions.create(
            model="llama-3.3-70b-versatile",
            temperature=0.2,
            max_tokens=800,
            messages=[
                {
                    "role": "system",
                    "content": "You are a senior recruitment specialist. Evaluate candidates strictly and honestly. Return only valid JSON, no markdown, no extra text."
                },
                {"role": "user", "content": prompt}
            ]
        )

        raw   = response.choices[0].message.content.strip()
        clean = raw.replace("```json", "").replace("```", "").strip()
        print(f"Groq response: {raw}")

        result        = json.loads(clean)
        result["score"] = int(result.get("score", 3))

        print(f"Score: {result['score']}/10 — {result['fit']} fit")
        print(f"Requirements met:     {result.get('requirements_met', [])}")
        print(f"Requirements missing: {result.get('requirements_missing', [])}")
        return result

    except json.JSONDecodeError as e:
        print(f"Groq returned invalid JSON: {e}\nRaw: {raw}")
        return {
            "score": 3, "fit": "Low",
            "summary": "AI parse error — manual review required.",
            "strengths": [], "red_flags": ["AI parse error"],
            "requirements_met": [], "requirements_missing": [],
            "next_action": "Manual review required"
        }
    except Exception as e:
        print(f"Groq API error: {e}")
        traceback.print_exc()
        return {
            "score": 3, "fit": "Low",
            "summary": "AI scoring error — please review manually.",
            "strengths": [], "red_flags": [str(e)],
            "requirements_met": [], "requirements_missing": [],
            "next_action": "Manual review required"
        }


# ══════════════════════════════════════════════════════════════════════════════
# STEP 3: Build email
# ══════════════════════════════════════════════════════════════════════════════

def build_email(candidate: dict, result: dict):
    name     = candidate["name"]
    role     = candidate["role"]
    calendly = os.getenv("CALENDLY_LINK", "#")
    score    = int(result["score"])

    if score >= 8:
        subject = f"Great news about your {role} application!"
        body = f"""
<div style="font-family:Arial,sans-serif;max-width:600px;margin:0 auto;padding:20px">
  <p>Hi {name},</p>
  <p>We've reviewed your application for <strong>{role}</strong>
  and we'd love to have a conversation with you!</p>
  <p>Please use the link below to book a time that works for you:</p>
  <p>
    <a href="{calendly}"
       style="background:#4F46E5;color:#fff;padding:12px 24px;
              border-radius:6px;text-decoration:none;display:inline-block;font-weight:bold">
      Book your interview slot
    </a>
  </p>
  <p>Looking forward to speaking with you!</p>
  <p>Best regards,<br><strong>The Recruitment Team</strong></p>
</div>"""

    elif score >= 5:
        subject = f"Your {role} application — update"
        body = f"""
<div style="font-family:Arial,sans-serif;max-width:600px;margin:0 auto;padding:20px">
  <p>Hi {name},</p>
  <p>Thank you for applying for <strong>{role}</strong>.
  We've reviewed your profile and your application is progressing
  to the next stage of our review.</p>
  <p>We'll be in touch within 5–7 business days with a further update.</p>
  <p>Best regards,<br><strong>The Recruitment Team</strong></p>
</div>"""

    else:
        subject = f"Your application for {role}"
        body = f"""
<div style="font-family:Arial,sans-serif;max-width:600px;margin:0 auto;padding:20px">
  <p>Hi {name},</p>
  <p>Thank you for your interest in <strong>{role}</strong>
  and for taking the time to apply.</p>
  <p>After careful consideration, we won't be moving forward with
  your application at this time. We've added your profile to our
  talent pool and will reach out if a suitable opportunity arises.</p>
  <p>We wish you all the best in your job search.</p>
  <p>Warm regards,<br><strong>The Recruitment Team</strong></p>
</div>"""

    return subject, body


# ══════════════════════════════════════════════════════════════════════════════
# STEP 4: Send email
# ══════════════════════════════════════════════════════════════════════════════

def send_email(to: str, subject: str, html_body: str):
    if not to:
        print("ERROR: Email address is empty — cannot send email")
        print("       Check that your Tally 'Email address' field label matches exactly")
        return

    print(f"Sending email to: {to}")
    try:
        msg            = MIMEMultipart("alternative")
        msg["Subject"] = subject
        msg["From"]    = os.getenv("GMAIL_ADDRESS")
        msg["To"]      = to
        msg.attach(MIMEText(html_body, "html"))

        with smtplib.SMTP_SSL("smtp.gmail.com", 465) as server:
            server.login(os.getenv("GMAIL_ADDRESS"), os.getenv("GMAIL_APP_PASSWORD"))
            server.sendmail(os.getenv("GMAIL_ADDRESS"), to, msg.as_string())

        print(f"Email sent successfully to {to}")

    except smtplib.SMTPAuthenticationError:
        print("ERROR: Gmail login failed!")
        print("       You must use a Gmail App Password, not your real Gmail password.")
        print("       Go to: myaccount.google.com -> Security -> App Passwords")
        print("       Generate a password, put it in .env as GMAIL_APP_PASSWORD")
    except Exception as e:
        print(f"ERROR sending email: {e}")
        traceback.print_exc()


# ══════════════════════════════════════════════════════════════════════════════
# STEP 5: Slack notification (score >= 8 only)
# ══════════════════════════════════════════════════════════════════════════════

def notify_slack(candidate: dict, result: dict):
    score = int(result["score"])

    if score < 8:
        print(f"Score {score}/10 — below threshold, no Slack alert sent")
        return

    strengths    = ", ".join(result.get("strengths", []))            or "None listed"
    red_flags    = ", ".join(result.get("red_flags", []))            or "None"
    reqs_met     = ", ".join(result.get("requirements_met", []))     or "Not specified"
    reqs_missing = ", ".join(result.get("requirements_missing", [])) or "None"

    message = (
        f":star: *New HIGH-FIT Candidate* — Score: *{score}/10*\n\n"
        f"*Name:* {candidate['name']}\n"
        f"*Role:* {candidate['role']}\n"
        f"*Company:* {candidate['company']}\n"
        f"*Experience:* {candidate['experience']} years\n"
        f"*Location:* {candidate['location']}\n\n"
        f"*AI Summary:*\n{result.get('summary', '')}\n\n"
        f"*Requirements met:* {reqs_met}\n"
        f"*Requirements missing:* {reqs_missing}\n\n"
        f"*Strengths:* {strengths}\n"
        f"*Red flags:* {red_flags}\n"
        f"*Next action:* {result.get('next_action', '')}\n"
        f"*CV:* {candidate['cv_link']}\n"
        f"_Calendly booking link already sent to candidate._"
    )

    try:
        channel = os.getenv("SLACK_CHANNEL", "#recruitment-alerts")
        print(f"Sending Slack alert to {channel}...")
        slack_client.chat_postMessage(channel=channel, text=message)
        print("Slack alert sent successfully")
    except Exception as e:
        print(f"ERROR sending Slack message: {e}")
        print("Fix: Open the Slack channel -> click name at top -> Integrations -> Add App -> find your bot")
        traceback.print_exc()


# ══════════════════════════════════════════════════════════════════════════════
# STEP 6: Log to Google Sheets
#
# YOUR SHEET COLUMNS (in this exact order):
#   Timestamp | Name | Email | Phone | Role | Experience | Location |
#   Score | Fit | Summary | Strengths | Red Flags | Next Action | CV Link | Status
#
# If you add or rename columns in your sheet, update the row list below.
# ══════════════════════════════════════════════════════════════════════════════

def log_to_sheets(candidate: dict, result: dict):
    print("Logging to Google Sheets...")
    try:
        creds_path = os.getenv("GOOGLE_CREDS_JSON", "credentials.json")

        if not os.path.exists(creds_path):
            print(f"ERROR: '{creds_path}' not found next to app.py")
            print("       Download credentials.json from Google Cloud Console")
            return

        scopes = ["https://www.googleapis.com/auth/spreadsheets"]
        creds  = Credentials.from_service_account_file(creds_path, scopes=scopes)
        gc     = gspread.authorize(creds)
        sheet  = gc.open_by_key(os.getenv("GOOGLE_SHEET_ID")).sheet1

        # ── This row order matches YOUR sheet column headers exactly ──────────
        # Timestamp | Name | Email | Phone | Role | Experience | Location |
        # Score | Fit | Summary | Strengths | Red Flags | Next Action | CV Link | Status
        row = [
            candidate["submitted_at"],                          # Timestamp
            candidate["name"],                                  # Name
            candidate["email"],                                 # Email
            candidate["phone"],                                 # Phone
            candidate["role"],                                  # Role
            str(candidate["experience"]),                       # Experience
            candidate["location"],                              # Location
            str(result["score"]),                               # Score
            result["fit"],                                      # Fit
            result.get("summary", ""),                          # Summary
            ", ".join(result.get("strengths", [])),             # Strengths
            ", ".join(result.get("red_flags", [])),             # Red Flags
            result.get("next_action", ""),                      # Next Action
            candidate["cv_link"],                               # CV Link
            "Email Sent",                                       # Status
        ]

        print(f"Writing row to sheet: {row[:5]}...")  # print first 5 cols as preview
        sheet.append_row(row)
        print("Logged to Google Sheets successfully!")

    except gspread.exceptions.APIError as e:
        print(f"ERROR: Google Sheets API error: {e}")
        if "403" in str(e):
            print("FIX: Your Google Sheet is not shared with the service account.")
            print("     Run this to find the service account email:")
            print("     python -c \"import json; print(json.load(open('credentials.json'))['client_email'])\"")
            print("     Then share your Google Sheet with that email as Editor.")
        elif "404" in str(e):
            print("FIX: GOOGLE_SHEET_ID in .env is wrong.")
            print("     Copy the ID from the URL: docs.google.com/spreadsheets/d/THIS_PART/edit")
    except Exception as e:
        print(f"ERROR logging to Sheets: {e}")
        traceback.print_exc()


# ══════════════════════════════════════════════════════════════════════════════
# ROUTES
# ══════════════════════════════════════════════════════════════════════════════

@app.route("/", methods=["GET"])
def home():
    return jsonify({
        "status": "Recruitment Bot is running",
        "routes": {
            "POST /candidate-intake": "Tally webhook — form submissions go here",
            "GET  /test":             "Full pipeline test with fake candidate",
            "GET  /test-sheets":      "Test Google Sheets connection only",
            "GET  /debug-fields":     "See what fields your last Tally submission sent",
            "GET  /roles":            "List all configured job descriptions",
        }
    })


@app.route("/roles", methods=["GET"])
def list_roles():
    return jsonify({
        "configured_roles": list(JOB_DESCRIPTIONS.keys()),
        "tip": "Your Tally 'role' field options must match one of these exactly (case-insensitive ok)"
    })


@app.route("/test-sheets", methods=["GET"])
def test_sheets():
    """Visit this to test ONLY the Google Sheets connection."""
    service_email = "unknown"
    try:
        creds_path = os.getenv("GOOGLE_CREDS_JSON", "credentials.json")
        with open(creds_path) as f:
            service_email = json.load(f).get("client_email", "not found")

        scopes = ["https://www.googleapis.com/auth/spreadsheets"]
        creds  = Credentials.from_service_account_file(creds_path, scopes=scopes)
        gc     = gspread.authorize(creds)
        sheet  = gc.open_by_key(os.getenv("GOOGLE_SHEET_ID")).sheet1

        # Write a test row matching your exact column structure
        sheet.append_row([
            datetime.utcnow().isoformat(),  # Timestamp
            "SHEETS TEST",                  # Name
            "test@test.com",                # Email
            "+44 000 0000",                 # Phone
            "Software Engineer",            # Role
            "3",                            # Experience
            "London",                       # Location
            "8",                            # Score
            "High",                         # Fit
            "This is a test row",           # Summary
            "Test strength",                # Strengths
            "None",                         # Red Flags
            "Delete this test row",         # Next Action
            "https://example.com/cv",       # CV Link
            "Test",                         # Status
        ])

        return jsonify({
            "status":          "SUCCESS — test row written!",
            "service_account": service_email,
            "next":            "Check your Google Sheet — you should see a SHEETS TEST row at the bottom"
        })

    except Exception as e:
        return jsonify({
            "error":           str(e),
            "service_account": service_email,
            "fix":             f"Share your Google Sheet with '{service_email}' as Editor, then try again"
        }), 500


# Store last payload for debugging
last_payload = {}

@app.route("/debug-fields", methods=["GET"])
def debug_fields():
    """Shows you the raw fields from the last Tally submission."""
    if not last_payload:
        return jsonify({
            "message": "No submission received yet — submit your Tally form first, then visit this page"
        })
    fields_list = last_payload.get("data", {}).get("fields", [])
    fields = {f.get("label"): f.get("value") for f in fields_list}
    return jsonify({
        "raw_fields_from_tally": fields,
        "tip": "These are the exact labels Tally sent. Make sure your parse_fields() uses these exact strings."
    })


@app.route("/test", methods=["GET"])
def test_pipeline():
    """Full pipeline test — uses 'Software Engineer' role."""
    print("=== TEST PIPELINE ===")
    fake_candidate = {
        "name":         "Test Candidate",
        "email":        os.getenv("GMAIL_ADDRESS", ""),
        "phone":        "+44 7700 000000",
        "company":      "Acme Corp",
        "linkedin":     "https://linkedin.com/in/test",
        "role":         "Software Engineer",
        "experience":   4,
        "location":     "London, UK",
        "cv_link":      "",
        "pitch":        "I have 4 years of Python and React experience. I built REST APIs at scale serving 1M+ users and led a squad of 3 engineers. Comfortable in agile teams and write clean tested code.",
        "submitted_at": datetime.utcnow().isoformat(),
    }

    cv_text = extract_cv_text(fake_candidate["cv_link"])
    result  = score_candidate(fake_candidate, cv_text)
    subject, body = build_email(fake_candidate, result)
    send_email(fake_candidate["email"], subject, body)
    notify_slack(fake_candidate, result)
    log_to_sheets(fake_candidate, result)

    return jsonify({
        "status":               "Test complete — check your terminal for any errors",
        "score":                result.get("score"),
        "fit":                  result.get("fit"),
        "summary":              result.get("summary"),
        "requirements_met":     result.get("requirements_met"),
        "requirements_missing": result.get("requirements_missing"),
        "email_sent_to":        fake_candidate["email"],
        "next":                 "Check Gmail inbox, Slack channel, and Google Sheet now"
    })


@app.route("/candidate-intake", methods=["POST"])
def candidate_intake():
    global last_payload
    print("\n" + "="*50)
    print("NEW TALLY SUBMISSION RECEIVED")
    print("="*50)

    try:
        payload = request.get_json(force=True, silent=True)

        if payload is None:
            print("ERROR: Could not parse JSON from request body")
            return jsonify({"error": "Invalid JSON payload"}), 400

        # Store for /debug-fields
        last_payload = payload

        # Uncomment to see the full raw payload:
        # print(f"Full payload:\n{json.dumps(payload, indent=2)}")

        # Step 1 — parse
        candidate = parse_fields(payload)
        cv_text   = extract_cv_text(candidate["cv_link"])   # ← add this
        result    = score_candidate(candidate, cv_text)      # ← pass cv_text in
        # Step 3 — email
        subject, body = build_email(candidate, result)
        send_email(candidate["email"], subject, body)

        # Step 4 — Slack
        notify_slack(candidate, result)

        # Step 5 — Sheets
        log_to_sheets(candidate, result)

        print(f"\nPIPELINE COMPLETE: {candidate['name']} | Score: {result['score']}/10 | {result['fit']} fit")
        print("="*50 + "\n")

        return jsonify({
            "status": "ok",
            "name":   candidate["name"],
            "score":  result["score"],
            "fit":    result["fit"],
        }), 200

    except Exception as e:
        print(f"CRITICAL ERROR: {e}")
        traceback.print_exc()
        return jsonify({"error": str(e)}), 500


# ══════════════════════════════════════════════════════════════════════════════
# START
# ══════════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    print("\n" + "="*50)
    print("CONFIGURATION CHECK")
    print("="*50)

    for key in ["GROQ_API_KEY", "GMAIL_ADDRESS", "GMAIL_APP_PASSWORD",
                "SLACK_BOT_TOKEN", "SLACK_CHANNEL", "GOOGLE_SHEET_ID",
                "GOOGLE_CREDS_JSON", "CALENDLY_LINK"]:
        val = os.getenv(key)
        if val:
            print(f"  OK      {key} = {val[:12]}...")
        else:
            print(f"  MISSING {key}  <- add this to your .env file")

    creds = os.getenv("GOOGLE_CREDS_JSON", "credentials.json")
    if os.path.exists(creds):
        print(f"  OK      credentials.json found")
        try:
            with open(creds) as f:
                email = json.load(f).get("client_email", "not found")
            print(f"  OK      Service account: {email}")
            print(f"          Make sure your Google Sheet is shared with this email as Editor")
        except Exception:
            pass
    else:
        print(f"  MISSING credentials.json <- put it in the same folder as app.py")

    print(f"\nConfigured roles ({len(JOB_DESCRIPTIONS)}):")
    for role in JOB_DESCRIPTIONS:
        print(f"  - {role}")

    print("\nTest URLs (open in browser after starting):")
    print("  http://localhost:5000/           — confirm server is running")
    print("  http://localhost:5000/test        — full pipeline test")
    print("  http://localhost:5000/test-sheets — test Sheets only")
    print("  http://localhost:5000/debug-fields — see last Tally submission fields")
    print("  http://localhost:5000/roles       — list configured roles")
    print("="*50 + "\n")

    app.run(port=5000, debug=True)