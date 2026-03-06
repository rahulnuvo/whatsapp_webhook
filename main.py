from fastapi import FastAPI, Request, Query, HTTPException
import json
import logging
import os
from datetime import datetime, timezone

# ─────────────────────────────────────────────
#  CONFIGURATION (set these in Render dashboard)
# ─────────────────────────────────────────────
VERIFY_TOKEN = os.environ.get("VERIFY_TOKEN", "enlytical_webhook_secret")

# ─────────────────────────────────────────────
#  LOGGING
# ─────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)s  %(message)s"
)
log = logging.getLogger(__name__)

app = FastAPI(title="Enlytical WhatsApp Webhook")

# In-memory log (resets on redeploy — good enough for free tier)
delivery_log = []

# ─────────────────────────────────────────────
#  GET /webhook — Meta verification handshake
# ─────────────────────────────────────────────
@app.get("/webhook")
def verify_webhook(
    hub_mode:         str = Query(None, alias="hub.mode"),
    hub_verify_token: str = Query(None, alias="hub.verify_token"),
    hub_challenge:    str = Query(None, alias="hub.challenge"),
):
    log.info(f"Verification request | mode={hub_mode} | token={hub_verify_token}")

    if hub_mode == "subscribe" and hub_verify_token == VERIFY_TOKEN:
        log.info("✅ Webhook verified!")
        return int(hub_challenge)

    log.warning("❌ Verification failed — token mismatch")
    raise HTTPException(status_code=403, detail="Verification failed")


# ─────────────────────────────────────────────
#  POST /webhook — Meta delivery events
# ─────────────────────────────────────────────
@app.post("/webhook")
async def receive_event(request: Request):
    body = await request.json()
    log.info(f"📩 Event:\n{json.dumps(body, indent=2)}")

    try:
        for entry in body.get("entry", []):
            for change in entry.get("changes", []):
                value = change.get("value", {})

                # ── Status updates (sent / delivered / read / failed) ──
                for status in value.get("statuses", []):
                    wamid     = status.get("id")
                    status_val= status.get("status")
                    recipient = status.get("recipient_id")
                    timestamp = datetime.now(timezone.utc).isoformat()

                    entry_log = {
                        "timestamp": timestamp,
                        "wa_id":     recipient,
                        "wamid":     wamid,
                        "status":    status_val,
                        "errors":    []
                    }

                    if status_val == "sent":
                        log.info(f"📤 SENT      | wa_id={recipient} | wamid={wamid}")

                    elif status_val == "delivered":
                        log.info(f"✅ DELIVERED | wa_id={recipient} | wamid={wamid}")

                    elif status_val == "read":
                        log.info(f"👁️  READ      | wa_id={recipient} | wamid={wamid}")

                    elif status_val == "failed":
                        errors = status.get("errors", [])
                        entry_log["errors"] = errors
                        for err in errors:
                            log.error(
                                f"❌ FAILED | wa_id={recipient} | wamid={wamid} "
                                f"| code={err.get('code')} | title={err.get('title')} "
                                f"| details={err.get('error_data', {}).get('details', '')}"
                            )

                    delivery_log.append(entry_log)

    except Exception as e:
        log.error(f"Error processing event: {e}")

    # Always return 200 — otherwise Meta will retry
    return {"status": "ok"}


# ─────────────────────────────────────────────
#  GET /logs — view delivery log in browser
# ─────────────────────────────────────────────
@app.get("/logs")
def get_logs():
    return {
        "total": len(delivery_log),
        "logs":  delivery_log
    }


# ─────────────────────────────────────────────
#  GET /logs/summary — counts by status
# ─────────────────────────────────────────────
@app.get("/logs/summary")
def get_summary():
    summary = {"sent": 0, "delivered": 0, "read": 0, "failed": 0}
    for entry in delivery_log:
        s = entry.get("status")
        if s in summary:
            summary[s] += 1
    return {
        "total_events": len(delivery_log),
        "summary": summary,
        "failed_details": [e for e in delivery_log if e["status"] == "failed"]
    }


# ─────────────────────────────────────────────
#  GET / — health check
# ─────────────────────────────────────────────
@app.get("/")
def health():
    return {"status": "running", "service": "Enlytical WhatsApp Webhook"}
