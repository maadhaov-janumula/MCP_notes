import asyncio
from fastmcp import Client


async def main():
    async with Client("http://localhost:8000/mcp", auth="oauth") as client:
        # Context manager auto-connects; fallback to private _connect for older versions.
        if hasattr(client, "connect"):
            await client.connect()  # type: ignore[attr-defined]
        else:
            await client._connect()  # type: ignore[attr-defined]

        # list_notes returns a CallToolResult; use .data for structured output
        list_result = await client.call_tool("list_notes")
        print("list_notes:", list_result.data)

        create_result = await client.call_tool(
            "create_note", {"title": "Hello", "body": "World"}
        )
        print("create_note raw:", create_result)
        created_note = create_result.data
        print("create_note data:", created_note)

        note_id = None
        if hasattr(created_note, "id"):
            note_id = created_note.id  # Pydantic model from fastmcp serializer
        elif isinstance(created_note, dict):
            note_id = created_note.get("id")
        elif isinstance(created_note, list) and created_note:
            note_id = created_note[0].get("id")

        if note_id:
            fetched_result = await client.call_tool("get_note", {"note_id": note_id})
            print("get_note:", fetched_result.data)
        else:
            print("No note id returned; skipping get_note.")


asyncio.run(main())


# import asyncio
# from fastmcp import Client
# from fastmcp.client.auth.oauth import OAuth
# from mcp.shared.auth import OAuthClientInformationFull
# from key_value.aio.stores.memory import MemoryStore  # replace with a persistent store if you want

# SERVER_URL = "http://localhost:8000/mcp"
# CLIENT_ID = "client_01KC19XWF8VK7RF02F1BSB2WQA"
# CLIENT_SECRET = "cccbe9f3122666c4ca4270fe781d6095c3ac00ec26468ed912b2674479a978a3"
# CALLBACK_PORT = 8765  # must match the redirect URI registered in AuthKit

# async def main():
#     oauth = OAuth(
#         SERVER_URL,
#         scopes="openid profile email",
#         token_storage=MemoryStore(),  # or a persistent AsyncKeyValue store
#         callback_port=CALLBACK_PORT,
#         client_name="Notes pre-registered client",
#     )

#     redirect_uri = f"http://localhost:{CALLBACK_PORT}/callback"
#     client_info = OAuthClientInformationFull(
#         client_id=CLIENT_ID,
#         client_secret=CLIENT_SECRET,
#         redirect_uris=[redirect_uri],
#         token_endpoint_auth_method="client_secret_post",
#         grant_types=["authorization_code", "refresh_token"],
#         response_types=["code"],
#         scope="openid profile email",
#     )
#     await oauth.token_storage_adapter.set_client_info(client_info)

#     async with Client(SERVER_URL, auth=oauth) as client:
#         print(await client.call_tool("list_notes"))
#         note = await client.call_tool("create_note", {"title": "Hello", "body": "World"})
#         print(await client.call_tool("get_note", {"note_id": note["id"]}))

# asyncio.run(main())
