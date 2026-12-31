"""Setting up the admin and signing in to the console. These are the only requests that need no session."""

from typing import TYPE_CHECKING, Annotated

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field, StringConstraints

from agenteller.access import admin, password

if TYPE_CHECKING:
    from agenteller.server import Host


class SignIn(BaseModel):
    username: str = Field(max_length=200)
    password: str = Field(max_length=1000)


class Setup(BaseModel):
    code: str = Field(max_length=200)
    username: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
    password: str


def cookie_name(host: "Host") -> str:
    """Has the port in it, because browsers share cookies between all ports of a computer."""
    return f"agenteller_{host.port}"


def signed_in_only(host: "Host"):
    """What every other request has to pass."""

    async def check(request: Request) -> None:
        if not admin.is_signed_in(host.database, request.cookies.get(cookie_name(host))):
            raise HTTPException(401, "Sign in first.")

    return check


def create_sign_in(host: "Host") -> APIRouter:
    api = APIRouter(prefix="/api")
    attempts = admin.Attempts()

    def refuse_if_too_soon() -> None:
        if seconds := attempts.wait():
            text = f"Too many wrong attempts. Try again in {seconds} second{'' if seconds == 1 else 's'}."
            raise HTTPException(429, text, {"Retry-After": str(seconds)})

    def refuse(request: Request, log: str, detail: str, answer: str) -> HTTPException:
        attempts.was_wrong()
        address = request.client.host if request.client else "an unknown address"
        host.database.log(log, None, "security", f"From {address}. {detail}")
        return HTTPException(403, answer)

    def start_session(response: Response) -> None:
        # Not `secure`, because the console is plain HTTP on this computer and Safari would drop the cookie.
        response.set_cookie(
            cookie_name(host),
            admin.start_session(host.database),
            max_age=admin.LONGEST_SESSION,
            httponly=True,
            samesite="strict",
        )

    @api.get("/server")
    async def server() -> dict[str, int]:
        """Shows that the server is running."""
        return {"port": host.port}

    @api.get("/session")
    async def session(request: Request) -> dict[str, bool]:
        return {
            "needsSetup": not admin.exists(host.database),
            "isSignedIn": admin.is_signed_in(host.database, request.cookies.get(cookie_name(host))),
        }

    @api.post("/setup", status_code=204)
    async def set_up(new: Setup, request: Request, response: Response) -> None:
        async with attempts.one_at_a_time:
            if admin.exists(host.database):
                raise HTTPException(409, "The admin account already exists. Sign in instead.")
            refuse_if_too_soon()
            wrong_code = "That isn't the newest setup code."
            if not admin.is_setup_code(host.database, new.code):
                raise refuse(request, "Setup failed", "The setup code was wrong.", wrong_code)
            if problem := password.problem(new.password, new.username):
                raise HTTPException(422, problem)
            if not await admin.create(host.database, new.code, new.username, new.password):
                raise HTTPException(403, wrong_code)
            attempts.was_right()
        host.database.log("Admin account created", None, "security", "The setup code can't be used again.")
        start_session(response)

    @api.post("/session", status_code=204)
    async def sign_in(given: SignIn, request: Request, response: Response) -> None:
        async with attempts.one_at_a_time:
            refuse_if_too_soon()
            if not await admin.is_right(host.database, given.username, given.password):
                wrong = "The username or password is wrong."
                raise refuse(request, "Console sign-in failed", wrong, wrong)
            attempts.was_right()
        host.database.log("Signed in to the console", None, "security")
        start_session(response)

    @api.delete("/session", status_code=204)
    async def sign_out(request: Request, response: Response) -> None:
        if token := request.cookies.get(cookie_name(host)):
            admin.end_session(host.database, token)
        response.delete_cookie(cookie_name(host), httponly=True, samesite="strict")

    return api
