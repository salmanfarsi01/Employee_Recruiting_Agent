import os
import json
import smtplib
import logging
import traceback
from datetime import datetime
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart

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
#
#   JOB DESCRIPTIONS
#
#   This is where the AI gets its scoring criteria from.
#   Add one entry per role you are hiring for.
#
#   HOW IT WORKS:
#   - The candidate selects a role in the Tally form
#   - The code looks up that role name here
#   - The full job description is sent to Groq AI
#   - Groq scores the candidate AGAINST these specific requirements
#
#   HOW TO ADD A NEW ROLE:
#   - Copy any block below
#   - Change the key (e.g. "Marketing Manager") to match your Tally dropdown exactly
#   - Fill in the details for that role
#   - The key must match the Tally form option character-for-character
#
# ══════════════════════════════════════════════════════════════════════════════

JOB_DESCRIPTIONS = {

    "Software Engineer": {
        "title":       "Software Engineer",
        "department":  "Engineering",
        "location":    "London, UK (Hybrid)",
        "salary":      "£60,000 – £80,000",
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
        "title":       "Marketing Manager",
        "department":  "Marketing",
        "location":    "Remote (UK-based)",
        "salary":      "£45,000 – £60,000",
        "summary": """
            We need a data-driven Marketing Manager to own our growth channels.
            You will run paid campaigns, manage SEO strategy, and report directly
            to the CMO. This is a hands-on role — you will be doing, not just managing.
        """,
        "must_have": [
            "Minimum 3 years in a B2B or SaaS marketing role",
            "Proven experience running Google Ads or Meta Ads campaigns",
            "Strong analytical skills — comfortable with Google Analytics and dashboards",
            "Experience owning a marketing budget",
            "Excellent written English for copywriting and campaigns",
        ],
        "nice_to_have": [
            "Experience with HubSpot, Marketo, or similar CRM/marketing tools",
            "SEO and content marketing background",
            "Experience in a startup or scale-up environment",
            "Familiarity with A/B testing and conversion optimisation",
        ],
        "red_flag_criteria": [
            "Only B2C experience when we need B2B",
            "No mention of measurable results or campaign performance",
            "Vague claims like 'grew the brand' with no numbers",
            "No paid advertising experience",
        ],
        "scoring_guide": """
            Score 9-10: Strong B2B/SaaS background, has run paid campaigns,
                        gives specific metrics in their pitch (e.g. reduced CPL by 30%).
            Score 7-8:  Solid marketing background, most must-haves met.
            Score 5-6:  Some relevant experience but gaps in paid ads or analytics.
            Score 3-4:  Mostly B2C or junior experience, missing key requirements.
            Score 1-2:  Not a marketing background at all.
        """,
    },

    "Sales Development Representative": {
        "title":       "Sales Development Representative (SDR)",
        "department":  "Sales",
        "location":    "London, UK (Office-based)",
        "salary":      "£30,000 base + £15,000 OTE",
        "summary": """
            We are hiring ambitious SDRs to join our growing sales team.
            You will prospect, cold call, and book demos for our Account Executives.
            This is an entry-level to mid-level role — hunger and drive matter
            more than years of experience.
        """,
        "must_have": [
            "Clear and confident communication skills — this is a phone-heavy role",
            "Resilient and target-driven mindset",
            "Comfortable with outbound prospecting (cold calls, cold emails)",
            "Based in or able to commute to London",
            "At least 1 year in a sales or customer-facing role",
        ],
        "nice_to_have": [
            "Experience with Salesforce, HubSpot, or a CRM tool",
            "Prior SDR or BDR experience",
            "Knowledge of SaaS or tech sales",
            "Experience hitting or exceeding quotas",
        ],
        "red_flag_criteria": [
            "No sales or customer-facing experience at all",
            "Pitch does not mention anything about motivation or targets",
            "Located outside London with no mention of relocation",
            "Purely technical background with no commercial awareness",
        ],
        "scoring_guide": """
            Score 9-10: Sales background, high energy pitch, mentions quotas
                        or targets hit, clearly hungry and motivated.
            Score 7-8:  Customer-facing experience, confident pitch, coachable tone.
            Score 5-6:  Limited sales experience but strong communication skills.
            Score 3-4:  Wrong background, pitch is flat or generic.
            Score 1-2:  No relevant experience whatsoever.
        """,
    },

    # ──────────────────────────────────────────────────────────────────────────
    # ADD YOUR OWN ROLES BELOW THIS LINE
    # Copy the block above, change the key and fill in the details
    # ──────────────────────────────────────────────────────────────────────────

    # "Your Role Title Here": {
    #     "title":       "Your Role Title Here",
    #     "department":  "Your Department",
    #     "location":    "City or Remote",
    #     "salary":      "£X – £Y",
    #     "summary":     "What this role does and why it matters.",
    #     "must_have": [
    #         "Requirement 1",
    #         "Requirement 2",
    #     ],
    #     "nice_to_have": [
    #         "Bonus skill 1",
    #     ],
    #     "red_flag_criteria": [
    #         "Dealbreaker 1",
    #     ],
    #     "scoring_guide": """
    #         Score 9-10: ...
    #         Score 7-8:  ...
    #         Score 5-6:  ...
    #         Score 3-4:  ...
    #         Score 1-2:  ...
    #     """,
    # },

}

# ── Fallback used when the candidate's role doesn't match any key above ───────
DEFAULT_JOB_DESCRIPTION = {
    "title":       "General Application",
    "must_have":   ["Relevant professional experience", "Strong communication skills"],
    "nice_to_have": [],
    "red_flag_criteria": ["No relevant experience", "Vague or generic pitch"],
    "scoring_guide": """
        Score 7-10: Clear experience, specific pitch, strong communicator.
        Score 4-6:  Some relevant background but gaps or vague pitch.
        Score 1-3:  No relevant experience or very poor communication.
    """,
}


def get_job_description(role: str) -> dict:
    """
    Look up the job description for the candidate's chosen role.
    If the role isn't in JOB_DESCRIPTIONS, use the default.
    Also tries a case-insensitive match so small typos don't break things.
    """
    # Exact match first
    if role in JOB_DESCRIPTIONS:
        return JOB_DESCRIPTIONS[role]

    # Case-insensitive match as fallback
    role_lower = role.lower().strip()
    for key, desc in JOB_DESCRIPTIONS.items():
        if key.lower().strip() == role_lower:
            print(f"Matched role '{role}' to '{key}' (case-insensitive)")
            return desc

    # Nothing matched — use default and warn
    print(f"WARNING: Role '{role}' not found in JOB_DESCRIPTIONS — using default")
    print(f"Available roles: {list(JOB_DESCRIPTIONS.keys())}")
    return DEFAULT_JOB_DESCRIPTION


# ─────────────────────────────────────────────
# STEP 1: Parse Tally form fields
# ─────────────────────────────────────────────

def parse_fields(payload: dict) -> dict:
    fields_list = payload.get("data", {}).get("fields", [])

    fields = {}
    for f in fields_list:
        label = f.get("label", "")
        value = f.get("value", "")
        if isinstance(value, list):
            value = ", ".join(str(v) for v in value if v)
        fields[label] = value

    print(f"Fields received from Tally: {list(fields.keys())}")

    candidate = {
        "name":         fields.get("Full Name", "Unknown"),
        "email":        fields.get("Email Address", ""),
        "phone":        fields.get("Phone Number", ""),
        "linkedin":     fields.get("LinkedIn URL", ""),
        "role":         fields.get("Role Applying For", "General"),
        "experience":   fields.get("Years of Experience", 0),
        "location":     fields.get("Current Location", ""),
        "cv_link":      fields.get("CV / Resume Link", ""),
        "pitch":        fields.get("Why are you a good fit?", ""),
        "submitted_at": datetime.utcnow().isoformat(),
    }

    print(f"Candidate: {candidate['name']} — Role: {candidate['role']}")
    return candidate


# ─────────────────────────────────────────────
# STEP 2: Score candidate with Groq AI
#         using the real job description
# ─────────────────────────────────────────────

def score_candidate(candidate: dict) -> dict:

    # ── Pull the actual job description for this role ─────────────────────────
    job = get_job_description(candidate["role"])

    # ── Format must-haves as a numbered list for the AI ──────────────────────
    must_have_text = "\n".join(
        f"  {i+1}. {req}" for i, req in enumerate(job["must_have"])
    )
    nice_to_have_text = "\n".join(
        f"  - {req}" for req in job.get("nice_to_have", [])
    )
    red_flag_text = "\n".join(
        f"  - {flag}" for flag in job.get("red_flag_criteria", [])
    )

    # ── Build the full prompt with real job context ───────────────────────────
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
Years of experience: {candidate['experience']}
Current location:    {candidate['location']}
LinkedIn:            {candidate['linkedin']}
CV link:             {candidate['cv_link']}

CANDIDATE'S PITCH (their own words — check if it is specific or vague):
{candidate['pitch']}

════════════════════════════════════════
INSTRUCTIONS
════════════════════════════════════════

1. Go through EVERY must-have requirement and check if the candidate meets it
2. Check for any red flags listed above
3. Assess if their pitch is specific and credible or vague and generic
4. Use the scoring guide to assign a final score
5. Be honest — if they are not a good fit, say so clearly

Return ONLY this exact JSON — no extra text, no markdown fences:
{{
  "score": <integer from 1 to 10>,
  "fit": "High" or "Medium" or "Low",
  "summary": "2-3 honest sentences for the recruiter explaining the score",
  "strengths": ["specific strength from their background", "another strength"],
  "red_flags": ["specific concern if any — or empty list if none"],
  "requirements_met": ["requirement 1 met", "requirement 2 met"],
  "requirements_missing": ["requirement not met — if any"],
  "next_action": "specific recommended next step"
}}"""

    print(f"Scoring {candidate['name']} against job: {job['title']}")
    print("Calling Groq API...")

    try:
        response = groq_client.chat.completions.create(
            model="llama-3.3-70b-versatile",
            temperature=0.2,
            max_tokens=800,
            messages=[
                {
                    "role": "system",
                    "content": "You are a senior recruitment specialist. Evaluate candidates strictly and honestly against the job requirements provided. Return only valid JSON, no markdown, no extra text."
                },
                {
                    "role": "user",
                    "content": prompt
                }
            ]
        )

        raw   = response.choices[0].message.content.strip()
        clean = raw.replace("```json", "").replace("```", "").strip()
        print(f"Groq raw response: {raw}")

        result = json.loads(clean)
        result["score"] = int(result.get("score", 3))

        print(f"Score: {result['score']}/10 — {result['fit']} fit")
        print(f"Requirements met:     {result.get('requirements_met', [])}")
        print(f"Requirements missing: {result.get('requirements_missing', [])}")
        return result

    except json.JSONDecodeError as e:
        print(f"Groq returned invalid JSON: {e}")
        return {
            "score": 3, "fit": "Low",
            "summary": "AI returned invalid response — manual review required.",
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


# ─────────────────────────────────────────────
# STEP 3: Build email based on score
# ─────────────────────────────────────────────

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
       style="background:#4F46E5;color:#fff;padding:10px 20px;
              border-radius:6px;text-decoration:none;display:inline-block">
      Book your interview slot
    </a>
  </p>
  <p>Looking forward to speaking with you!</p>
  <p>Best regards,<br>The Recruitment Team</p>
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
  <p>Best regards,<br>The Recruitment Team</p>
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
  talent pool and will be in touch if a suitable opportunity arises.</p>
  <p>We wish you all the best in your job search.</p>
  <p>Warm regards,<br>The Recruitment Team</p>
</div>"""

    return subject, body


# ─────────────────────────────────────────────
# STEP 4: Send email via Gmail
# ─────────────────────────────────────────────

def send_email(to: str, subject: str, html_body: str):
    if not to:
        print("WARNING: No email address — skipping")
        return
    print(f"Sending email to {to}...")
    try:
        msg            = MIMEMultipart("alternative")
        msg["Subject"] = subject
        msg["From"]    = os.getenv("GMAIL_ADDRESS")
        msg["To"]      = to
        msg.attach(MIMEText(html_body, "html"))
        with smtplib.SMTP_SSL("smtp.gmail.com", 465) as server:
            server.login(os.getenv("GMAIL_ADDRESS"), os.getenv("GMAIL_APP_PASSWORD"))
            server.sendmail(os.getenv("GMAIL_ADDRESS"), to, msg.as_string())
        print(f"Email sent to {to}")
    except smtplib.SMTPAuthenticationError:
        print("ERROR: Gmail auth failed — use an App Password, not your real password")
        print("       myaccount.google.com -> Security -> App Passwords")
    except Exception as e:
        print(f"ERROR sending email: {e}")
        traceback.print_exc()


# ─────────────────────────────────────────────
# STEP 5: Slack notification (high fit only)
# ─────────────────────────────────────────────

def notify_slack(candidate: dict, result: dict):
    score = int(result["score"])
    if score < 8:
        print(f"Score {score} — no Slack alert (threshold is 8)")
        return

    strengths        = ", ".join(result.get("strengths", []))         or "None listed"
    red_flags        = ", ".join(result.get("red_flags", []))         or "None"
    reqs_met         = ", ".join(result.get("requirements_met", []))  or "Not specified"
    reqs_missing     = ", ".join(result.get("requirements_missing", [])) or "None"

    message = (
        f":star: *New HIGH-FIT Candidate* — Score: *{score}/10*\n\n"
        f"*Name:* {candidate['name']}\n"
        f"*Role:* {candidate['role']}\n"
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
        slack_client.chat_postMessage(channel=channel, text=message)
        print("Slack alert sent")
    except Exception as e:
        print(f"ERROR sending Slack: {e}")
        traceback.print_exc()


# ─────────────────────────────────────────────
# STEP 6: Log to Google Sheets
# ─────────────────────────────────────────────

def log_to_sheets(candidate: dict, result: dict):
    print("Logging to Google Sheets...")
    try:
        creds_path = os.getenv("GOOGLE_CREDS_JSON", "credentials.json")
        if not os.path.exists(creds_path):
            print(f"ERROR: {creds_path} not found — put credentials.json next to app.py")
            return

        scopes = ["https://www.googleapis.com/auth/spreadsheets"]
        creds  = Credentials.from_service_account_file(creds_path, scopes=scopes)
        gc     = gspread.authorize(creds)
        sheet  = gc.open_by_key(os.getenv("GOOGLE_SHEET_ID")).sheet1

        row = [
            candidate["submitted_at"],
            candidate["name"],
            candidate["email"],
            candidate["phone"],
            candidate["role"],
            str(candidate["experience"]),
            candidate["location"],
            str(result["score"]),
            result["fit"],
            result.get("summary", ""),
            ", ".join(result.get("strengths", [])),
            ", ".join(result.get("red_flags", [])),
            ", ".join(result.get("requirements_met", [])),
            ", ".join(result.get("requirements_missing", [])),
            result.get("next_action", ""),
            candidate["cv_link"],
            "Email Sent",
        ]

        sheet.append_row(row)
        print("Logged to Google Sheets successfully")

    except Exception as e:
        print(f"ERROR logging to Sheets: {e}")
        print("Fix 1: Share your sheet with the service account email inside credentials.json")
        print("Fix 2: Check GOOGLE_SHEET_ID in .env is correct")
        traceback.print_exc()


# ─────────────────────────────────────────────
# TEST ROUTE
# Visit: http://localhost:5000/test
# ─────────────────────────────────────────────

@app.route("/test", methods=["GET"])
def test_pipeline():
    print("=== TEST PIPELINE ===")
    fake_candidate = {
        "name":         "Test Candidate",
        "email":        os.getenv("GMAIL_ADDRESS", ""),
        "phone":        "+44 7700 000000",
        "linkedin":     "https://linkedin.com/in/test",
        "role":         "Software Engineer",   # must match a key in JOB_DESCRIPTIONS
        "experience":   4,
        "location":     "London, UK",
        "cv_link":      "",
        "pitch":        "I have 4 years of Python and React experience. I built REST APIs at scale serving 1M+ users and led a squad of 3 engineers. I am comfortable in agile teams and write clean, tested code.",
        "submitted_at": datetime.utcnow().isoformat(),
    }
    result        = score_candidate(fake_candidate)
    subject, body = build_email(fake_candidate, result)
    send_email(fake_candidate["email"], subject, body)
    notify_slack(fake_candidate, result)
    log_to_sheets(fake_candidate, result)
    return jsonify({
        "status":               "test complete — check terminal for errors",
        "candidate":            fake_candidate["name"],
        "role":                 fake_candidate["role"],
        "score":                result.get("score"),
        "fit":                  result.get("fit"),
        "summary":              result.get("summary"),
        "requirements_met":     result.get("requirements_met"),
        "requirements_missing": result.get("requirements_missing"),
        "next":                 "Check Gmail, Slack, and Google Sheets now"
    })


# ─────────────────────────────────────────────
# DEBUG SHEETS ROUTE
# Visit: http://localhost:5000/test-sheets
# ─────────────────────────────────────────────

@app.route("/test-sheets", methods=["GET"])
def test_sheets():
    try:
        creds_path = os.getenv("GOOGLE_CREDS_JSON", "credentials.json")
        with open(creds_path) as f:
            creds_data = json.load(f)
        service_email = creds_data.get("client_email", "not found")

        scopes = ["https://www.googleapis.com/auth/spreadsheets"]
        creds  = Credentials.from_service_account_file(creds_path, scopes=scopes)
        gc     = gspread.authorize(creds)
        sheet  = gc.open_by_key(os.getenv("GOOGLE_SHEET_ID")).sheet1

        sheet.append_row([
            datetime.utcnow().isoformat(), "SHEETS TEST", "test@test.com",
            "", "Test Role", "3", "London", "7", "Medium",
            "Test summary", "strength1", "none", "req met", "req missing",
            "review", "", "Test"
        ])

        return jsonify({
            "status":          "SUCCESS — test row written to Google Sheets",
            "service_account": service_email,
            "action":          "Check your Google Sheet — a SHEETS TEST row should be there"
        })
    except Exception as e:
        service_email = "could not read credentials.json"
        try:
            with open(os.getenv("GOOGLE_CREDS_JSON", "credentials.json")) as f:
                service_email = json.load(f).get("client_email", "not found")
        except Exception:
            pass
        return jsonify({
            "error":           str(e),
            "service_account": service_email,
            "fix":             f"Share your Google Sheet with {service_email} as Editor"
        }), 500


# ─────────────────────────────────────────────
# LIST ROLES ROUTE
# Visit: http://localhost:5000/roles
# ─────────────────────────────────────────────

@app.route("/roles", methods=["GET"])
def list_roles():
    """Shows you all configured roles — useful for checking spelling."""
    return jsonify({
        "configured_roles": list(JOB_DESCRIPTIONS.keys()),
        "tip": "The role name in your Tally dropdown must match one of these exactly"
    })


# ─────────────────────────────────────────────
# HOME
# ─────────────────────────────────────────────

@app.route("/", methods=["GET"])
def home():
    return jsonify({
        "status": "Recruitment Bot is running",
        "routes": {
            "POST /candidate-intake": "Tally webhook — form submissions go here",
            "GET  /test":             "Run full pipeline with a fake candidate",
            "GET  /test-sheets":      "Test Google Sheets connection only",
            "GET  /roles":            "List all configured job descriptions",
        }
    })


# ─────────────────────────────────────────────
# MAIN WEBHOOK
# ─────────────────────────────────────────────

@app.route("/candidate-intake", methods=["POST"])
def candidate_intake():
    print("\n" + "="*50)
    print("NEW TALLY SUBMISSION")
    print("="*50)

    try:
        payload = request.get_json(force=True, silent=True)

        if payload is None:
            print("ERROR: Empty or non-JSON payload")
            return jsonify({"error": "Invalid JSON payload"}), 400

        # Uncomment the line below if you want to see the raw Tally payload
        # print(f"Raw payload:\n{json.dumps(payload, indent=2)}")

        candidate = parse_fields(payload)
        result    = score_candidate(candidate)

        subject, body = build_email(candidate, result)
        send_email(candidate["email"], subject, body)
        notify_slack(candidate, result)
        log_to_sheets(candidate, result)

        print(f"DONE: {candidate['name']} — {result['score']}/10 — {result['fit']}")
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


# ─────────────────────────────────────────────
# START + CONFIG CHECK
# ─────────────────────────────────────────────

if __name__ == "__main__":
    print("\n" + "="*50)
    print("CONFIGURATION CHECK")
    print("="*50)

    for key in ["GROQ_API_KEY","GMAIL_ADDRESS","GMAIL_APP_PASSWORD",
                "SLACK_BOT_TOKEN","SLACK_CHANNEL","GOOGLE_SHEET_ID",
                "GOOGLE_CREDS_JSON","CALENDLY_LINK"]:
        val = os.getenv(key)
        if val:
            print(f"  OK      {key} = {val[:10]}...")
        else:
            print(f"  MISSING {key}  <- add to .env")

    creds = os.getenv("GOOGLE_CREDS_JSON", "credentials.json")
    if os.path.exists(creds):
        print(f"  OK      credentials.json found")
    else:
        print(f"  MISSING credentials.json <- put it next to app.py")

    print(f"\nConfigured roles ({len(JOB_DESCRIPTIONS)}):")
    for role in JOB_DESCRIPTIONS:
        print(f"  - {role}")

    print("\nRoutes:")
    print("  http://localhost:5000/       — check server is running")
    print("  http://localhost:5000/test   — full pipeline test")
    print("  http://localhost:5000/test-sheets — test Sheets only")
    print("  http://localhost:5000/roles  — list configured roles")
    print("="*50 + "\n")

    app.run(port=5000, debug=True)