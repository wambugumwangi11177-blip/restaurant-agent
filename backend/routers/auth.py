"""
backend/routers/auth.py
────────────────────────
Authentication router.

FIXES:
  - Public self-service register removed for LEVIII (provisioning is env/ops only).
  - Added /me endpoint returns restaurant_name so the frontend can
    personalise without an extra round-trip.
  - Added /restaurant PUT so the owner can update their name/address
    from the onboarding wizard.
"""

import os
from datetime import timedelta
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func
from sqlalchemy.orm import Session
from database import get_db
import models, auth
import email_utils
from schemas import StrictModel
from pydantic import EmailStr
from routers.deps import get_restaurant_or_none
from staff_audit import record_entry
from rate_limit import limiter
from time_utils import utcnow

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])

# Security hardening pass (2026-07-07): login had zero brute-force protection
# — no rate limiting was ever actually applied anywhere (slowapi was
# configured but no route used it), and no failed-attempt tracking existed
# at all. Both fixed together: rate limiting is the first line of defense
# (per-IP), lockout is the second (per-account, survives IP rotation).
MAX_FAILED_ATTEMPTS = 5
LOCKOUT_MINUTES = 15
PASSWORD_AUTH_MAX_DAYS = 30


def _mark_password_authenticated(user: models.User, db: Session) -> None:
    user.password_authenticated_at = utcnow()
    db.add(user)


def _password_auth_fresh(user: models.User) -> bool:
    at = user.password_authenticated_at
    if at is None:
        return False
    return at > utcnow() - timedelta(days=PASSWORD_AUTH_MAX_DAYS)


def _staff_display_name(db: Session, user: models.User) -> str | None:
    row = (
        db.query(models.StaffMember.name)
        .filter(models.StaffMember.user_id == user.id)
        .first()
    )
    if row and row[0]:
        return row[0]
    if user.tenant and user.tenant.name:
        return user.tenant.name
    return user.email.split("@")[0] if user.email else None

# Password reset / email verification (security pass 2026-07-17: neither
# existed at all — see audit). Tokens are single-use and short-lived; see
# models.AuthToken.
PASSWORD_RESET_TOKEN_EXPIRE_MINUTES = int(os.getenv("PASSWORD_RESET_TOKEN_EXPIRE_MINUTES", "30"))
EMAIL_VERIFY_TOKEN_EXPIRE_HOURS = int(os.getenv("EMAIL_VERIFY_TOKEN_EXPIRE_HOURS", "48"))
# Base URL of the deployed frontend, used to build the links emailed to users.
FRONTEND_BASE_URL = os.getenv("FRONTEND_BASE_URL", "http://localhost:3000").rstrip("/")


def _issue_auth_token(
    db: Session, user: "models.User", purpose: "models.AuthTokenPurpose", expires_delta: timedelta
) -> str:
    """Mint a single-use token, persist only its hash, return the raw value
    (which the caller emails — it is never stored or logged in full)."""
    raw = auth.generate_auth_token()
    db.add(models.AuthToken(
        user_id=user.id,
        token_hash=auth.hash_auth_token(raw),
        purpose=purpose,
        expires_at=utcnow() + expires_delta,
    ))
    db.commit()
    return raw


def _consume_auth_token(
    db: Session, raw_token: str, purpose: "models.AuthTokenPurpose"
) -> "models.User":
    """Validate a reset/verify token (right purpose, unused, unexpired) and
    mark it used. Raises 400 with a deliberately generic message on any
    failure — an attacker probing tokens shouldn't learn whether a token
    exists, was already used, or expired."""
    invalid = HTTPException(status_code=400, detail="This link is invalid or has expired.")
    token_hash = auth.hash_auth_token(raw_token)
    record = db.query(models.AuthToken).filter(
        models.AuthToken.token_hash == token_hash,
        models.AuthToken.purpose == purpose,
    ).first()
    if not record or record.used_at is not None or record.expires_at < utcnow():
        raise invalid
    user = db.query(models.User).filter(models.User.id == record.user_id).first()
    if not user:
        raise invalid
    record.used_at = utcnow()
    db.commit()
    return user


# ── Request / Response schemas ────────────────────────────────────────────────

class UserCreate(StrictModel):
    email: EmailStr
    password: str
    tenant_name: str   # used as restaurant name on signup


class Token(StrictModel):
    access_token: str
    token_type: str


class LoginRequest(StrictModel):
    email: str
    password: str
    mfa_code: str | None = None   # required only when the account has MFA enabled


class RestaurantLoginRequest(StrictModel):
    restaurant_name: str
    password: str
    mfa_code: str | None = None


class MfaCode(StrictModel):
    code: str


class PinSetBody(StrictModel):
    pin: str


class QuickSwitchBody(StrictModel):
    user_id: int
    pin: str


class QuickSwitchRosterEntry(StrictModel):
    user_id: int
    name: str
    role_title: str | None = None
    staff_role: str | None = None


class RestaurantUpdate(StrictModel):
    name: str | None = None
    address: str | None = None
    currency: str | None = None
    timezone: str | None = None
    owner_phone: str | None = None   # E.164, e.g. +2547...; used for WhatsApp owner routing
    # GPS staff check-in (migration 037) — set once so routers/attendance.py
    # has something to compare a clock-in's coordinates against. Optional:
    # leaving these unset simply means the proximity check never runs.
    latitude: float | None = None
    longitude: float | None = None


class PasswordResetRequest(StrictModel):
    email: str


class PasswordResetConfirm(StrictModel):
    token: str
    new_password: str


class InitialPasswordSet(StrictModel):
    email: str
    new_password: str
    handover_code: str | None = None


class ImpersonationBanner(StrictModel):
    session_id: int
    impersonator_email: str


class PinUnlockBody(StrictModel):
    pin: str


class PinUnlockOut(StrictModel):
    status: str
    display_name: str | None = None


class MeOut(StrictModel):
    id: int
    email: str
    role: str
    staff_role: str | None = None
    is_email_verified: bool
    must_change_password: bool = False
    has_pin: bool = False
    display_name: str | None = None
    password_auth_valid: bool = False
    restaurant_name: str | None = None
    restaurant_id: int | None = None
    # Vibanda dedicated-dashboard routing (plan 2026-09-12): the frontend
    # forks on tenant, not restaurant — a tenant may have several restaurants.
    tenant_name: str | None = None
    is_founder: bool = False
    impersonation: ImpersonationBanner | None = None


class StatusMessageOut(StrictModel):
    """Generic {"status": "..."} acknowledgement — logout-all, password-reset,
    verify-email, resend-verification, mfa enable/disable."""
    status: str
    token_version: int | None = None


class MfaSetupOut(StrictModel):
    secret: str
    otpauth_uri: str


class RestaurantOut(StrictModel):
    id: int
    name: str
    address: str | None = None
    owner_phone: str | None = None
    latitude: float | None = None
    longitude: float | None = None


class EmailVerifyConfirm(StrictModel):
    token: str


# ── Endpoints ─────────────────────────────────────────────────────────────────

def _authenticate_password_user(
    db: Session,
    user: models.User | None,
    password: str,
    mfa_code: str | None,
    failure_detail: str,
):
    # Lockout check FIRST, before touching the password at all — rejects
    # locked accounts without a password-verification timing signal.
    if user and user.locked_until and user.locked_until > utcnow():
        remaining = int((user.locked_until - utcnow()).total_seconds() / 60) + 1
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Account temporarily locked due to repeated failed logins. Try again in {remaining} minute(s).",
        )

    if not user:
        # Burn the same Argon2 work a real verification costs so response time
        # doesn't reveal whether the account exists (user-enumeration oracle).
        auth.verify_password(password, auth.get_password_hash("timing-equalizer"))
    if user and not user.hashed_password:
        detail = {"code": "FIRST_PASSWORD_REQUIRED", "email": user.email}
        if user.password_reset_required:
            detail["handover_code_required"] = True
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=detail,
        )
    if not user or not user.hashed_password or not auth.verify_password(password, user.hashed_password):
        if user:
            user.failed_login_attempts = (user.failed_login_attempts or 0) + 1
            just_locked = user.failed_login_attempts >= MAX_FAILED_ATTEMPTS
            if just_locked:
                user.locked_until = utcnow() + timedelta(minutes=LOCKOUT_MINUTES)
            db.commit()
            # Fires exactly once, at the moment of transition into lockout —
            # the early return above short-circuits every
            # subsequent attempt while already locked, so this can't re-fire
            # per retry. A possible brute-force attempt is a risk signal the
            # Owner should see in real time, not just in the audit trail.
            if just_locked:
                restaurant = get_restaurant_or_none(db, user)
                if restaurant:
                    from events.bus import emit_async, EventType
                    emit_async(EventType.ACCOUNT_LOCKED, {
                        "restaurant_id": restaurant.id,
                        "email": user.email,
                        "lockout_minutes": LOCKOUT_MINUTES,
                    })
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=failure_detail,
            headers={"WWW-Authenticate": "Bearer"},
        )

    # Second factor: only when the account has enrolled+enabled MFA. Checked
    # AFTER the password so a missing/invalid code on a correct password doesn't
    # count toward brute-force lockout differently — but a wrong code still fails
    # the login. The client resubmits the account credentials with mfa_code.
    if user.mfa_enabled:
        if not mfa_code or not auth.verify_totp(user.mfa_secret, mfa_code):
            # A wrong TOTP code must count toward brute-force lockout — with a
            # known/stolen password, unbounded code guessing would otherwise
            # defeat the second factor (only the 10/min IP limiter would brake
            # it, and IP rotation defeats that).
            user.failed_login_attempts = (user.failed_login_attempts or 0) + 1
            if user.failed_login_attempts >= MAX_FAILED_ATTEMPTS:
                user.locked_until = utcnow() + timedelta(minutes=LOCKOUT_MINUTES)
            db.commit()
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="A valid authenticator code is required.",
                headers={"WWW-Authenticate": "Bearer"},
            )

    # Successful login — reset the counter and record the login timestamp
    # (staff-activity record referenced in the DPA).
    user.failed_login_attempts = 0
    user.locked_until = None
    user.last_login_at = utcnow()
    if user.role == models.Role.STAFF:
        restaurant = get_restaurant_or_none(db, user)
        if restaurant:
            record_entry(db, restaurant.id, user, "signed_in", "user", f"{user.email} signed in.", entity_id=user.id)
    _mark_password_authenticated(user, db)
    db.commit()

    access_token = auth.create_access_token(data=auth.login_token_data(user))
    return {"access_token": access_token, "token_type": "bearer"}


def _env_truthy(name: str) -> bool:
    return os.getenv(name, "").strip().lower() in ("1", "true", "yes")


def _may_set_initial_password(user: models.User) -> bool:
    if user.password_reset_required:
        return True
    if user.staff_role in (models.StaffRole.STOCKKEEPER, models.StaffRole.CONTROLLER):
        return True
    if not user.hashed_password and user.must_change_password:
        return True
    if user.staff_role == models.StaffRole.OWNER and user.role in (models.Role.ADMIN, models.Role.SUPERADMIN):
        return _env_truthy("ALLOW_OWNER_FIRST_PASSWORD")
    return False


@router.post("/set-initial-password", response_model=Token)
@limiter.limit("10/minute")
async def set_initial_password(
    request: Request,
    body: InitialPasswordSet,
    db: Session = Depends(get_db),
):
    """Storekeeper, accountant, handover reset, or (test-seed) owner sets password before sign-in."""
    import handover
    from staff_audit import record_entry

    user = db.query(models.User).filter(models.User.email == body.email).first()
    if user is None or not user.is_active:
        raise HTTPException(status_code=400, detail="This login is not waiting for a first password.")
    if user.hashed_password and not user.password_reset_required:
        raise HTTPException(status_code=400, detail="This login is not waiting for a first password.")
    if not _may_set_initial_password(user):
        raise HTTPException(status_code=400, detail="This login is not waiting for a first password.")
    if user.password_reset_required:
        if not body.handover_code:
            raise HTTPException(status_code=400, detail="Handover code is required.")
        handover.verify_handover_code(db, user, body.handover_code.strip())
    auth.require_strong_password(body.new_password)
    was_handover = bool(user.password_reset_required)
    user.hashed_password = auth.get_password_hash(body.new_password)
    user.failed_login_attempts = 0
    user.locked_until = None
    restaurant = get_restaurant_or_none(db, user)
    if was_handover and restaurant:
        handover.clear_handover_after_password_set(
            db, user, restaurant_id=restaurant.id, via_email=user.email
        )
    else:
        user.must_change_password = False
        user.password_reset_required = False
        if restaurant:
            record_entry(
                db,
                restaurant.id,
                user,
                "initial_password_set",
                "user",
                f"First password set for {user.email}",
                entity_id=user.id,
                detail={"email": user.email},
            )
    user.last_login_at = utcnow()
    _mark_password_authenticated(user, db)
    db.commit()
    access_token = auth.create_access_token(data=auth.login_token_data(user))
    return {"access_token": access_token, "token_type": "bearer"}


@router.post("/login", response_model=Token)
@limiter.limit("10/minute")
async def login(request: Request, login_data: LoginRequest, db: Session = Depends(get_db)):
    user = db.query(models.User).filter(models.User.email == login_data.email).first()
    return _authenticate_password_user(
        db, user, login_data.password, login_data.mfa_code, "Incorrect email or password"
    )


@router.get("/me", response_model=MeOut)
async def read_users_me(
    current_user: models.User = Depends(auth.get_current_user),
    db: Session = Depends(get_db),
):
    """Returns user info + restaurant name for personalisation."""
    restaurant = get_restaurant_or_none(db, current_user)
    return {
        "id": current_user.id,
        "email": current_user.email,
        "role": current_user.role,
        # directive 015 — read straight from the DB on every /me call rather
        # than embedding it as a JWT claim, so a role change (or the
        # "unassigned" state) is reflected on the user's very next request
        # instead of only after their token expires/refreshes.
        "staff_role": current_user.staff_role,
        "is_email_verified": current_user.is_email_verified,
        "must_change_password": bool(current_user.must_change_password),
        "has_pin": bool(current_user.hashed_pin),
        "display_name": _staff_display_name(db, current_user),
        "password_auth_valid": _password_auth_fresh(current_user),
        "restaurant_name": restaurant.name if restaurant else None,
        "restaurant_id": restaurant.id if restaurant else None,
        "tenant_name": current_user.tenant.name if current_user.tenant else None,
        "is_founder": bool(getattr(current_user, "is_founder", False)),
        # Real Owner impersonation (see routers/staff.py /impersonate):
        # non-null only when this request is running as the target of an
        # active session. Lets the frontend show the "Viewing as..." banner
        # without ever decoding the JWT itself.
        "impersonation": (
            {
                "session_id": current_user.impersonated_by["session_id"],
                "impersonator_email": current_user.impersonated_by["impersonator_email"],
            }
            if getattr(current_user, "impersonated_by", None) else None
        ),
    }


@router.post("/logout-all", response_model=StatusMessageOut)
async def logout_all(
    current_user: models.User = Depends(auth.get_current_user),
    db: Session = Depends(get_db),
):
    """
    Revoke every outstanding session for the current user by bumping
    token_version — all JWTs minted before this call (including the one used to
    make it) immediately stop validating. Use after a suspected token leak or a
    password change. Stateless-JWT logout is otherwise client-side only.
    """
    # Re-fetch in THIS session and update it there, rather than mutating the
    # current_user instance (attached to get_current_user's session) and
    # committing a different session — that only persists while the two sessions
    # happen to be the same object, an implicit coupling we don't want to rely on.
    user = db.query(models.User).filter(models.User.id == current_user.id).first()
    user.token_version = (user.token_version or 0) + 1
    db.commit()
    return {"status": "all_sessions_revoked", "token_version": user.token_version}


@router.post("/password-reset/request", response_model=StatusMessageOut)
@limiter.limit("3/hour")
async def request_password_reset(
    request: Request, body: PasswordResetRequest, db: Session = Depends(get_db)
):
    """
    Always returns the same generic response whether or not the email is
    registered — an attacker probing this endpoint must not be able to tell
    a real account from a non-existent one (account-enumeration prevention).
    """
    user = db.query(models.User).filter(models.User.email == body.email).first()
    if user and user.is_active:
        raw = _issue_auth_token(
            db, user, models.AuthTokenPurpose.PASSWORD_RESET,
            timedelta(minutes=PASSWORD_RESET_TOKEN_EXPIRE_MINUTES),
        )
        email_utils.send_email(
            user.email,
            "Reset your password",
            f"Reset your password here:\n{FRONTEND_BASE_URL}/reset-password?token={raw}\n\n"
            f"This link expires in {PASSWORD_RESET_TOKEN_EXPIRE_MINUTES} minutes and can "
            f"only be used once. If you didn't request this, you can ignore this email.",
        )
    return {"status": "if_account_exists_a_reset_email_was_sent"}


@router.post("/password-reset/confirm", response_model=StatusMessageOut)
@limiter.limit("10/hour")
async def confirm_password_reset(
    request: Request, body: PasswordResetConfirm, db: Session = Depends(get_db)
):
    auth.require_strong_password(body.new_password)
    user = _consume_auth_token(db, body.token, models.AuthTokenPurpose.PASSWORD_RESET)

    user.hashed_password = auth.get_password_hash(body.new_password)
    user.failed_login_attempts = 0
    user.locked_until = None
    # A reset means the old credentials may be compromised — a PIN planted
    # during a brief session theft must not survive as a quick-switch
    # backdoor into the new password.
    user.hashed_pin = None
    user.pin_failed_attempts = 0
    user.pin_locked_until = None
    # A password reset must invalidate every outstanding session — otherwise
    # a session opened with the OLD (possibly compromised) password survives
    # the very reset meant to kill it off.
    user.token_version = (user.token_version or 0) + 1
    db.commit()

    email_utils.send_email(
        user.email,
        "Your password was changed",
        "Your password was just changed. If this wasn't you, contact support immediately.",
    )
    return {"status": "password_reset"}


@router.post("/verify-email", response_model=StatusMessageOut)
@limiter.limit("10/hour")
async def verify_email(
    request: Request, body: EmailVerifyConfirm, db: Session = Depends(get_db)
):
    user = _consume_auth_token(db, body.token, models.AuthTokenPurpose.EMAIL_VERIFY)
    user.is_email_verified = True
    db.commit()
    return {"status": "email_verified"}


@router.post("/resend-verification", response_model=StatusMessageOut)
@limiter.limit("3/hour")
async def resend_verification(
    request: Request,
    current_user: models.User = Depends(auth.get_current_user),
    db: Session = Depends(get_db),
):
    user = db.query(models.User).filter(models.User.id == current_user.id).first()
    if user.is_email_verified:
        raise HTTPException(status_code=400, detail="Email is already verified.")
    raw = _issue_auth_token(
        db, user, models.AuthTokenPurpose.EMAIL_VERIFY,
        timedelta(hours=EMAIL_VERIFY_TOKEN_EXPIRE_HOURS),
    )
    email_utils.send_email(
        user.email,
        "Verify your email",
        f"Verify your email address here:\n{FRONTEND_BASE_URL}/verify-email?token={raw}\n\n"
        f"This link expires in {EMAIL_VERIFY_TOKEN_EXPIRE_HOURS} hours.",
    )
    return {"status": "verification_email_sent"}


@router.post("/mfa/setup", response_model=MfaSetupOut)
async def mfa_setup(
    current_user: models.User = Depends(auth.get_current_user),
    db: Session = Depends(get_db),
):
    """
    Begin TOTP enrollment: generate a secret and return the otpauth:// URI for the
    user to scan into an authenticator app. MFA is NOT active yet — the user must
    prove they can generate a valid code via /mfa/enable. Re-calling before enable
    rotates the pending secret.
    """
    user = db.query(models.User).filter(models.User.id == current_user.id).first()
    if user.mfa_enabled:
        raise HTTPException(status_code=400, detail="MFA is already enabled.")
    user.mfa_secret = auth.generate_mfa_secret()
    db.commit()
    return {
        "secret": user.mfa_secret,
        "otpauth_uri": auth.mfa_provisioning_uri(user.email, user.mfa_secret),
    }


@router.post("/mfa/enable", response_model=StatusMessageOut)
async def mfa_enable(
    body: MfaCode,
    current_user: models.User = Depends(auth.get_current_user),
    db: Session = Depends(get_db),
):
    """Activate MFA after verifying the first code against the pending secret."""
    user = db.query(models.User).filter(models.User.id == current_user.id).first()
    if not user.mfa_secret:
        raise HTTPException(status_code=400, detail="Call /mfa/setup first.")
    if not auth.verify_totp(user.mfa_secret, body.code):
        raise HTTPException(status_code=400, detail="Invalid code — try again.")
    user.mfa_enabled = True
    db.commit()
    return {"status": "mfa_enabled"}


@router.post("/mfa/disable", response_model=StatusMessageOut)
async def mfa_disable(
    body: MfaCode,
    current_user: models.User = Depends(auth.get_current_user),
    db: Session = Depends(get_db),
):
    """Turn MFA off — requires a current valid code, so a stolen session alone
    can't strip the second factor."""
    user = db.query(models.User).filter(models.User.id == current_user.id).first()
    if not user.mfa_enabled:
        raise HTTPException(status_code=400, detail="MFA is not enabled.")
    if not auth.verify_totp(user.mfa_secret, body.code):
        raise HTTPException(status_code=400, detail="Invalid code.")
    user.mfa_enabled = False
    user.mfa_secret = None
    db.commit()
    return {"status": "mfa_disabled"}


# ── Shared-device quick-switch (audit remediation, Tier 5 item 12) ──────────
# No PIN/badge login existed at all — every staff account needed a full
# email+password re-auth, friction on a POS/KDS tablet passed between waiters
# mid-shift. This is opt-in (a user sets their own PIN), teammate-visible only
# to people already authenticated at the same tenant, and reuses the exact
# lockout mechanism /login already has (MAX_FAILED_ATTEMPTS/LOCKOUT_MINUTES)
# rather than inventing a second one — a 4-6 digit PIN needs that protection
# more than a real password does, not less.

@router.post("/pin/set", response_model=StatusMessageOut)
async def pin_set(
    body: PinSetBody,
    current_user: models.User = Depends(auth.get_current_user),
    db: Session = Depends(get_db),
):
    """Self-service: set or change the 4–6 digit PIN (app lock + quick-switch)."""
    from staff_audit import record_entry

    auth.require_valid_pin_format(body.pin)
    user = db.query(models.User).filter(models.User.id == current_user.id).first()
    had_pin = bool(user.hashed_pin)
    user.hashed_pin = auth.get_pin_hash(body.pin)
    user.pin_failed_attempts = 0
    user.pin_locked_until = None
    restaurant = get_restaurant_or_none(db, user)
    if restaurant:
        record_entry(
            db,
            restaurant.id,
            user,
            "pin_changed" if had_pin else "pin_set",
            "user",
            f"{user.email} {'changed' if had_pin else 'set'} app-lock PIN.",
            entity_id=user.id,
            detail={"pin_length": len(body.pin)},
        )
    db.commit()
    return {"status": "pin_set"}


@router.post("/pin/unlock", response_model=PinUnlockOut)
@limiter.limit("30/minute")
async def pin_unlock(
    request: Request,
    body: PinUnlockBody,
    current_user: models.User = Depends(auth.get_current_user),
    db: Session = Depends(get_db),
):
    """Verify the current user's PIN to unlock the app shell (same hash as quick-switch)."""
    from staff_audit import record_entry

    user = db.query(models.User).filter(models.User.id == current_user.id).first()
    if not user or not user.hashed_pin:
        raise HTTPException(status_code=400, detail="PIN is not set.")
    if not _password_auth_fresh(user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"code": "PASSWORD_REQUIRED", "message": "Full sign-in required."},
        )
    if user.pin_locked_until and user.pin_locked_until > utcnow():
        remaining = int((user.pin_locked_until - utcnow()).total_seconds() / 60) + 1
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Account temporarily locked due to repeated failed PIN attempts. Try again in {remaining} minute(s).",
        )

    if not auth.verify_pin(body.pin, user.hashed_pin):
        user.pin_failed_attempts = (user.pin_failed_attempts or 0) + 1
        restaurant = get_restaurant_or_none(db, user)
        if user.pin_failed_attempts >= MAX_FAILED_ATTEMPTS:
            user.token_version = (user.token_version or 0) + 1
            user.pin_failed_attempts = 0
            user.pin_locked_until = None
            if restaurant:
                record_entry(
                    db,
                    restaurant.id,
                    user,
                    "pin_lockout",
                    "user",
                    f"{user.email} signed out after repeated failed PIN unlock attempts.",
                    entity_id=user.id,
                )
            db.commit()
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail={"code": "PIN_LOCKOUT", "message": "Too many wrong PINs. Sign in with password."},
            )
        db.commit()
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Incorrect PIN")

    user.pin_failed_attempts = 0
    user.pin_locked_until = None
    db.commit()
    return {
        "status": "unlocked",
        "display_name": _staff_display_name(db, user),
    }


@router.post("/pin/clear", response_model=StatusMessageOut)
async def pin_clear(
    current_user: models.User = Depends(auth.get_current_user),
    db: Session = Depends(get_db),
):
    """Opt back out — removes you from every teammate's quick-switch roster."""
    user = db.query(models.User).filter(models.User.id == current_user.id).first()
    user.hashed_pin = None
    db.commit()
    return {"status": "pin_cleared"}


@router.get("/quick-switch/roster", response_model=list[QuickSwitchRosterEntry])
async def quick_switch_roster(
    current_user: models.User = Depends(auth.get_current_user),
    db: Session = Depends(get_db),
):
    """Teammates at the same tenant who've opted into a PIN — the picker list
    for a shared device. Excludes the caller (switching to yourself is a
    no-op) and anyone without a PIN set (they still need a full login)."""
    rows = (
        db.query(models.StaffMember, models.User)
        .join(models.User, models.StaffMember.user_id == models.User.id)
        .filter(
            models.User.tenant_id == current_user.tenant_id,
            models.User.hashed_pin.isnot(None),
            models.User.is_active == True,  # noqa: E712 - SQLAlchemy filter
            models.User.id != current_user.id,
        )
        .all()
    )
    return [
        {
            "user_id": u.id,
            "name": m.name,
            "role_title": m.role_title,
            "staff_role": u.staff_role.value if u.staff_role else None,
        }
        for m, u in rows
    ]


@router.post("/quick-switch", response_model=Token)
@limiter.limit("10/minute")
async def quick_switch(
    request: Request,
    body: QuickSwitchBody,
    current_user: models.User = Depends(auth.get_current_user),
    db: Session = Depends(get_db),
):
    """
    Swap the device's session to `user_id` after verifying their PIN — no
    password re-entry. Being authenticated as ANYONE at the tenant is what
    establishes trust that this is a legitimate shared device, not an
    open door: the target must belong to the same tenant as the caller, have
    already opted in with a PIN, and pass the same lockout gate /login uses.

    Escalation guards (security audit 2026-08-23):
      - MFA-enabled targets are excluded entirely — a 4-6 digit PIN must never
        satisfy an account whose owner deliberately added a second factor.
      - ADMIN-role / OWNER-tier targets are only reachable from an ADMIN
        caller. Without this, the lowest-privilege account at a tenant could
        brute-force a PIN (10^4 options) to become the Owner.
    """
    target = db.query(models.User).filter(
        models.User.id == body.user_id,
        models.User.tenant_id == current_user.tenant_id,
    ).first()
    if not target or not target.hashed_pin or not target.is_active:
        raise HTTPException(status_code=404, detail="Not available for quick switch.")

    if target.mfa_enabled:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This account requires full login (MFA enabled).",
        )

    caller_is_admin = (
        current_user.role == models.Role.ADMIN
        or current_user.role == models.Role.SUPERADMIN
    )
    target_is_privileged = (
        target.role == models.Role.ADMIN
        or target.role == models.Role.SUPERADMIN
        or target.staff_role == models.StaffRole.OWNER
    )
    if target_is_privileged and not caller_is_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Quick switch to this account is not permitted.",
        )

    # PIN failures use their OWN counters — a teammate's bad PIN must never
    # lock the target out of password login (the old behavior was a 5-attempt
    # griefing vector against any user at the tenant).
    if target.pin_locked_until and target.pin_locked_until > utcnow():
        remaining = int((target.pin_locked_until - utcnow()).total_seconds() / 60) + 1
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Account temporarily locked due to repeated failed PIN attempts. Try again in {remaining} minute(s).",
        )

    if not auth.verify_pin(body.pin, target.hashed_pin):
        target.pin_failed_attempts = (target.pin_failed_attempts or 0) + 1
        if target.pin_failed_attempts >= MAX_FAILED_ATTEMPTS:
            target.pin_locked_until = utcnow() + timedelta(minutes=LOCKOUT_MINUTES)
        db.commit()
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Incorrect PIN")

    target.pin_failed_attempts = 0
    target.pin_locked_until = None
    target.last_login_at = utcnow()
    db.commit()

    # Durable audit trail — unlike Owner impersonation (routers/staff.py),
    # quick-switch previously left no record of who became whom.
    restaurant = get_restaurant_or_none(db, current_user)
    if restaurant:
        db.add(models.AgentAuditLog(
            restaurant_id=restaurant.id,
            action_type="quick_switch",
            agent_name="auth",
            entity_type="user",
            entity_id=target.id,
            reasoning=f"{current_user.email} quick-switched to {target.email}",
            approved_by=current_user.email,
        ))
        db.commit()

    access_token = auth.create_access_token(data=auth.login_token_data(target))
    return {"access_token": access_token, "token_type": "bearer"}


@router.put("/restaurant", response_model=RestaurantOut)
async def update_restaurant(
    data: RestaurantUpdate,
    current_user: models.User = Depends(auth.require_role(models.Role.ADMIN)),
    db: Session = Depends(get_db),
):
    """Onboarding wizard uses this to save restaurant profile. Admin-only."""
    restaurant = get_restaurant_or_none(db, current_user)
    if not restaurant:
        raise HTTPException(status_code=404, detail="Restaurant not found")

    if data.name is not None:
        restaurant.name = data.name
    if data.address is not None:
        restaurant.address = data.address
    if data.owner_phone is not None:
        # Normalize on write so it matches the normalized inbound WhatsApp number
        # at compare time (see routers/webhooks.py / phone_utils.py). Storing the
        # raw form silently broke owner-command matching for any non-E.164 entry.
        from phone_utils import normalize_phone
        restaurant.owner_phone = normalize_phone(data.owner_phone)
    if data.latitude is not None:
        restaurant.latitude = data.latitude
    if data.longitude is not None:
        restaurant.longitude = data.longitude
    db.commit()
    db.refresh(restaurant)
    return {
        "id": restaurant.id,
        "name": restaurant.name,
        "address": restaurant.address,
        "owner_phone": restaurant.owner_phone,
        "latitude": restaurant.latitude,
        "longitude": restaurant.longitude,
    }
