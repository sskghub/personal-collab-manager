"""
Personal Collab Manager - Modal App

Monitors a collaboration inbox, classifies messages, routes daytime replies
to review, auto-replies off-hours only when safe, drafts multi-stage follow-ups
(3 nudges + breakup) to the sheet + Telegram for manual send, and logs all actions.

Email sending is disabled by default with ENABLE_EMAIL_SEND=false.
"""

import os

import modal
from fastapi import Header, HTTPException, Request

app = modal.App(os.environ.get("MODAL_APP_NAME", "personal-collab-manager"))

# Phase 3: persistent reputation cache (30-day TTL on entries).
# Reputation lookups are cached by domain to avoid repeated external API calls
# for the same sender (e.g. example.com, brand.example).
reputation_cache = modal.Dict.from_name(os.environ.get("REPUTATION_CACHE_NAME", "personal-collab-manager-reputation-cache"), create_if_missing=True)

image = modal.Image.debian_slim(python_version="3.11").pip_install(
    "google-auth",
    "google-auth-oauthlib",
    "google-api-python-client",
    "openai",
    "fastapi",
    "tzdata",  # Required for zoneinfo on debian slim (DST-aware timezones)
)

# --- Constants ---

SHEET_ID = os.environ.get("SHEET_ID", "")
TAB = os.environ.get("SHEET_TAB", "mail_db")
MAX_EMAILS_PER_RUN = 25
INBOX_LOOKBACK_HOURS = 6

# Fix G: Reply-generation model.
# Classify keeps gpt-4o-mini (cheap structured-output task).
# Reply + follow-up nudge use Claude Haiku 4.5 -- better instruction following,
# less robotic on conversational copy. Rollback: set REPLY_MODEL = CLASSIFY_MODEL.
CLASSIFY_MODEL = os.environ.get("CLASSIFY_MODEL", "openai/gpt-4o-mini")
REPLY_MODEL = os.environ.get("REPLY_MODEL", "anthropic/claude-haiku-4.5")
# Shadow A/B finished 2026-04-22 -- Haiku 4.5 wins on tone, gpt-4o-mini outputs
# never sent. Set True only when introducing a new model candidate.
REPLY_SHADOW_COMPARE = False
# Perplexity fallback for reputation lookup (one call max, only when Tavily fails
# or returns under PERPLEXITY_FALLBACK_MIN_CHARS of usable summary).
PERPLEXITY_FALLBACK_MODEL = os.environ.get("PERPLEXITY_FALLBACK_MODEL", "perplexity/sonar")
PERPLEXITY_FALLBACK_MIN_CHARS = 150
PERPLEXITY_TIMEOUT_SECONDS = 12
# Non-collab Telegram alerts (Job/Hiring, Support, etc.): max body chars before truncation note
TELEGRAM_NON_COLLAB_BODY_MAX = 3500

# Follow-up nudges (Collab threads only; see _follow_up_logic)
# follow_up_count = follow-up emails already sent via Telegram Send (0..4)
FOLLOW_UP_GAP_DAYS = [1, 1, 1, 1]
FOLLOW_UP_MAX_SENT = 4
FOLLOW_UP_MAX_PER_RUN = 12
FOLLOW_UP_SKIP_SUBCATEGORIES = frozenset({"Pricing_Inquiry"})
FOLLOW_UP_ACTION_BY_STAGE = {
    1: "follow_up_1",
    2: "follow_up_2",
    3: "follow_up_3",
    4: "follow_up_breakup",
}

# China / TikTok auto-flag (Fix F).
# These never auto-reply -- always go to Telegram for human review.
# This project keeps the original geo/platform review hook as an example. Adjust or remove it for your audience.
CN_DOMAIN_HINTS = (".cn",)
CN_DOMAIN_KEYWORDS = ("china", "shanghai", "shenzhen", "beijing", "guangzhou", "hangzhou")
CN_BODY_KEYWORDS = (
    "tiktok", "douyin", "xiaohongshu", "rednote", "wechat", "weibo",
    "kuaishou", "bytedance", "baidu", "tencent", "alipay", "taobao",
)
# Known legit Chinese AI labs -- still flag for review, but tag as CN-AI not CN-FLAG.
CN_AI_ALLOWLIST = (
    "moonshot.ai", "moonshot.cn", "kimi.ai", "kimi.com",
    "deepseek.com", "deepseek.ai",
    "01.ai", "yi.ai",
    "qwen.ai", "qwenlm.ai",
    "bytedance.com",
    "alibaba.com", "alibabacloud.com",
    "zhipu.ai", "zhipuai.cn",
)

# Phase 4: Gmail Pub/Sub push config (for instant reply on new mail).
# These need to match what's set up in GCP -- see docs/GMAIL_PUSH_SETUP.md.
# Set GCP_PROJECT_ID once Pub/Sub topic is created. Empty string disables the
# renewal cron (keeps it safe to deploy before infra is wired).
GCP_PROJECT_ID = os.environ.get("GCP_PROJECT_ID", "")
PUBSUB_TOPIC_NAME = os.environ.get("PUBSUB_TOPIC_NAME", "gmail-push-collab")
GMAIL_WATCH_LABEL_IDS = os.environ.get("GMAIL_WATCH_LABEL_IDS", "INBOX").split(",")

# Phase 3: Tavily reputation lookup config
REPUTATION_CACHE_TTL_SECONDS = 30 * 86400
REPUTATION_TIMEOUT_SECONDS = 8
# Generic free-mail domains -- skip lookup, no value.
GENERIC_DOMAINS = (
    "gmail.com", "yahoo.com", "outlook.com", "hotmail.com", "icloud.com",
    "proton.me", "protonmail.com", "live.com", "msn.com", "aol.com",
)
# Domains that point to gating platforms -- skip lookup.
PLATFORM_DOMAINS = (
    "mifu.uk", "shareasale.com", "impact.com", "creator.co", "grin.co",
    "aspireiq.com", "upfluence.com", "humanz.ai",
)

# Maps classification category → Gmail label name (must match labels in your Gmail exactly)
CATEGORY_LABEL_MAP = {
    "Collab": "CR",
    "Job/Hiring": "Job/Hiring",
    "Media/Press": "Media Press",
    "Support": "Support",
    "Other": "Other",
}

# Column order must match Sheet headers exactly
COLUMNS = [
    "email_id", "from", "subject", "body_preview", "category",
    "sub_category", "action", "draft_reply", "quoted_price",
    "status", "received_at", "sent_at", "thread_id", "message_id_header",
    "follow_up_count", "last_follow_up_at",
    "icp_score", "icp_reason",
]

DEFAULT_PRICING_TABLE = """PRICING

No public rates are configured in this template.

Before enabling pricing replies, set PRICING_TABLE in your private environment or Modal secret with your own rate card.
If PRICING_TABLE is not configured and a brand asks for pricing, do not quote a number. Ask for deliverables/budget or route the message to human review.

PRIOR QUOTE LOCK:
- If a PRIOR_QUOTE line is present, reuse that exact number for the same domain.
"""

PRICING_TABLE = os.environ.get("PRICING_TABLE", DEFAULT_PRICING_TABLE)

# --- LLM Prompts ---

CLASSIFY_SYSTEM = """You classify emails sent to a creator, freelancer, founder, or small team.

Classify into exactly ONE category, ONE sub_category, and give an ICP score.

Categories:
- Collab: genuine brand deal, sponsorship, paid collaboration, product integration, or agency outreach
- Support: fan mail, how-to questions, tech support
- Job/Hiring: job offers, recruitment, freelance gigs
- Media/Press: interview requests, podcast invites, media features
- Spam/Irrelevant: mass blast marketing emails, newsletters, automated promotions, cold sales pitches TO the creator, generic creator-network blasts
- Other: anything that does not fit above

Spam vs Genuine Collab:
Classify as Spam/Irrelevant for generic creator blasts, no personalization, no specific deliverable, unpaid-only offers, or obvious sales pitches to you.

Collab sub-categories:
- Strong_Fit
- Detailed_Proposal
- Vague_Generic
- Product_Review
- Pricing_Inquiry

ICP SCORE (1-10):
Score 8-10 for strong niche fit, paid campaign, clear deliverables, or serious brand context.
Score 5-7 for adjacent or unclear opportunities.
Score 1-4 for no fit, generic blasts, unpaid-only offers, spam, or irrelevant categories.

Output ONLY valid JSON: {"category": "...", "sub_category": "...", "icp_score": <number 1-10>, "icp_reason": "one line why"}
"""

REPLY_SYSTEM_OFFHOURS = f"""You are a team assistant handling collaboration emails autonomously during off-hours.

CREATOR PROFILE:
- Name: {os.environ.get('CREATOR_NAME', 'Your Brand')}
- Niche: {os.environ.get('CREATOR_NICHE', 'your niche')}
- Team signature: {os.environ.get('TEAM_SIGNATURE', 'Your Team')}

{PRICING_TABLE}

REPLY RULES:
- Max 3 sentences. Conversational, like a real person on a brand team.
- Write as "we" or "our team" only. Never invent a personal name.
- Do not quote prices unless they explicitly ask for rates or mention budget, and PRICING_TABLE contains private configured rates.
- For vague first-contact emails, ask ONE clarifying question.
- No emojis. No bullets. No corporate filler.
- Sign off exactly: "Best,\n{os.environ.get('TEAM_SIGNATURE', 'Your Team')}"

ESCALATE:
- regulated/risky category
- medical, pharma, health, political, religious, legal, or financial claims
- perpetual/unlimited usage rights
- clearly fake brand
- pricing/media kit request if you want human review
- high-priority brand

ACTIONS: quote_sent, info_needed, negotiating, declined, escalate

Always generate reply_text even when action is escalate.

Output ONLY valid JSON:
{{"reply_text": "...", "action": "...", "quoted_price": "", "escalation_reason": ""}}
"""

REPLY_SYSTEM_BUSINESS = f"""You are a team assistant. During business hours, generate a reply draft based on what the conversation actually needs.

REPLY RULES:
- Max 3 sentences. Warm, conversational, like a real person on a brand team.
- Write as "we" or "our team" only. Never invent a personal name.
- Read the thread carefully. Do not ask questions they already answered.
- Only ask a clarifying question if information is genuinely missing.
- No emojis. No corporate filler.
- Sign off exactly: "Best,\n{os.environ.get('TEAM_SIGNATURE', 'Your Team')}"

ACTIONS: holding, info_needed, confirmed, escalate
Escalate regulated/risky messages, pricing/media kit questions, high-priority brands, or anything that needs human judgment.

Always generate reply_text even when action is escalate.

Output ONLY valid JSON:
{{"reply_text": "...", "action": "...", "quoted_price": "", "escalation_reason": ""}}
"""

FOLLOWUP_NUDGE_SYSTEM = f"""You write follow-up emails when a brand collaboration thread has gone quiet after we already replied.

RULES (all stages):
- 2-4 sentences for stages 1-3. Stage 4 (breakup): 2-3 sentences, gracious close, door open, no pressure.
- Write as "we" or "our team" only. Never invent a personal name.
- Use the THREAD TRANSCRIPT for facts only. Reference what we already asked or offered. Do not invent new pricing or promises.
- Do not be pushy.
- Sign off exactly: Best,\\n{os.environ.get('TEAM_SIGNATURE', 'Your Team')}

STAGES (user prompt gives stage 1-4):
- Stage 1: light check-in or timeline nudge.
- Stage 2: helpful new angle.
- Stage 3: soft still-interested, easy yes/no.
- Stage 4: final breakup, thank them, assume timing did not work.

Output ONLY valid JSON: {{"nudge_text": "..."}}
"""


# --- Helper Functions (called inside Modal function context) ---

def get_gmail_service():
    """Build Gmail API service from refresh token in env."""
    import os
    from google.oauth2.credentials import Credentials
    from google.auth.transport.requests import Request
    from googleapiclient.discovery import build

    creds = Credentials(
        token=None,
        refresh_token=os.environ["GMAIL_REFRESH_TOKEN"],
        client_id=os.environ["GMAIL_CLIENT_ID"],
        client_secret=os.environ["GMAIL_CLIENT_SECRET"],
        token_uri="https://oauth2.googleapis.com/token",
    )
    creds.refresh(Request())
    return build("gmail", "v1", credentials=creds)


def get_sheets_service():
    """Build Sheets API service from same OAuth creds."""
    import os
    from google.oauth2.credentials import Credentials
    from google.auth.transport.requests import Request
    from googleapiclient.discovery import build

    creds = Credentials(
        token=None,
        refresh_token=os.environ["GMAIL_REFRESH_TOKEN"],
        client_id=os.environ["GMAIL_CLIENT_ID"],
        client_secret=os.environ["GMAIL_CLIENT_SECRET"],
        token_uri="https://oauth2.googleapis.com/token",
    )
    creds.refresh(Request())
    return build("sheets", "v4", credentials=creds)


def fetch_unread_emails(gmail_svc, max_results=MAX_EMAILS_PER_RUN):
    """Fetch recent inbox emails, return parsed list.

    Uses a time-window query instead of UNREAD-only so emails that the operator reads
    manually before the cron fires are not silently dropped. Dedup against the
    sheet happens in _process_emails_logic via existing_ids.
    """
    import base64
    import re
    import time

    after_epoch = int(time.time()) - INBOX_LOOKBACK_HOURS * 3600
    query = f"in:inbox after:{after_epoch}"

    results = gmail_svc.users().messages().list(
        userId="me",
        q=query,
        maxResults=max_results,
    ).execute()

    messages = results.get("messages", [])
    parsed = []

    for msg_meta in messages:
        msg = gmail_svc.users().messages().get(
            userId="me", id=msg_meta["id"], format="full"
        ).execute()
        parsed.append(_parse_message(msg))

    return parsed


def _parse_message(msg):
    """Extract useful fields from a Gmail message."""
    import base64
    import re

    headers = {h["name"].lower(): h["value"] for h in msg["payload"]["headers"]}

    # Get body (prefer text/plain, fall back to text/html stripped)
    body = _extract_body(msg["payload"])

    # Strip forwarded messages but keep the latest reply body intact
    body = re.split(r'------+ ?Forwarded message', body, flags=re.IGNORECASE)[0]
    body = body.strip()

    return {
        "gmail_msg_id": msg["id"],
        "thread_id": msg["threadId"],
        "from": headers.get("from", ""),
        "subject": headers.get("subject", ""),
        "body": body,
        "message_id_header": headers.get("message-id", ""),
        "references": headers.get("references", ""),
    }


def _extract_body(payload):
    """Recursively extract text body from Gmail payload."""
    import base64
    import re

    if payload.get("mimeType") == "text/plain" and payload.get("body", {}).get("data"):
        return base64.urlsafe_b64decode(payload["body"]["data"]).decode("utf-8", errors="replace")

    parts = payload.get("parts", [])

    # Try text/plain first
    for part in parts:
        if part.get("mimeType") == "text/plain" and part.get("body", {}).get("data"):
            return base64.urlsafe_b64decode(part["body"]["data"]).decode("utf-8", errors="replace")

    # Fall back to text/html, strip tags
    for part in parts:
        if part.get("mimeType") == "text/html" and part.get("body", {}).get("data"):
            html = base64.urlsafe_b64decode(part["body"]["data"]).decode("utf-8", errors="replace")
            # Strip gmail_quote and blockquote before tag stripping
            html = re.split(r'<div[^>]*class=["\']gmail_quote["\']', html, flags=re.IGNORECASE)[0]
            html = re.split(r'<blockquote', html, flags=re.IGNORECASE)[0]
            text = re.sub(r'<[^>]+>', ' ', html)
            text = re.sub(r'&nbsp;', ' ', text)
            text = re.sub(r'&amp;', '&', text)
            text = re.sub(r'&lt;', '<', text)
            text = re.sub(r'&gt;', '>', text)
            text = re.sub(r'\s+', ' ', text).strip()
            return text

    # Recurse into multipart
    for part in parts:
        result = _extract_body(part)
        if result:
            return result

    return ""


def send_gmail_reply(gmail_svc, original, reply_body):
    """Send a threaded reply to an email. Disabled unless ENABLE_EMAIL_SEND=true."""
    if not email_send_enabled():
        raise RuntimeError("EMAIL_SEND_DISABLED: set ENABLE_EMAIL_SEND=true to allow real email sending")
    import base64
    from email.mime.text import MIMEText

    to = original["from"]
    subject = original["subject"]
    if not subject.lower().startswith("re:"):
        subject = f"Re: {subject}"

    msg_id_header = original["message_id_header"]
    references = original.get("references", "")

    mime = MIMEText(reply_body)
    mime["To"] = to
    mime["Subject"] = subject
    if msg_id_header:
        mime["In-Reply-To"] = msg_id_header
        mime["References"] = f"{references} {msg_id_header}".strip()

    raw = base64.urlsafe_b64encode(mime.as_bytes()).decode()

    gmail_svc.users().messages().send(
        userId="me",
        body={"raw": raw, "threadId": original["thread_id"]},
    ).execute()


def fetch_gmail_thread(gmail_svc, thread_id):
    """Fetch all messages in a Gmail thread, oldest first. Returns list of {role, body}."""
    try:
        thread = gmail_svc.users().threads().get(
            userId="me", id=thread_id, format="full"
        ).execute()
        messages = thread.get("messages", [])
        result = []
        for msg in messages:
            headers = {h["name"].lower(): h["value"] for h in msg["payload"]["headers"]}
            body = _extract_body(msg["payload"]).strip()
            # Determine role: SENT label = us, otherwise = them
            label_ids = msg.get("labelIds", [])
            role = "us" if "SENT" in label_ids else "them"
            if body:
                result.append({"role": role, "body": body[:1500]})
        return result
    except Exception:
        return []


def analyze_thread_for_follow_up(gmail_svc, thread_id):
    """Return (we_spoke_last, max_sent_internal_ms) from Gmail thread metadata.

    we_spoke_last: True if the newest message in the thread is ours (SENT label).
    max_sent_internal_ms: largest internalDate among messages with SENT (ms since epoch).
    """
    try:
        thread = gmail_svc.users().threads().get(
            userId="me", id=thread_id, format="metadata"
        ).execute()
    except Exception:
        return False, None

    messages = thread.get("messages", [])
    if not messages:
        return False, None

    sorted_msgs = sorted(messages, key=lambda m: int(m.get("internalDate", 0)))
    last = sorted_msgs[-1]
    we_spoke_last = "SENT" in last.get("labelIds", [])

    max_sent = None
    for m in sorted_msgs:
        if "SENT" in m.get("labelIds", []):
            ms = int(m.get("internalDate", 0))
            max_sent = ms if max_sent is None else max(max_sent, ms)

    return we_spoke_last, max_sent


def _parse_sheet_datetime_ms(value, default_tz):
    """Parse ISO datetime from sheet to UTC ms; None if missing or invalid."""
    from datetime import datetime

    if not value or not str(value).strip():
        return None
    s = str(value).strip()
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=default_tz)
        return int(dt.timestamp() * 1000)
    except Exception:
        return None


def effective_last_outbound_ms(row, cst, max_sent_internal_ms=None):
    """Latest touch: max(sent_at, last_follow_up_at, optional newest SENT in Gmail).

    When max_sent_internal_ms is supplied (from analyze_thread_for_follow_up), manual
    Gmail sends in the thread move the clock forward so we do not nudge too soon.
    """
    ms = None
    for key in ("sent_at", "last_follow_up_at"):
        t = _parse_sheet_datetime_ms(row.get(key, ""), cst)
        if t is not None:
            ms = t if ms is None else max(ms, t)
    if max_sent_internal_ms is not None:
        ms = (
            max_sent_internal_ms
            if ms is None
            else max(ms, max_sent_internal_ms)
        )
    return ms


def mark_as_read(gmail_svc, msg_id):
    """Remove UNREAD label from a message."""
    gmail_svc.users().messages().modify(
        userId="me",
        id=msg_id,
        body={"removeLabelIds": ["UNREAD"]},
    ).execute()


def get_gmail_label_map(gmail_svc):
    """Fetch all Gmail labels once. Returns {label_name_lower: label_id}."""
    result = gmail_svc.users().labels().list(userId="me").execute()
    return {label["name"].lower(): label["id"] for label in result.get("labels", [])}


def apply_category_label(gmail_svc, msg_id, category, label_map):
    """Apply the Gmail label matching this category, if it exists."""
    label_name = CATEGORY_LABEL_MAP.get(category)
    if not label_name:
        return
    label_id = label_map.get(label_name.lower())
    if not label_id:
        return
    gmail_svc.users().messages().modify(
        userId="me",
        id=msg_id,
        body={"addLabelIds": [label_id]},
    ).execute()


def keep_in_inbox(gmail_svc, msg_id):
    """Keep email in Primary inbox after auto-reply (removes Promotions/other category tabs)."""
    gmail_svc.users().messages().modify(
        userId="me",
        id=msg_id,
        body={
            "addLabelIds": ["INBOX"],
            "removeLabelIds": [
                "CATEGORY_PROMOTIONS",
                "CATEGORY_UPDATES",
                "CATEGORY_SOCIAL",
                "CATEGORY_FORUMS",
            ],
        },
    ).execute()


def _format_reputation_block(reputation):
    """Build an optional COMPANY CONTEXT block for LLM prompts.
    Returns "" when no reputation info, otherwise a 2-5 line context string."""
    if not reputation or not reputation.get("is_known"):
        return ""
    domain = reputation.get("domain", "")
    summary = reputation.get("summary", "")
    if not summary:
        return ""
    hp_marker = " [HIGH-PRIORITY BRAND]" if reputation.get("is_high_priority") else ""
    return f"\n\nCOMPANY CONTEXT for {domain}{hp_marker}:\n{summary[:500]}\n"


def _get_prior_quote_for_sender(sender_email, history):
    """Return the most recent quoted_price for any row from the same sender domain.

    Pricing rule: once a price has been quoted to a domain, the team never re-quotes
    a different number. Returns "" when no prior quote exists or domain can't be parsed.
    """
    if not sender_email or "@" not in sender_email:
        return ""
    sender_domain = sender_email.split("@", 1)[1].lower().strip()
    if not sender_domain:
        return ""
    prior = ""
    for row in history:
        row_addr = extract_email_addr(row.get("from", ""))
        if "@" not in row_addr:
            continue
        if row_addr.split("@", 1)[1].lower().strip() != sender_domain:
            continue
        qp = (row.get("quoted_price") or "").strip()
        if qp:
            prior = qp
    return prior


def _format_prior_quote_block(prior_quote):
    """Inject locked prior-quote into reply prompt. Returns "" when no prior quote."""
    if not prior_quote:
        return ""
    return (
        f"\n\nPRIOR_QUOTE: {prior_quote}\n"
        f"This domain has already been quoted {prior_quote}. Use this exact number "
        f"if pricing comes up. Never quote a different price.\n"
    )


def classify_email(email_dict, reputation=None):
    """Classify an email. Returns {category, sub_category, icp_score, icp_reason}.
    Optional reputation context (Phase 3) is injected into the prompt to improve
    ICP scoring on legitimate brands the LLM might not recognise from headers alone."""
    import os
    import json
    from openai import OpenAI

    client = OpenAI(
        api_key=os.environ["LLM_API_KEY"],
        base_url="https://openrouter.ai/api/v1",
    )

    rep_block = _format_reputation_block(reputation)

    user_prompt = f"""From: {email_dict['from']}
Subject: {email_dict['subject']}

Body:
{email_dict['body'][:2000]}{rep_block}

Classify this email. JSON only."""

    response = client.chat.completions.create(
        model=CLASSIFY_MODEL,
        max_tokens=100,
        messages=[
            {"role": "system", "content": CLASSIFY_SYSTEM},
            {"role": "user", "content": user_prompt},
        ],
    )

    raw = response.choices[0].message.content.strip()
    raw = raw.replace("```json", "").replace("```", "").strip()

    try:
        parsed = json.loads(raw)
        return {
            "category": parsed.get("category", "Other"),
            "sub_category": parsed.get("sub_category", "N/A"),
            "icp_score": int(parsed.get("icp_score", 5)),
            "icp_reason": parsed.get("icp_reason", ""),
        }
    except (json.JSONDecodeError, ValueError):
        return {"category": "Other", "sub_category": "N/A", "icp_score": 5, "icp_reason": ""}


def _call_openrouter_json(model, system, user_prompt, max_tokens):
    """Single JSON call to OpenRouter. Returns (parsed_dict, raw_string).
    parsed_dict is {} on JSON parse failure; raw_string always contains the model output."""
    import os
    import json
    from openai import OpenAI

    client = OpenAI(
        api_key=os.environ["LLM_API_KEY"],
        base_url="https://openrouter.ai/api/v1",
    )
    response = client.chat.completions.create(
        model=model,
        max_tokens=max_tokens,
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": user_prompt},
        ],
    )
    raw = response.choices[0].message.content.strip()
    raw_clean = raw.replace("```json", "").replace("```", "").strip()
    try:
        return json.loads(raw_clean), raw
    except (json.JSONDecodeError, ValueError):
        return {}, raw


def generate_reply(email_dict, history, is_off_hours, gmail_thread=None, reputation=None):
    """Generate a reply for a collab email. Returns {reply_text, action, quoted_price, escalation_reason}.

    Production reply uses REPLY_MODEL. When REPLY_SHADOW_COMPARE=True, also calls
    CLASSIFY_MODEL and posts both replies side-by-side to Telegram so the operator can
    compare quality before fully committing.

    Optional reputation context (Phase 3) is injected so the model can adjust tone
    and specificity when replying to a known brand vs an unknown sender.
    """
    system = REPLY_SYSTEM_OFFHOURS if is_off_hours else REPLY_SYSTEM_BUSINESS

    # Build full Gmail thread context (most reliable — actual conversation)
    thread_section = ""
    if gmail_thread and len(gmail_thread) > 1:
        thread_section = "FULL EMAIL THREAD (oldest to newest):\n"
        for i, msg in enumerate(gmail_thread, 1):
            speaker = "US (our team)" if msg["role"] == "us" else "THEM"
            thread_section += f"\n[Message {i} — {speaker}]:\n{msg['body']}\n"
        thread_section += "\nThe latest message above is what you are replying to now.\n"

    body_section = thread_section if thread_section else f"Body:\n{email_dict['body'][:3000]}"
    rep_block = _format_reputation_block(reputation)
    sender_addr = extract_email_addr(email_dict.get("from", ""))
    prior_quote = _get_prior_quote_for_sender(sender_addr, history or [])
    prior_block = _format_prior_quote_block(prior_quote)

    user_prompt = f"""Email from: {email_dict['from']}
Subject: {email_dict['subject']}
Sub-category: {email_dict.get('sub_category', 'N/A')}

{body_section}{rep_block}{prior_block}

Generate a reply. JSON only."""

    parsed, raw = _call_openrouter_json(REPLY_MODEL, system, user_prompt, max_tokens=400)
    result = {
        "reply_text": parsed.get("reply_text", ""),
        "action": parsed.get("action", "escalate"),
        "quoted_price": parsed.get("quoted_price", ""),
        "escalation_reason": parsed.get("escalation_reason", "JSON parse error — manual review needed") if not parsed else parsed.get("escalation_reason", ""),
    }

    # Shadow A/B: also call the old model and Telegram both for comparison.
    # Failure here must NEVER affect the production reply.
    if REPLY_SHADOW_COMPARE:
        try:
            shadow_parsed, _ = _call_openrouter_json(CLASSIFY_MODEL, system, user_prompt, max_tokens=400)
            _send_shadow_compare(
                email_dict,
                production_model=REPLY_MODEL,
                production_reply=result.get("reply_text", ""),
                production_action=result.get("action", ""),
                shadow_model=CLASSIFY_MODEL,
                shadow_reply=shadow_parsed.get("reply_text", ""),
                shadow_action=shadow_parsed.get("action", ""),
            )
        except Exception as e:
            print(f"Shadow compare failed (non-fatal): {e}")

    return result


def email_html_to_plain_text(raw):
    """Strip HTML tags for Telegram / LLM snippets."""
    import re
    from html import unescape

    if not raw:
        return ""
    t = unescape(str(raw))
    t = re.sub(r"(?is)<script.*?>.*?</script>", " ", t)
    t = re.sub(r"(?is)<style.*?>.*?</style>", " ", t)
    t = re.sub(r"(?is)<br\s*/?>", "\n", t)
    t = re.sub(r"<[^>]+>", " ", t)
    t = re.sub(r"[ \t]+", " ", t)
    t = re.sub(r"\n{3,}", "\n\n", t)
    return t.strip()


def format_thread_transcript_for_followup(gmail_thread, max_total=14000):
    if not gmail_thread:
        return ""
    parts = []
    for m in gmail_thread:
        label = "Us" if m.get("role") == "us" else "Them"
        body = (m.get("body") or "").strip()
        if body:
            parts.append(f"{label}: {body}")
    return "\n\n".join(parts)[:max_total]


def generate_follow_up_nudge(row_dict, stage, thread_transcript):
    """Generate follow-up body. stage 1-4 (4=breakup). thread_transcript from Gmail."""
    import os
    import json
    from openai import OpenAI

    client = OpenAI(
        api_key=os.environ["LLM_API_KEY"],
        base_url="https://openrouter.ai/api/v1",
    )

    body_preview = email_html_to_plain_text(row_dict.get("body_preview") or "")[:1500]
    draft = email_html_to_plain_text(row_dict.get("draft_reply") or "")[:2000]
    transcript = (thread_transcript or "").strip() or body_preview
    user_prompt = f"""Follow-up stage: {stage} (1-4; 4 = final breakup).

Subject: {row_dict.get('subject', '')}

THREAD TRANSCRIPT (oldest first):
{transcript}

Their latest preview (may overlap): {body_preview}

Our last reply (what we sent): {draft}

Last action tag: {row_dict.get('action', '')}

JSON only."""

    response = client.chat.completions.create(
        model=REPLY_MODEL,
        max_tokens=350 if stage >= 4 else 300,
        messages=[
            {"role": "system", "content": FOLLOWUP_NUDGE_SYSTEM},
            {"role": "user", "content": user_prompt},
        ],
    )

    raw = response.choices[0].message.content.strip()
    raw = raw.replace("```json", "").replace("```", "").strip()

    try:
        parsed = json.loads(raw)
        return (parsed.get("nudge_text") or "").strip()
    except json.JSONDecodeError:
        return ""


def is_off_hours():
    """Check if current time is off-hours (10 PM - 6 AM Chicago time, DST-aware)."""
    from datetime import datetime
    from zoneinfo import ZoneInfo

    chicago = ZoneInfo("America/Chicago")
    now = datetime.now(chicago)
    hour = now.hour
    return hour >= 22 or hour < 6


def email_send_enabled():
    """Single kill switch for every path that could send email."""
    return os.environ.get("ENABLE_EMAIL_SEND", "false").lower() == "true"


def extract_email_addr(from_field):
    """Extract just the email address from a 'Name <email>' string."""
    from email.utils import parseaddr
    _, addr = parseaddr(from_field)
    return addr.lower() if addr else from_field.lower()


def detect_china_signal(email_dict):
    """China / TikTok pre-LLM filter (Fix F).

    Returns:
        None if no signal,
        ("CN-AI", reason) if known legit Chinese AI lab (still flag, softer tag),
        ("CN-FLAG", reason) if generic China / TikTok signal (skip auto-reply).
    """
    from_field = (email_dict.get("from") or "")
    body = (email_dict.get("body") or "")
    subject = (email_dict.get("subject") or "")

    addr = extract_email_addr(from_field)
    domain = addr.split("@", 1)[1] if "@" in addr else ""

    if domain and any(domain == d or domain.endswith("." + d) for d in CN_AI_ALLOWLIST):
        return ("CN-AI", f"Known Chinese AI lab domain: {domain}")

    if domain.endswith(CN_DOMAIN_HINTS):
        return ("CN-FLAG", f"Sender domain ends in .cn: {domain}")

    domain_lower = domain.lower()
    for kw in CN_DOMAIN_KEYWORDS:
        if kw in domain_lower:
            return ("CN-FLAG", f"Sender domain contains '{kw}': {domain}")

    haystack = (subject + " " + body[:2000]).lower()
    for kw in CN_BODY_KEYWORDS:
        if kw in haystack:
            return ("CN-FLAG", f"Email mentions '{kw}'")

    name_part = from_field.split("<", 1)[0]
    for ch in name_part:
        cp = ord(ch)
        if 0x4E00 <= cp <= 0x9FFF or 0x3400 <= cp <= 0x4DBF:
            return ("CN-FLAG", f"Sender display name contains CJK characters")

    return None


def lookup_company_reputation(email_dict):
    """Phase 3: look up sender domain via Tavily, return company context dict.

    Returns dict with keys:
        domain        -- the looked-up domain (or "" if skipped)
        is_known      -- True if the search returned solid results
        is_high_priority -- True if the brand looks well-known / big
        summary       -- 1-2 line summary to inject into prompts ("" if none)
        skipped_reason -- why we didn't look up (e.g. "generic_email", "cached_miss")

    Soft-fails: Tavily errors NEVER block email processing -- returns an empty
    context and processing continues with the existing classify/reply prompts.
    """
    import os
    import time
    import json

    addr = extract_email_addr(email_dict.get("from", ""))
    domain = addr.split("@", 1)[1] if "@" in addr else ""
    domain = domain.lower().strip()

    empty = {
        "domain": domain, "is_known": False, "is_high_priority": False,
        "summary": "", "skipped_reason": "",
    }

    if not domain:
        empty["skipped_reason"] = "no_domain"
        return empty
    if domain in GENERIC_DOMAINS:
        empty["skipped_reason"] = "generic_email"
        return empty
    if domain in PLATFORM_DOMAINS:
        empty["skipped_reason"] = "platform_email"
        return empty

    cache_key = f"rep:{domain}"
    try:
        cached = reputation_cache.get(cache_key)
    except Exception:
        cached = None

    now = int(time.time())
    if cached and isinstance(cached, dict):
        cached_at = int(cached.get("cached_at", 0))
        if now - cached_at < REPUTATION_CACHE_TTL_SECONDS:
            cached["from_cache"] = True
            return cached

    # --- Tavily attempt (one call, never retried) ---
    answer = ""
    results = []
    big_signal_sources = (
        "wikipedia.org", "crunchbase.com", "techcrunch.com", "forbes.com",
        "bloomberg.com", "ycombinator.com", "producthunt.com", "g2.com",
    )
    tavily_status = "skipped"
    api_key = os.environ.get("TAVILY_API_KEY")
    if api_key:
        try:
            import requests
            resp = requests.post(
                "https://api.tavily.com/search",
                json={
                    "api_key": api_key,
                    "query": f"{domain} company products funding employees notable customers",
                    "search_depth": "basic",
                    "max_results": 5,
                    "include_answer": True,
                },
                timeout=REPUTATION_TIMEOUT_SECONDS,
            )
            if resp.status_code == 200:
                data = resp.json()
                answer = (data.get("answer") or "").strip()
                results = data.get("results") or []
                tavily_status = "ok" if (answer or results) else "empty"
            else:
                tavily_status = f"http_{resp.status_code}"
        except Exception as e:
            print(f"Tavily lookup failed for {domain}: {e}")
            tavily_status = "error"

    # --- Perplexity fallback (one call, never retried) ---
    # Trigger when Tavily failed, was skipped, returned empty, or summary too thin.
    needs_fallback = tavily_status != "ok" or len(answer) < PERPLEXITY_FALLBACK_MIN_CHARS
    perplexity_status = "skipped"
    perplexity_summary = ""
    if needs_fallback:
        perplexity_summary, perplexity_status = _perplexity_reputation_fallback(domain)

    # --- Merge: prefer Tavily answer when present, append Perplexity if it adds signal ---
    if perplexity_summary and len(perplexity_summary) > len(answer):
        summary_source = perplexity_summary
    elif answer:
        summary_source = answer
    elif results:
        summary_source = (results[0].get("content") or "")
    else:
        summary_source = ""

    if not summary_source.strip():
        empty["skipped_reason"] = f"tavily_{tavily_status}_perplexity_{perplexity_status}"
        try:
            reputation_cache[cache_key] = {**empty, "cached_at": now}
        except Exception:
            pass
        return empty

    big_source_hits = sum(
        1 for r in results
        if any(src in (r.get("url") or "").lower() for src in big_signal_sources)
    )
    summary = summary_source[:600]
    is_high_priority = (
        (len(summary) > 120 and big_source_hits >= 1)
        or big_source_hits >= 2
        or (perplexity_status == "ok" and len(perplexity_summary) > 250)
    )

    record = {
        "domain": domain,
        "is_known": True,
        "is_high_priority": is_high_priority,
        "summary": summary,
        "skipped_reason": "",
        "cached_at": now,
        "big_source_hits": big_source_hits,
        "tavily_status": tavily_status,
        "perplexity_status": perplexity_status,
    }
    try:
        reputation_cache[cache_key] = record
    except Exception as e:
        print(f"Reputation cache write failed: {e}")
    return record


def _perplexity_reputation_fallback(domain):
    """One Perplexity call via OpenRouter. Returns (summary_str, status_str).
    Never retried. Soft-fails to ("", error_status) so reputation lookup degrades cleanly.
    """
    import os
    from openai import OpenAI

    api_key = os.environ.get("LLM_API_KEY")
    if not api_key:
        return "", "no_openrouter_key"
    try:
        client = OpenAI(api_key=api_key, base_url="https://openrouter.ai/api/v1")
        resp = client.chat.completions.create(
            model=PERPLEXITY_FALLBACK_MODEL,
            max_tokens=300,
            timeout=PERPLEXITY_TIMEOUT_SECONDS,
            messages=[
                {
                    "role": "system",
                    "content": "You are a research assistant. Given a company domain, return a 3-5 sentence factual summary covering: what they do, products, rough size (employees / funding / known customers), and whether they are a well-known brand. If the company cannot be found, reply exactly: NOT_FOUND. No preamble.",
                },
                {"role": "user", "content": f"Domain: {domain}"},
            ],
        )
        text = (resp.choices[0].message.content or "").strip()
        if not text or text.upper().startswith("NOT_FOUND"):
            return "", "not_found"
        return text[:600], "ok"
    except Exception as e:
        print(f"Perplexity fallback failed for {domain}: {e}")
        return "", "error"


def is_known_collab_thread(thread_id, all_rows):
    """Known-thread bypass (Fix A).

    Returns True if this thread already has at least one row classified as Collab
    that we engaged with. Used to skip the ICP / Spam re-classification on follow-up
    messages -- a short reply like "thanks, what's the timeline?" can score low and
    get silently dropped otherwise.
    """
    if not thread_id:
        return False
    engaged_statuses = {"sent", "pending_review", "editing", "needs_human"}
    for row in all_rows:
        if row.get("thread_id") != thread_id:
            continue
        if row.get("category") != "Collab":
            continue
        if (row.get("status") or "") in engaged_statuses:
            return True
    return False


# --- Sheet Operations ---

def _sheet_col_letter(idx):
    """Zero-based column index to A1 notation (supports beyond column Z)."""
    letters = ""
    idx += 1
    while idx:
        idx, rem = divmod(idx - 1, 26)
        letters = chr(65 + rem) + letters
    return letters


def sheet_get_all_rows():
    """Fetch all rows from mail_db as list of dicts."""
    svc = get_sheets_service()
    result = svc.spreadsheets().values().get(
        spreadsheetId=SHEET_ID,
        range=f"{TAB}!A:AA",
    ).execute()
    rows = result.get("values", [])
    if len(rows) < 2:
        return []
    headers = rows[0]
    return [
        dict(zip(headers, row + [""] * (len(headers) - len(row))))
        for row in rows[1:]
    ]


def sheet_append_row(row_dict):
    """Append a new row to mail_db."""
    svc = get_sheets_service()
    values = [[row_dict.get(col, "") for col in COLUMNS]]
    svc.spreadsheets().values().append(
        spreadsheetId=SHEET_ID,
        range=f"{TAB}!A:AA",
        valueInputOption="USER_ENTERED",
        insertDataOption="INSERT_ROWS",
        body={"values": values},
    ).execute()


def sheet_update_cell(all_rows, gmail_msg_id, col_name, value):
    """Update a specific cell by gmail_msg_id and column name."""
    col_idx = COLUMNS.index(col_name)
    col_letter = _sheet_col_letter(col_idx)

    for i, row in enumerate(all_rows):
        if row.get("email_id") == gmail_msg_id:
            row_num = i + 2  # 1-indexed, skip header
            svc = get_sheets_service()
            svc.spreadsheets().values().update(
                spreadsheetId=SHEET_ID,
                range=f"{TAB}!{col_letter}{row_num}",
                valueInputOption="USER_ENTERED",
                body={"values": [[value]]},
            ).execute()
            return True
    return False


def sheet_update_row(all_rows, gmail_msg_id, updates):
    """Update multiple columns for a row. updates = {col_name: value}."""
    for col_name, value in updates.items():
        sheet_update_cell(all_rows, gmail_msg_id, col_name, value)


def _telegram_send_message(html_text, reply_markup=None):
    """POST one Telegram message (HTML). Returns message_id."""
    import os
    import json
    import urllib.request

    token = os.environ["TELEGRAM_BOT_TOKEN"]
    chat_id = os.environ["TELEGRAM_CHAT_ID"]
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = {
        "chat_id": chat_id,
        "text": html_text[:4096],
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }
    if reply_markup:
        payload["reply_markup"] = reply_markup
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    try:
        resp = urllib.request.urlopen(req)
        result = json.loads(resp.read())
        return result.get("result", {}).get("message_id")
    except Exception:
        return None


def send_telegram_sequence(html_parts, reply_markup=None):
    mid = None
    n = len(html_parts)
    for i, part in enumerate(html_parts):
        last = i == n - 1
        mid = _telegram_send_message(part[:4096], reply_markup if last else None)
    return mid


# --- Error Alerting ---

def _send_error_alert(step: str, e: Exception, tb: str):
    """Send a structured Telegram error alert with traceback tail, exception type, and timestamp."""
    from datetime import datetime
    from zoneinfo import ZoneInfo

    now = datetime.now(ZoneInfo("America/Chicago")).strftime("%Y-%m-%d %H:%M CDT")
    exc_type = type(e).__name__

    # Take the last 20 lines of the traceback — that's where the actual failure is.
    # The top of a traceback is framework boilerplate; the bottom is the problem.
    tb_lines = [l for l in tb.strip().splitlines() if l.strip()]
    tb_tail = "\n".join(tb_lines[-20:])

    msg = (
        f"<b>PERSONAL COLLAB MANAGER — {step.upper()}</b>\n\n"
        f"<b>Time:</b> {now}\n"
        f"<b>Error type:</b> <code>{exc_type}</code>\n"
        f"<b>Message:</b> <code>{str(e)[:200]}</code>\n\n"
        f"<b>Where it failed (traceback tail):</b>\n"
        f"<pre>{tb_tail[:1800]}</pre>"
    )
    try:
        send_telegram(msg)
    except Exception:
        pass  # If Telegram itself is broken, Modal logs still have the full traceback


# --- Telegram ---

def send_telegram(text, reply_markup=None):
    """Send a Telegram message. Returns message_id."""
    return _telegram_send_message(text[:4096], reply_markup)


def answer_callback(callback_query_id, text):
    """Answer a Telegram callback query."""
    import os
    import json
    import urllib.request

    token = os.environ["TELEGRAM_BOT_TOKEN"]
    url = f"https://api.telegram.org/bot{token}/answerCallbackQuery"
    payload = {"callback_query_id": callback_query_id, "text": text}
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    try:
        urllib.request.urlopen(req)
    except Exception:
        pass


def edit_telegram_message(message_id, text, reply_markup=None):
    """Edit a Telegram message (remove buttons after action)."""
    import os
    import json
    import urllib.request

    token = os.environ["TELEGRAM_BOT_TOKEN"]
    chat_id = os.environ["TELEGRAM_CHAT_ID"]
    url = f"https://api.telegram.org/bot{token}/editMessageText"
    payload = {
        "chat_id": chat_id,
        "message_id": message_id,
        "text": text[:4096],
        "parse_mode": "HTML",
    }
    if reply_markup:
        payload["reply_markup"] = reply_markup
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    try:
        urllib.request.urlopen(req)
    except Exception:
        pass


def send_telegram_draft(email_dict, draft_reply, action, quoted_price="", escalation_reason=""):
    """Send a Telegram alert with inline keyboard. Long bodies split across messages."""
    import html

    from_addr = html.escape(email_dict["from"])
    subject = html.escape(email_dict["subject"] or "(no subject)")
    body_plain = email_html_to_plain_text(email_dict.get("body") or "")
    body_esc = html.escape(body_plain)
    draft_plain = email_html_to_plain_text(draft_reply or "")
    draft_escaped = html.escape(draft_plain)
    gmail_id = email_dict["gmail_msg_id"]

    if action == "escalate":
        reason_text = html.escape(escalation_reason) if escalation_reason else "Flagged for review"
        header = f"<b>Needs Your Review</b>\n<b>Reason:</b> {reason_text}"
    elif (action or "").startswith("follow_up"):
        header = f"<b>Follow-up draft</b>\n<b>Action:</b> <code>{html.escape(action)}</code>"
    else:
        header = "<b>New Collab Email</b>"

    meta = f"{header}\n\n<b>From:</b> {from_addr}\n<b>Subject:</b> {subject}\n\n"
    tail = ""
    if quoted_price:
        tail += f"\n<b>Quoted:</b> {html.escape(quoted_price)}"
    if action and action != "escalate" and not (action or "").startswith("follow_up"):
        tail += f"\n<b>Action:</b> {html.escape(action)}"

    draft_section = f"<b>Draft Reply:</b>\n<blockquote>{draft_escaped}</blockquote>\n{tail}"

    inner_max = 3200
    parts = []
    if len(body_esc) <= inner_max:
        parts.append(f"{meta}<b>Email:</b>\n<blockquote>{body_esc}</blockquote>\n\n{draft_section}")
    else:
        first_inner = body_esc[:inner_max]
        rest = body_esc[inner_max:]
        parts.append(f"{meta}<b>Email (part 1):</b>\n<blockquote>{first_inner}</blockquote>")
        part_num = 2
        while rest:
            chunk = rest[:inner_max]
            rest = rest[inner_max:]
            parts.append(
                f"<b>Email (part {part_num}):</b>\n<blockquote>{chunk}</blockquote>"
            )
            part_num += 1
        parts.append(draft_section)

    fixed = []
    for p in parts:
        if len(p) <= 4096:
            fixed.append(p)
            continue
        j = 0
        while j < len(p):
            fixed.append(p[j : j + 4000])
            j += 4000
    parts = fixed

    keyboard = {
        "inline_keyboard": [[
            {"text": "Send Reply", "callback_data": f"send:{gmail_id}"},
            {"text": "Edit", "callback_data": f"edit:{gmail_id}"},
            {"text": "Ignore", "callback_data": f"ignore:{gmail_id}"},
        ]]
    }

    return send_telegram_sequence(parts, reply_markup=keyboard)


def send_telegram_fyi(email_dict, action, reply_text, quoted_price=""):
    """Send a Telegram FYI after auto-sending a reply."""
    import html
    body_preview = html.escape(email_html_to_plain_text(email_dict.get("body", ""))[:1200])
    text = (
        f"<b>Auto-Replied ({html.escape(action)})</b>\n\n"
        f"<b>From:</b> {html.escape(email_dict['from'])}\n"
        f"<b>Subject:</b> {html.escape(email_dict['subject'] or '(no subject)')}\n\n"
        f"<b>Their email:</b>\n<blockquote>{body_preview}</blockquote>\n"
    )
    if quoted_price:
        text += f"\n<b>Quoted:</b> {html.escape(quoted_price)}\n"
    text += f"\n<b>Reply sent:</b>\n<blockquote>{html.escape(reply_text)}</blockquote>"
    send_telegram(text)


def _send_shadow_compare(email_dict, production_model, production_reply, production_action,
                         shadow_model, shadow_reply, shadow_action):
    """Fix G shadow A/B: post both model outputs side-by-side to Telegram.
    Lets the operator eyeball whether REPLY_MODEL is actually better than CLASSIFY_MODEL on real emails.
    Disable by setting REPLY_SHADOW_COMPARE = False once enough samples collected."""
    import html

    def _short_model(m):
        return m.split("/")[-1] if "/" in m else m

    text = (
        f"<b>MODEL COMPARE</b>\n"
        f"<b>From:</b> {html.escape(email_dict.get('from', ''))[:80]}\n"
        f"<b>Subject:</b> {html.escape(email_dict.get('subject', '(no subject)'))[:80]}\n\n"
        f"<b>PROD ({_short_model(production_model)}) [{html.escape(production_action or '?')}]:</b>\n"
        f"<blockquote>{html.escape(production_reply or '(empty)')[:1500]}</blockquote>\n\n"
        f"<b>SHADOW ({_short_model(shadow_model)}) [{html.escape(shadow_action or '?')}]:</b>\n"
        f"<blockquote>{html.escape(shadow_reply or '(empty)')[:1500]}</blockquote>\n\n"
        f"<i>Production reply (top) was sent. Shadow is logged for comparison only.</i>"
    )
    send_telegram(text)


def send_telegram_notification(email_dict, category):
    """Send a simple notification for non-collab emails (no Send/Edit/Ignore; collab-only)."""
    import html

    body = email_dict.get("body") or ""
    body_plain = email_html_to_plain_text(body)
    limit = TELEGRAM_NON_COLLAB_BODY_MAX
    truncated = len(body_plain) > limit
    body_shown = body_plain[:limit]
    tail = (
        "\n\n<i>(Body truncated here. Open Gmail for the full message.)</i>"
        if truncated
        else ""
    )

    text = (
        f"<b>[{html.escape(category)}]</b> New email\n\n"
        f"<b>From:</b> {html.escape(email_dict['from'])}\n"
        f"<b>Subject:</b> {html.escape(email_dict['subject'] or '(no subject)')}\n\n"
        f"<b>Email:</b>\n<blockquote>{html.escape(body_shown)}</blockquote>{tail}"
    )
    send_telegram(text)


# --- Core Processing Logic ---

def _process_emails_logic():
    """Main processing loop. Called by cron and manual trigger."""
    from datetime import datetime
    from zoneinfo import ZoneInfo

    cst = ZoneInfo("America/Chicago")
    now_iso = datetime.now(cst).isoformat()

    try:
        gmail_svc = get_gmail_service()
    except Exception as e:
        import traceback
        _send_error_alert("GMAIL AUTH FAILED", e, traceback.format_exc())
        raise

    try:
        emails = fetch_unread_emails(gmail_svc)
    except Exception as e:
        import traceback
        _send_error_alert("GMAIL FETCH FAILED", e, traceback.format_exc())
        raise

    if not emails:
        return {"processed": 0, "message": "No emails in last 2 hours"}

    # Load sheet data once for dedup + history
    all_rows = []
    try:
        all_rows = sheet_get_all_rows()
    except Exception as e:
        send_telegram(f"<b>WARNING:</b> Could not read Sheet: {e}\nProcessing emails without dedup.")

    # Fetch Gmail label map once for the whole run
    label_map = {}
    try:
        label_map = get_gmail_label_map(gmail_svc)
    except Exception:
        pass

    existing_ids = {row.get("email_id", "") for row in all_rows}
    off_hours = is_off_hours()
    results = []

    for email in emails:
        gmail_id = email["gmail_msg_id"]
        try:
            # Dedup check
            if gmail_id in existing_ids:
                mark_as_read(gmail_svc, gmail_id)
                results.append({"id": gmail_id, "status": "skipped_duplicate"})
                continue

            # Fix F: China / TikTok pre-LLM filter -- never auto-reply, always Telegram.
            cn_signal = detect_china_signal(email)
            if cn_signal is not None:
                tag, reason = cn_signal
                mark_as_read(gmail_svc, gmail_id)
                apply_category_label(gmail_svc, gmail_id, "Collab", label_map)
                _safe_sheet_append(
                    email, "Collab", "CN_Flagged", "escalate",
                    "", "", "pending_review", now_iso,
                    icp_score="",
                    icp_reason="",
                )
                send_telegram_draft(
                    email,
                    draft_reply="(no draft -- China/TikTok flag, manual review only)",
                    action="escalate",
                    quoted_price="",
                    escalation_reason=f"[{tag}] {reason}",
                )
                results.append({"id": gmail_id, "status": f"cn_flagged_{tag}"})
                continue

            # Phase 3: Tavily reputation lookup (cached per domain).
            # Soft-fails to empty context on any error -- never blocks processing.
            reputation = lookup_company_reputation(email)

            # Fix A: Known-thread bypass -- skip ICP/Spam gates on follow-up messages
            # in threads we've already engaged with as Collab.
            known_thread = is_known_collab_thread(email.get("thread_id"), all_rows)

            if known_thread:
                category = "Collab"
                sub_category = "Follow_Up"
                icp_score = 10
                icp_reason = "Known Collab thread (bypassed re-classification)"
            else:
                classification = classify_email(email, reputation=reputation)
                category = classification["category"]
                sub_category = classification["sub_category"]
                icp_score = classification["icp_score"]
                icp_reason = classification["icp_reason"]
            email["sub_category"] = sub_category

            # Route non-collab emails (only reachable when not a known thread)
            if category == "Spam/Irrelevant":
                mark_as_read(gmail_svc, gmail_id)
                _safe_sheet_append(email, category, sub_category, "", "", "", "ignored", now_iso)
                results.append({"id": gmail_id, "status": "spam_ignored"})
                continue

            if category != "Collab":
                apply_category_label(gmail_svc, gmail_id, category, label_map)
                send_telegram_notification(email, category)
                mark_as_read(gmail_svc, gmail_id)
                _safe_sheet_append(email, category, sub_category, "", "", "", "notified", now_iso)
                results.append({"id": gmail_id, "status": f"notified_{category}"})
                continue

            # ICP gate — score 1-4 = no fit, notify and ignore
            if icp_score <= 4:
                mark_as_read(gmail_svc, gmail_id)
                _safe_sheet_append(
                    email, category, sub_category, "", "", "", "icp_rejected", now_iso,
                    icp_score=str(icp_score),
                    icp_reason=icp_reason or "",
                )
                sender_display = email["from"]
                subject_display = email.get("subject", "(no subject)")
                send_telegram(
                    f"<b>NO ICP FIT (score {icp_score}/10)</b>\n\n"
                    f"<b>From:</b> {sender_display}\n"
                    f"<b>Subject:</b> {subject_display}\n\n"
                    f"<b>Reason:</b> {icp_reason}\n\n"
                    f"No reply sent. Logged and ignored."
                )
                results.append({"id": gmail_id, "status": "icp_rejected"})
                continue

            # Collab email -- get conversation history + full Gmail thread
            sender_email = extract_email_addr(email["from"])
            history = [
                row for row in all_rows
                if extract_email_addr(row.get("from", "")) == sender_email
            ]

            # Fetch actual Gmail thread for full context
            gmail_thread = []
            if email.get("thread_id"):
                gmail_thread = fetch_gmail_thread(gmail_svc, email["thread_id"])

            # Hard escalation: pricing/media kit requests always go to human review
            MEDIA_KIT_KEYWORDS = ["media kit", "rate card", "rate sheet", "rates", "pricing", "quote", "how much", "what do you charge", "audience insights", "demographics", "analytics", "collaboration details"]
            body_lower = email["body"].lower()
            is_pricing_request = (
                sub_category == "Pricing_Inquiry"
                or any(kw in body_lower for kw in MEDIA_KIT_KEYWORDS)
            )

            reply_data = generate_reply(email, history, off_hours, gmail_thread=gmail_thread, reputation=reputation)
            if is_pricing_request:
                # Force escalation but keep the generated draft so human has a starting point
                reply_data["action"] = "escalate"
                reply_data["escalation_reason"] = "Pricing or media kit inquiry — needs your review"

            # Phase 3: high-priority brand override -- force human review even off-hours.
            # Big brands deserve a personal touch, not an auto-reply.
            if reputation.get("is_high_priority"):
                reply_data["action"] = "escalate"
                existing_reason = reply_data.get("escalation_reason", "")
                hp_reason = f"HIGH-PRIORITY brand ({reputation.get('domain', '?')}) -- review before sending"
                reply_data["escalation_reason"] = (
                    f"{hp_reason}. {existing_reason}".strip(". ") if existing_reason else hp_reason
                )

            reply_text = reply_data["reply_text"]
            action = reply_data["action"]
            quoted_price = reply_data["quoted_price"]
            escalation_reason = reply_data.get("escalation_reason", "")

            # Handle empty reply (LLM failure) -- escalate
            if not reply_text:
                action = "escalate"
                if not escalation_reason:
                    escalation_reason = "AI failed to generate a reply — manual review needed"

            if off_hours and action != "escalate" and not email_send_enabled():
                action = "escalate"
                escalation_reason = "Email sending is disabled by ENABLE_EMAIL_SEND=false"

            if off_hours and action != "escalate":
                # Fix D: log to sheet BEFORE sending Gmail. If sheet write fails,
                # _safe_sheet_append alerts via Telegram and we still send -- but
                # the audit trail is preserved. Old order silently lost rows when
                # the Sheets API hiccuped.
                sent_at = datetime.now(cst).isoformat()
                _safe_sheet_append(
                    email, category, sub_category, action,
                    reply_text, quoted_price, "sent", now_iso, sent_at,
                    icp_score=str(icp_score),
                    icp_reason=icp_reason or "",
                )
                send_gmail_reply(gmail_svc, email, reply_text)
                mark_as_read(gmail_svc, gmail_id)
                keep_in_inbox(gmail_svc, gmail_id)
                apply_category_label(gmail_svc, gmail_id, "Collab", label_map)
                send_telegram_fyi(email, action, reply_text, quoted_price)
                results.append({"id": gmail_id, "status": f"auto_sent_{action}"})

            else:
                # Business hours OR escalation -- send to Telegram for review
                status = "pending_review"
                mark_as_read(gmail_svc, gmail_id)
                apply_category_label(gmail_svc, gmail_id, "Collab", label_map)  # Apply CR label
                _safe_sheet_append(
                    email, category, sub_category, action,
                    reply_text, quoted_price, status, now_iso,
                    icp_score=str(icp_score),
                    icp_reason=icp_reason or "",
                )
                send_telegram_draft(email, reply_text, action, quoted_price, escalation_reason)
                results.append({"id": gmail_id, "status": status})

        except Exception as e:
            # Error isolation -- log and continue to next email
            error_msg = str(e)[:500]
            try:
                _safe_sheet_append(email, "Error", "", "", "", "", "error", now_iso)
            except Exception:
                pass
            try:
                send_telegram(f"<b>ERROR processing email</b>\n\nFrom: {email.get('from', '?')}\nSubject: {email.get('subject', '?')}\n\nError: {error_msg}")
            except Exception:
                pass
            try:
                mark_as_read(gmail_svc, gmail_id)
            except Exception:
                pass
            results.append({"id": gmail_id, "status": "error", "error": error_msg})

    return {"processed": len(results), "results": results}


def _follow_up_logic():
    """Draft-only follow-ups: eligible Collab threads get sheet + Telegram (same pattern as Replix template)."""
    import html
    from datetime import datetime
    from zoneinfo import ZoneInfo

    cst = ZoneInfo("America/Chicago")
    now = datetime.now(cst)
    now_ms = int(now.timestamp() * 1000)

    all_rows = sheet_get_all_rows()
    gmail_svc = get_gmail_service()

    candidates = []
    for row in all_rows:
        if row.get("category") != "Collab":
            continue
        if row.get("status") != "sent":
            continue
        row_action = (row.get("action") or "").strip()
        if row_action in ("declined", "escalate"):
            continue
        sub_cat = (row.get("sub_category") or "").strip()
        if sub_cat in FOLLOW_UP_SKIP_SUBCATEGORIES:
            continue
        icp_cell = (row.get("icp_score") or "").strip()
        if icp_cell:
            try:
                if int(float(icp_cell)) < 5:
                    continue
            except (ValueError, TypeError):
                pass
        thread_id = (row.get("thread_id") or "").strip()
        if not thread_id:
            continue
        try:
            fcount = int(row.get("follow_up_count") or 0)
        except ValueError:
            fcount = 0
        if fcount >= FOLLOW_UP_MAX_SENT:
            continue
        if not (row.get("sent_at") or "").strip():
            continue

        we_spoke_last, max_sent_ms = analyze_thread_for_follow_up(gmail_svc, thread_id)
        if not we_spoke_last:
            continue

        eff_ms = effective_last_outbound_ms(row, cst, max_sent_ms)
        if eff_ms is None:
            continue
        gap_days = FOLLOW_UP_GAP_DAYS[min(fcount, len(FOLLOW_UP_GAP_DAYS) - 1)]
        min_age_ms = gap_days * 86400 * 1000
        if now_ms - eff_ms < min_age_ms:
            continue

        candidates.append((eff_ms, row))

    candidates.sort(key=lambda x: x[0])
    to_process = candidates[:FOLLOW_UP_MAX_PER_RUN]

    if not to_process:
        return {"eligible": 0, "drafted": 0, "results": [], "message": "No eligible follow-ups"}

    results = []
    for _, row in to_process:
        email_id = row.get("email_id", "")
        thread_id = (row.get("thread_id") or "").strip()
        try:
            fcount = int(row.get("follow_up_count") or 0)
        except ValueError:
            fcount = 0
        next_stage = fcount + 1
        action_tag = FOLLOW_UP_ACTION_BY_STAGE.get(next_stage)
        if not action_tag:
            continue

        thread_msgs = fetch_gmail_thread(gmail_svc, thread_id)
        transcript = format_thread_transcript_for_followup(thread_msgs)
        nudge = generate_follow_up_nudge(row, next_stage, transcript)
        if not nudge:
            results.append({"email_id": email_id, "status": "skip_empty_nudge"})
            continue
        try:
            now_iso = now.isoformat()
            fresh_rows = sheet_get_all_rows()
            sheet_update_row(
                fresh_rows,
                email_id,
                {
                    "status": "pending_review",
                    "action": action_tag,
                    "draft_reply": nudge,
                    "last_follow_up_at": now_iso,
                },
            )
            transcript_plain = email_html_to_plain_text(transcript)
            send_telegram_draft(
                {
                    "gmail_msg_id": email_id,
                    "from": row.get("from", ""),
                    "subject": row.get("subject", ""),
                    "body": transcript_plain or row.get("body_preview", ""),
                },
                nudge,
                action_tag,
            )
            results.append({"email_id": email_id, "status": "follow_up_draft_ready"})
        except Exception as e:
            err = str(e)[:400]
            try:
                send_telegram(
                    f"<b>Follow-up draft FAILED</b>\n\n"
                    f"email_id: {email_id}\n"
                    f"Subject: {row.get('subject', '')}\n\n<code>{html.escape(err)}</code>"
                )
            except Exception:
                pass
            results.append({"email_id": email_id, "status": "error", "error": err})

    return {
        "eligible": len(candidates),
        "drafted": sum(1 for r in results if r.get("status") == "follow_up_draft_ready"),
        "results": results,
    }


STALE_DRAFT_REMIND_AFTER_HOURS = 2
STALE_DRAFT_AUTO_ARCHIVE_AFTER_HOURS = 72  # past 3 days = the operator already decided silently
STALE_DRAFT_REMINDER_LIMIT = 10


def _find_pending_stale_drafts(all_rows, now, cst):
    from datetime import datetime, timedelta

    remind_cutoff = now - timedelta(hours=STALE_DRAFT_REMIND_AFTER_HOURS)
    stuck = []
    for row in all_rows:
        if (row.get("status") or "") != "pending_review":
            continue
        rdt = _parse_sheet_datetime_ms(row.get("received_at", ""), cst)
        if rdt is None:
            continue
        rdt_dt = datetime.fromtimestamp(rdt / 1000, tz=cst)
        if rdt_dt > remind_cutoff:
            continue
        stuck.append((rdt_dt, row))
    stuck.sort(key=lambda x: x[0])
    return stuck[:STALE_DRAFT_REMINDER_LIMIT]


def _build_stale_drafts_message(stuck, archived, now):
    import html

    lines = [f"<b>STALE DRAFTS ({len(stuck)} pending)</b>\n"]
    buttons = []
    current_row = []

    for idx, (rdt_dt, row) in enumerate(stuck, 1):
        age_h = (now - rdt_dt).total_seconds() / 3600
        from_short = html.escape((row.get("from") or "")[:50])
        subj_short = html.escape((row.get("subject") or "(no subject)")[:60])
        action_tag = row.get("action") or "?"
        email_id = row.get("email_id") or ""
        lines.append(
            f"\n<b>#{idx} - {age_h:.0f}h ago</b> [{html.escape(action_tag)}]\n"
            f"From: {from_short}\n"
            f"Subj: {subj_short}"
        )
        callback_data = f"ignore_stale:{email_id}"
        if email_id and len(callback_data) <= 64:
            current_row.append({"text": f"Ignore #{idx}", "callback_data": callback_data})
        if len(current_row) == 2:
            buttons.append(current_row)
            current_row = []

    if current_row:
        buttons.append(current_row)
    buttons.append([{"text": "Ignore All Shown", "callback_data": "ignore_stale_all"}])

    if archived:
        lines.append(f"\n\nAuto-archived old drafts: {archived}")
    lines.append("\nTap Ignore to stop these from coming back.")
    return "\n".join(lines), {"inline_keyboard": buttons}


def _ignore_stale_drafts(all_rows, email_ids):
    ignored = []
    wanted = set(email_ids)
    for row in all_rows:
        email_id = row.get("email_id")
        if email_id not in wanted:
            continue
        if (row.get("status") or "") != "pending_review":
            continue
        sheet_update_row(all_rows, email_id, {"status": "ignored"})
        ignored.append(row)
    return ignored


def _format_ignored_stale_message(ignored):
    import html

    if not ignored:
        return "No pending stale drafts left to ignore."
    lines = [f"IGNORED {len(ignored)} stale draft(s)."]
    for row in ignored[:10]:
        lines.append(
            f"\n- {html.escape(row.get('subject') or '(no subject)')} "
            f"from {html.escape(row.get('from') or '?')}"
        )
    return "\n".join(lines)


def _stale_drafts_logic():
    """Fix B: re-ping Telegram for any pending_review row older than 2 hours,
    AND auto-archive anything past 72h so the cron can never nag forever.

    Why the auto-archive: in practice a draft that's sat unactioned for 3+ days
    has been decided silently (ghosted, closed offline, or just dead). Re-pinging
    forever just turns the alert into noise the operator ignores. Two passes:

      1. Auto-archive: flip any pending_review > 72h to `archived_unactioned`.
      2. Remind: ping Telegram for what's left (2h-72h window), capped at 10.
    """
    from datetime import datetime, timedelta
    from zoneinfo import ZoneInfo

    cst = ZoneInfo("America/Chicago")
    now = datetime.now(cst)
    archive_cutoff = now - timedelta(hours=STALE_DRAFT_AUTO_ARCHIVE_AFTER_HOURS)

    all_rows = sheet_get_all_rows()

    # Pass 1: auto-archive anything past the hard age cap.
    archived = 0
    for row in all_rows:
        if (row.get("status") or "") != "pending_review":
            continue
        rdt = _parse_sheet_datetime_ms(row.get("received_at", ""), cst)
        if rdt is None:
            continue
        rdt_dt = datetime.fromtimestamp(rdt / 1000, tz=cst)
        if rdt_dt < archive_cutoff:
            eid = row.get("email_id")
            if eid:
                sheet_update_row(all_rows, eid, {"status": "archived_unactioned"})
                row["status"] = "archived_unactioned"  # keep local view consistent
                archived += 1

    # Pass 2: ping Telegram for what's left in the 2h-72h window.
    stuck = _find_pending_stale_drafts(all_rows, now, cst)

    if not stuck:
        return {"stuck": 0, "archived": archived, "message": "No stale drafts"}

    text, keyboard = _build_stale_drafts_message(stuck, archived, now)
    send_telegram(text, reply_markup=keyboard)
    return {"stuck": len(stuck), "archived": archived, "message": "Reminder sent"}


def _audit_inbox_logic():
    """Fix E: daily catch-all -- find emails sitting in the inbox older than 6 hours
    that aren't in the sheet. Catches every silent drop including ones we haven't
    predicted (cron failures, MAX_EMAILS_PER_RUN overflow, classification crashes).
    """
    import html
    import time
    from datetime import datetime
    from zoneinfo import ZoneInfo

    cst = ZoneInfo("America/Chicago")
    now = datetime.now(cst)

    gmail_svc = get_gmail_service()
    all_rows = sheet_get_all_rows()
    sheet_ids = {row.get("email_id", "") for row in all_rows}

    # Older than 6h, newer than 7d (cap noise from old archived stuff)
    after_epoch = int(time.time()) - 7 * 86400
    before_epoch = int(time.time()) - 6 * 3600
    query = f"in:inbox after:{after_epoch} before:{before_epoch}"

    result = gmail_svc.users().messages().list(
        userId="me", q=query, maxResults=50,
    ).execute()
    msgs = result.get("messages", [])

    missing = []
    for m in msgs:
        if m["id"] in sheet_ids:
            continue
        full = gmail_svc.users().messages().get(
            userId="me", id=m["id"], format="metadata",
            metadataHeaders=["From", "Subject", "Date"],
        ).execute()
        headers = {h["name"].lower(): h["value"] for h in full["payload"]["headers"]}
        ms = int(full.get("internalDate", 0))
        dt = datetime.fromtimestamp(ms / 1000, tz=cst) if ms else None
        missing.append({
            "id": m["id"],
            "from": headers.get("from", "?"),
            "subject": headers.get("subject", "(no subject)"),
            "received": dt,
        })

    if not missing:
        return {"missing": 0, "message": "Inbox audit clean"}

    lines = [f"<b>INBOX AUDIT — {len(missing)} email(s) NOT in sheet</b>\n"]
    for item in missing[:15]:
        ago = ""
        if item["received"]:
            age_h = (now - item["received"]).total_seconds() / 3600
            ago = f"{age_h:.0f}h ago "
        lines.append(
            f"\n{ago}{html.escape(item['from'][:50])}\n"
            f"  {html.escape(item['subject'][:70])}"
        )
    if len(missing) > 15:
        lines.append(f"\n\n... and {len(missing) - 15} more")
    lines.append("\n\nThese were skipped by the cron. Investigate or process manually.")
    send_telegram("\n".join(lines))
    return {"missing": len(missing), "message": "Audit alert sent"}


def _safe_sheet_append(
    email,
    category,
    sub_category,
    action,
    draft_reply,
    quoted_price,
    status,
    received_at,
    sent_at="",
    icp_score="",
    icp_reason="",
):
    """Append a row to Sheet. Alerts on failure but does not raise (email processing continues)."""
    import traceback
    try:
        sheet_append_row({
            "email_id": email["gmail_msg_id"],
            "from": email["from"],
            "subject": email["subject"],
            "body_preview": email["body"][:500],
            "category": category,
            "sub_category": sub_category,
            "action": action,
            "draft_reply": draft_reply,
            "quoted_price": quoted_price,
            "status": status,
            "received_at": received_at,
            "sent_at": sent_at,
            "thread_id": email.get("thread_id", ""),
            "message_id_header": email.get("message_id_header", ""),
            "icp_score": str(icp_score) if icp_score not in ("", None) else "",
            "icp_reason": icp_reason or "",
        })
    except Exception as e:
        tb = traceback.format_exc()
        print(f"SHEET APPEND FAILED for {email.get('gmail_msg_id')}:\n{tb}")
        _send_error_alert(
            f"SHEET WRITE FAILED — email from {email.get('from', '?')[:60]} was processed but NOT saved to sheet",
            e, tb
        )


# --- Modal Functions ---

SECRETS = [modal.Secret.from_name(os.environ.get("MODAL_SECRET_NAME", "personal-collab-manager-env"))]



@app.function(image=image)
@modal.fastapi_endpoint(method="GET")
def health() -> dict:
    return {
        "status": "ok",
        "app": os.environ.get("MODAL_APP_NAME", "personal-collab-manager"),
        "email_sending_enabled": os.environ.get("ENABLE_EMAIL_SEND", "false").lower() == "true",
    }


@app.function(image=image, secrets=SECRETS, timeout=120)
@modal.fastapi_endpoint(method="POST")
def dry_run(data: dict | None = None, authorization: str = Header(None)) -> dict:
    expected = os.environ.get("API_AUTH_TOKEN")
    if not expected:
        raise HTTPException(status_code=500, detail="API_AUTH_TOKEN not configured")
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing authorization")
    if authorization.replace("Bearer ", "", 1) != expected:
        raise HTTPException(status_code=403, detail="Invalid token")
    return {
        "status": "dry_run_ok",
        "email_sending_enabled": os.environ.get("ENABLE_EMAIL_SEND", "false").lower() == "true",
        "message": "Modal deploy and bearer auth work. No Gmail or email sending was triggered.",
    }

@app.function(
    schedule=modal.Period(minutes=15),
    image=image,
    secrets=SECRETS,
    timeout=300,
)
def cron_process_emails():
    """Scheduled cron: process inbox emails every 15 minutes. Sends Telegram alert on any failure."""
    import traceback
    try:
        result = _process_emails_logic()
        print(f"Cron result: {result}")
        return result
    except Exception as e:
        tb = traceback.format_exc()
        print(f"CRON FAILURE:\n{tb}")
        _send_error_alert("CRON FAILURE — email processing did not run", e, tb)
        raise


@app.function(image=image, secrets=SECRETS, timeout=300)
@modal.fastapi_endpoint(method="POST")
def trigger_process(data: dict, authorization: str = Header(None)) -> dict:
    """Manual trigger. POST with Bearer auth. JSON body job=follow_ups runs follow-up nudges; default runs inbox processing."""
    import os

    expected = os.environ.get("API_AUTH_TOKEN")
    if not expected:
        raise HTTPException(status_code=500, detail="API_AUTH_TOKEN not configured")
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing authorization")
    if authorization.replace("Bearer ", "", 1) != expected:
        raise HTTPException(status_code=403, detail="Invalid token")

    job = (data or {}).get("job")
    if job == "follow_ups":
        return _follow_up_logic()
    if job == "stale_drafts":
        return _stale_drafts_logic()
    if job == "audit_inbox":
        return _audit_inbox_logic()

    return _process_emails_logic()


@app.function(
    schedule=modal.Period(hours=12),
    image=image,
    secrets=SECRETS,
    timeout=180,
)
def cron_follow_up_nudges():
    """Every 12h: draft follow-up nudges for eligible threads. Telegram alert on failure."""
    import traceback
    try:
        result = _follow_up_logic()
        print(f"Follow-up cron result: {result}")
        return result
    except Exception as e:
        tb = traceback.format_exc()
        print(f"FOLLOW-UP CRON FAILURE:\n{tb}")
        _send_error_alert("FOLLOW-UP CRON FAILURE — follow-up drafts did not run", e, tb)
        raise


@app.function(
    schedule=modal.Cron("0 14,21 * * *"),
    image=image,
    secrets=SECRETS,
    timeout=120,
)
def cron_stale_drafts():
    """Fix B: twice-daily reminder for pending_review rows older than 2 hours.

    Runs at 09:00 and 16:00 CDT (14:00, 21:00 UTC) -- catches morning + afternoon
    drafts that you might have scrolled past in Telegram.
    """
    import traceback
    try:
        result = _stale_drafts_logic()
        print(f"Stale drafts cron result: {result}")
        return result
    except Exception as e:
        tb = traceback.format_exc()
        print(f"STALE DRAFTS CRON FAILURE:\n{tb}")
        _send_error_alert("STALE DRAFTS CRON FAILURE — reminder did not run", e, tb)
        raise


@app.function(
    schedule=modal.Cron("0 13 * * *"),
    image=image,
    secrets=SECRETS,
    timeout=180,
)
def cron_audit_inbox():
    """Fix E: daily catch-all audit. Runs 08:00 CDT (13:00 UTC).

    Lists any inbox email older than 6h that isn't in the sheet -- catches
    silent drops the cron missed (overflow, classify crashes, label issues).
    """
    import traceback
    try:
        result = _audit_inbox_logic()
        print(f"Inbox audit cron result: {result}")
        return result
    except Exception as e:
        tb = traceback.format_exc()
        print(f"INBOX AUDIT CRON FAILURE:\n{tb}")
        _send_error_alert("INBOX AUDIT CRON FAILURE — daily audit did not run", e, tb)
        raise


# --- Phase 4: Gmail Pub/Sub push (instant reply) ---
#
# How this works once GCP infra is wired (see docs/GMAIL_PUSH_SETUP.md):
#   1. cron_renew_gmail_watch (daily) calls users.watch() to keep the Pub/Sub
#      subscription alive. Gmail invalidates watches after 7 days.
#   2. When a new email lands, Gmail publishes to the Pub/Sub topic.
#   3. Pub/Sub HTTPS push delivers the message to gmail_push_webhook.
#   4. Webhook triggers _process_emails_logic immediately (dedup handles repeats).
#
# Until GCP_PROJECT_ID is filled in, both functions short-circuit safely so
# nothing breaks. The 15-min cron (cron_process_emails) keeps running as the
# fallback. Push is purely an additive optimisation.


@app.function(
    schedule=modal.Cron("0 12 * * *"),  # daily 07:00 CDT (12:00 UTC)
    image=image,
    secrets=SECRETS,
    timeout=120,
)
def cron_renew_gmail_watch():
    """Phase 4: re-register Gmail watch() so the Pub/Sub subscription stays alive.
    Gmail invalidates watches after 7 days max -- daily renewal is the safe pattern.
    No-ops with a Telegram heads-up if GCP_PROJECT_ID is not configured yet."""
    import traceback
    try:
        if not GCP_PROJECT_ID:
            print("GCP_PROJECT_ID not set -- skipping watch renewal (Phase 4 not configured)")
            return {"status": "skipped", "reason": "no_gcp_project_id"}

        gmail_svc = get_gmail_service()
        topic = f"projects/{GCP_PROJECT_ID}/topics/{PUBSUB_TOPIC_NAME}"
        request_body = {
            "labelIds": GMAIL_WATCH_LABEL_IDS,
            "topicName": topic,
            "labelFilterBehavior": "INCLUDE",
        }
        response = gmail_svc.users().watch(userId="me", body=request_body).execute()
        # Response contains historyId + expiration (ms epoch)
        print(f"Gmail watch renewed: {response}")
        return {"status": "ok", "expiration": response.get("expiration"), "historyId": response.get("historyId")}
    except Exception as e:
        tb = traceback.format_exc()
        print(f"GMAIL WATCH RENEWAL FAILURE:\n{tb}")
        _send_error_alert("GMAIL WATCH RENEWAL FAILED — push delivery will stop in <7d", e, tb)
        raise


# gmail_push_webhook is only registered when GCP_PROJECT_ID is set, to avoid
# burning a Modal web-endpoint slot before Pub/Sub is wired up. Until then, the
# 15-min cron is the only inbox trigger. Once you've completed docs/GMAIL_PUSH_SETUP.md
# steps, set GCP_PROJECT_ID and the endpoint will deploy automatically on next
# `modal deploy`.
if GCP_PROJECT_ID:

    @app.function(image=image, secrets=SECRETS, timeout=120)
    @modal.fastapi_endpoint(method="POST")
    async def gmail_push_webhook(request: Request, token: str = "") -> dict:
        """Phase 4: Pub/Sub push receiver. Triggers immediate inbox processing.

        Pub/Sub authenticates via a shared-secret query param (?token=...) configured
        on the subscription. The token must match API_AUTH_TOKEN env var.

        Pub/Sub message shape:
            {"message": {"data": "<base64({\\"emailAddress\\":\\"...\\",\\"historyId\\":N})>",
                         "messageId": "...", "publishTime": "..."},
             "subscription": "projects/.../subscriptions/..."}

        We don't actually need to inspect historyId -- _process_emails_logic dedups
        against the sheet, so triggering it is always safe. Returns 2xx fast so
        Pub/Sub doesn't retry; processing happens inline.
        """
        import os
        import base64
        import traceback

        expected = os.environ.get("API_AUTH_TOKEN", "")
        if not expected or token != expected:
            print("gmail_push_webhook: unauthorized hit (token mismatch or missing)")
            return {"status": "ignored_unauthed"}

        try:
            body = await request.json()
        except Exception:
            return {"status": "bad_request"}

        msg = (body or {}).get("message") or {}
        data_b64 = msg.get("data", "")
        decoded = ""
        if data_b64:
            try:
                decoded = base64.b64decode(data_b64).decode("utf-8", errors="replace")
            except Exception:
                decoded = ""
        print(f"gmail_push: msg_id={msg.get('messageId')} data={decoded[:200]}")

        try:
            result = _process_emails_logic()
            return {"status": "ok", "result": result}
        except Exception as e:
            tb = traceback.format_exc()
            print(f"GMAIL PUSH PROCESSING FAILURE:\n{tb}")
            _send_error_alert("GMAIL PUSH HANDLER FAILED", e, tb)
            return {"status": "error", "error": str(e)[:200]}


@app.function(image=image, secrets=SECRETS, timeout=60)
@modal.fastapi_endpoint(method="POST")
async def telegram_webhook(request: Request) -> dict:
    """Telegram webhook handler for button callbacks and edit messages."""
    import json

    # Read raw body
    body = await request.body()
    data = json.loads(body)

    # Handle callback queries (button presses)
    if "callback_query" in data:
        return _handle_callback(data["callback_query"])

    # Handle text messages (edit flow)
    if "message" in data and "text" in data["message"]:
        return _handle_text_message(data["message"])

    return {"ok": True}


def _handle_callback(callback):
    """Process Send/Edit/Ignore button presses."""
    import os
    import html
    from datetime import datetime
    from zoneinfo import ZoneInfo

    callback_id = callback["id"]
    callback_data = callback.get("data", "")
    message_id = callback.get("message", {}).get("message_id")

    if callback_data == "ignore_stale_all":
        cst = ZoneInfo("America/Chicago")
        all_rows = sheet_get_all_rows()
        stuck = _find_pending_stale_drafts(all_rows, datetime.now(cst), cst)
        ignored = _ignore_stale_drafts(all_rows, [row.get("email_id") for _, row in stuck])
        answer_callback(callback_id, f"Ignored {len(ignored)} stale draft(s)")
        if message_id:
            edit_telegram_message(message_id, _format_ignored_stale_message(ignored))
        return {"ok": True, "ignored": len(ignored)}

    if callback_data.startswith("ignore_stale:"):
        gmail_msg_id = callback_data.split(":", 1)[1]
        all_rows = sheet_get_all_rows()
        target_row = None
        for row in all_rows:
            if row.get("email_id") == gmail_msg_id:
                target_row = row
                break
        ignored = _ignore_stale_drafts(all_rows, [gmail_msg_id])
        if ignored:
            answer_callback(callback_id, "Ignored")
            if message_id:
                edit_telegram_message(message_id, _format_ignored_stale_message(ignored))
        elif target_row:
            status = html.escape(target_row.get("status") or "not pending")
            answer_callback(callback_id, f"Already {status}")
        else:
            answer_callback(callback_id, "Email not found")
        return {"ok": True, "ignored": len(ignored)}

    if ":" not in callback_data:
        answer_callback(callback_id, "Invalid action")
        return {"ok": False}

    action, gmail_msg_id = callback_data.split(":", 1)
    all_rows = sheet_get_all_rows()

    # Find the row
    target_row = None
    for row in all_rows:
        if row.get("email_id") == gmail_msg_id:
            target_row = row
            break

    if not target_row:
        answer_callback(callback_id, "Email not found in sheet")
        return {"ok": False}

    cst = ZoneInfo("America/Chicago")

    if action == "send":
        if not email_send_enabled():
            answer_callback(callback_id, "Email sending disabled")
            if message_id:
                edit_telegram_message(message_id, "SEND BLOCKED: ENABLE_EMAIL_SEND=false. Review setup before enabling real sends.")
            return {"ok": False, "reason": "email_send_disabled"}

        # Send the draft reply
        draft = target_row.get("draft_reply", "")
        if not draft:
            answer_callback(callback_id, "No draft reply to send")
            return {"ok": False}

        gmail_svc = get_gmail_service()
        original = {
            "from": target_row.get("from", ""),
            "subject": target_row.get("subject", ""),
            "thread_id": target_row.get("thread_id", ""),
            "message_id_header": target_row.get("message_id_header", ""),
            "references": "",
        }
        send_gmail_reply(gmail_svc, original, draft)

        sent_at = datetime.now(cst).isoformat()
        updates = {"status": "sent", "sent_at": sent_at}
        act = (target_row.get("action") or "").strip()
        if act.startswith("follow_up"):
            try:
                prev = int(target_row.get("follow_up_count") or 0)
            except ValueError:
                prev = 0
            updates["follow_up_count"] = str(prev + 1)
            updates["action"] = ""
        sheet_update_row(all_rows, gmail_msg_id, updates)
        answer_callback(callback_id, "Reply sent!")

        if message_id:
            edit_telegram_message(message_id, f"SENT to {target_row.get('from', '?')}\n\n{draft}")

    elif action == "edit":
        sheet_update_row(all_rows, gmail_msg_id, {"status": "editing"})
        answer_callback(callback_id, "Send me the custom reply text")
        send_telegram(f"Type your reply for: <b>{target_row.get('subject', '?')}</b>\n\nFrom: {target_row.get('from', '?')}")

    elif action == "ignore":
        sheet_update_row(all_rows, gmail_msg_id, {"status": "ignored"})
        answer_callback(callback_id, "Ignored")

        if message_id:
            edit_telegram_message(message_id, f"IGNORED: {target_row.get('subject', '?')} from {target_row.get('from', '?')}")

    return {"ok": True}


def _handle_text_message(message):
    """Handle text messages for the edit flow."""
    import os
    from datetime import datetime
    from zoneinfo import ZoneInfo

    chat_id = str(message.get("chat", {}).get("id", ""))
    expected_chat = os.environ.get("TELEGRAM_CHAT_ID", "")

    # Only respond to the operator's chat
    if chat_id != expected_chat:
        return {"ok": True}

    text = message.get("text", "").strip()
    if not text or text.startswith("/"):
        return {"ok": True}

    # Check for pending edit
    all_rows = sheet_get_all_rows()
    editing_row = None
    for row in all_rows:
        if row.get("status") == "editing":
            editing_row = row
            break

    if not editing_row:
        send_telegram("No pending edit. Use the buttons on a collab email to start.")
        return {"ok": True}

    gmail_msg_id = editing_row.get("email_id", "")
    cst = ZoneInfo("America/Chicago")

    if not email_send_enabled():
        send_telegram("SEND BLOCKED: ENABLE_EMAIL_SEND=false. Review setup before enabling real sends.")
        return {"ok": False, "reason": "email_send_disabled"}

    # Send the custom reply
    gmail_svc = get_gmail_service()
    original = {
        "from": editing_row.get("from", ""),
        "subject": editing_row.get("subject", ""),
        "thread_id": editing_row.get("thread_id", ""),
        "message_id_header": editing_row.get("message_id_header", ""),
        "references": "",
    }
    send_gmail_reply(gmail_svc, original, text)

    sent_at = datetime.now(cst).isoformat()
    updates = {
        "status": "sent",
        "draft_reply": text,
        "sent_at": sent_at,
    }
    act = (editing_row.get("action") or "").strip()
    if act.startswith("follow_up"):
        try:
            prev = int(editing_row.get("follow_up_count") or 0)
        except ValueError:
            prev = 0
        updates["follow_up_count"] = str(prev + 1)
        updates["action"] = ""
    sheet_update_row(all_rows, gmail_msg_id, updates)

    send_telegram(f"Custom reply sent to {editing_row.get('from', '?')}")
    return {"ok": True}


# health endpoint removed 2026-04-21 to free a Modal web-endpoint slot
# for Phase 4 gmail_push_webhook. Synthetic monitoring now probes the existing
# trigger_process web endpoint without auth and requires HTTP 401. That proves
# the deployed endpoint is live without running inbox work or burning another
# deployed web endpoint slot.


# --- Local Test Entrypoint ---

@app.local_entrypoint()
def test():
    """Run basic tests locally: modal run modal_app.py"""
    print("Testing Gmail auth...")
    try:
        result = cron_process_emails.remote()
        print(f"Process result: {result}")
    except Exception as e:
        print(f"Error: {e}")
