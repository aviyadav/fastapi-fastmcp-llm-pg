import json

from fastmcp import Client

client = Client("http://127.0.0.1:8090/llm/mcp/")

async def call_mcp():
    async with client:
        # Basic Server Authentication
        await client.ping()

        # List available operations
        tools = await client.list_tools()
        resources = await client.list_resources()
        resource_templates = await client.list_resource_templates()
        prompts = await client.list_prompts()

        print("\n===============================Tools===============================\n")
        print("\n".join([tool.name for tool in tools]))
        print("\n===============================Resources===============================\n")
        print("\n".join([resource.name for resource in resources]))
        print("\n===============================Resource Templates===============================\n")
        print("\n".join([resource_template.name for resource_template in resource_templates]))
        print("\n===============================Prompts===============================\n")
        print("\n".join([prompt.name for prompt in prompts]))

        # Call a tool
        try:
            result = await client.read_resource("resource://read_users_users")
            print("\n===============================Read Users Resource Result===============================\n")
            print(result[0].text)

            result = await client.call_tool("create_user_users", {"name": "John Doe", "email": "john.doe@example.com"})
            print("\n===============================Create User Tool Result===============================\n")
            print(result.content[0].text)

            created_user = json.loads(result.content[0].text)
            user_id = created_user["id"]

            result = await client.read_resource(f"resource://read_user_users/{user_id}")
            print("\n===============================Read User Resource Result===============================\n")
            print(result[0].text)

            result = await client.call_tool("update_user_users", {"user_id": user_id, "name": "Sam Smith", "email": "sam.smith@example.com"})
            print("\n===============================Update User Tool Result===============================\n")
            print(result.content[0].text)

            result = await client.call_tool("delete_user_users", {"user_id": user_id})
            print("\n===============================Delete User Tool Result===============================\n")
            print(result.content[0].text)

        except Exception as e:
            print("\n===============================Tool Error===============================\n")
            print(e)

if __name__ == "__main__":
    import asyncio
    asyncio.run(call_mcp())