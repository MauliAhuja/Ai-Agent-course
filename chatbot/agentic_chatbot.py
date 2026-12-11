import hmac
import logging
import os
import uuid

import chainlit as cl
import dotenv
from agents import Runner, SQLiteSession
from openai import APIError, AuthenticationError
from openai.types.responses import ResponseTextDeltaEvent

from nutrition_agent import exa_search_mcp, nutrition_agent


dotenv.load_dotenv()
logger = logging.getLogger(__name__)


@cl.on_chat_start
async def on_chat_start() -> None:
    if exa_search_mcp is not None:
        await exa_search_mcp.connect()

    cl.user_session.set("agent_session", SQLiteSession(uuid.uuid4().hex))
    price_search_status = (
        "I can also look up approximate food prices online; please include your "
        "country or city."
        if exa_search_mcp is not None
        else "Online price lookup is unavailable until EXA_API_KEY is configured."
    )
    await cl.Message(
        content=(
            "Hi! I can look up calorie and kJ values from the project's food "
            "database and calculate totals from ingredient weights. Values are "
            f"per 100 g unless you provide another weight. {price_search_status} "
            "What would you like to check?"
        )
    ).send()


@cl.on_message
async def on_message(message: cl.Message) -> None:
    if not os.getenv("OPENAI_API_KEY"):
        await cl.Message(
            content="The chatbot is not configured yet. Add OPENAI_API_KEY to the environment."
        ).send()
        return

    session = cl.user_session.get("agent_session")
    if session is None:
        raise RuntimeError("The chat session was not initialized.")

    response = cl.Message(content="")
    try:
        result = Runner.run_streamed(
            nutrition_agent,
            message.content,
            session=session,
        )
        async for event in result.stream_events():
            if (
                event.type == "raw_response_event"
                and isinstance(event.data, ResponseTextDeltaEvent)
            ):
                await response.stream_token(event.data.delta)
        await response.update()
    except AuthenticationError:
        logger.exception("OpenAI authentication failed.")
        await cl.Message(
            content="OpenAI rejected the configured API key. Check OPENAI_API_KEY in the deployment environment."
        ).send()
    except APIError:
        logger.exception("The OpenAI request failed.")
        await cl.Message(
            content="The AI service could not complete that request. Please try again shortly."
        ).send()


@cl.password_auth_callback
def auth_callback(username: str, password: str) -> cl.User | None:
    configured_username = os.getenv("CHAINLIT_USERNAME")
    configured_password = os.getenv("CHAINLIT_PASSWORD")
    if not configured_username or not configured_password:
        logger.error("Chainlit login credentials are not configured.")
        return None

    if hmac.compare_digest(username, configured_username) and hmac.compare_digest(
        password, configured_password
    ):
        return cl.User(
            identifier=username,
            metadata={"provider": "credentials"},
        )
    return None
