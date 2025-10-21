import base64
import json
import time
import logging
from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.responses import RedirectResponse
from google_auth_oauthlib.flow import Flow
from app.settings import settings
from app.services.auth_services import AuthServices
from pymongo import MongoClient

logger = logging.getLogger("uvicorn.error")

router = APIRouter(prefix="/oauth/google", tags=["oauth"])

SCOPES = [
    "https://www.googleapis.com/auth/calendar.events",
    "https://www.googleapis.com/auth/calendar.readonly",
]


def tenant(dep_auth: str = Header(alias="Authorization")):
    try:
        scheme, token = dep_auth.split()
        assert scheme.lower() == "bearer"
        claims = AuthServices.verify_token(token)
        return {
            "org_id": claims["org_id"],
            "branch_id": claims["branch_id"],
            "user_id": claims["sub"],
            "email": claims["email"],
        }
    except Exception:
        raise HTTPException(401, "Invalid token")


def _flow():
    return Flow.from_client_config(
        {
            "web": {
                "client_id": settings.GOOGLE_OAUTH_CLIENT_ID,
                "project_id": "dummy",
                "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                "token_uri": "https://oauth2.googleapis.com/token",
                "auth_provider_x509_cert_url": "https://www.googleapis.com/oauth2/v1/certs",
                "client_secret": settings.GOOGLE_OAUTH_CLIENT_SECRET,
                "redirect_uris": [settings.GOOGLE_OAUTH_REDIRECT_URI],
            }
        },
        scopes=SCOPES,
        redirect_uri=settings.GOOGLE_OAUTH_REDIRECT_URI,
    )


@router.get("/init")
def google_oauth_init(ctx=Depends(tenant)):
    state_payload = {
        "org_id": ctx["org_id"],
        "branch_id": ctx["branch_id"],
        "user_id": ctx["user_id"],
        "email": ctx.get("email"),
        "ts": int(time.time()),
    }
    state = base64.urlsafe_b64encode(json.dumps(state_payload).encode()).decode()
    flow = _flow()
    auth_url, _ = flow.authorization_url(
        access_type="offline",
        include_granted_scopes="true",
        prompt="consent",
        state=state,
    )
    return {"auth_url": auth_url}


@router.get("/callback")
def google_oauth_callback(request: Request):
    state = request.query_params.get("state")
    code = request.query_params.get("code")
    if not code or not state:
        raise HTTPException(400, "Missing code/state")

    flow = _flow()
    flow.fetch_token(code=code)
    creds = flow.credentials

    decoded = json.loads(base64.urlsafe_b64decode(state.encode()).decode())
    org_id, branch_id = decoded["org_id"], decoded["branch_id"]

    email = decoded.get("email", "unknown@unknown")

    mc = MongoClient(settings.MONGODB_URI)
    db = mc[settings.MONGODB_DB_NAME]
    db.calendars.update_one(
        {"_id": f"cal_{org_id}__{branch_id}"},
        {
            "$set": {
                "org_id": org_id,
                "branch_id": branch_id,
                "google_user_email": email,
                "calendar_id": "primary",
                "creds": {
                    "access_token": creds.token,
                    "refresh_token": getattr(creds, "refresh_token", None),
                    "token_uri": creds.token_uri,
                    "client_id": creds.client_id,
                    "client_secret": creds.client_secret,
                    "scopes": creds.scopes,
                    "expiry": creds.expiry.isoformat() if getattr(creds, "expiry", None) else None,
                },
                "connected_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            }
        },
        upsert=True,
    )
    logger.info(
        "Google OAuth linked for org=%s branch=%s email=%s",
        org_id,
        branch_id,
        email,
    )
    success_url = settings.FRONTEND_URL.rstrip("/") + "/oauth-success"
    return RedirectResponse(url=success_url)


@router.get("/status")
def google_oauth_status(ctx=Depends(tenant)):
    mc = MongoClient(settings.MONGODB_URI)
    db = mc[settings.MONGODB_DB_NAME]
    doc = db.calendars.find_one({"_id": f"cal_{ctx['org_id']}__{ctx['branch_id']}"})
    return {
        "connected": bool(doc),
        "email": doc.get("google_user_email") if doc else None,
    }
