from typing import List
from typing_extensions import TypedDict
from typing import Annotated
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder
from langchain_google_genai import ChatGoogleGenerativeAI
from langgraph.prebuilt import tools_condition, ToolNode
from langgraph.graph import StateGraph, START, END
from langgraph.graph.message import AnyMessage, add_messages
from langgraph.checkpoint.memory import MemorySaver
from langchain_mcp_adapters.tools import load_mcp_tools
import asyncio
import os
from fastmcp import Client

from dotenv import load_dotenv
load_dotenv()

async def create_graph(session):
    llm = ChatGoogleGenerativeAI(model=os.getenv("AI_MODEL", "gemini-3.6-flash"), api_key=os.getenv("GEMINI_API_KEY"))
    tools = await load_mcp_tools(session)
    llm_with_tool = llm.bind_tools(tools)
    prompt_template = ChatPromptTemplate.from_messages([
        ("system", "You are an AI assistant with access to a user management system. Use the available tool to perform user operations."),
        MessagesPlaceholder("messages")
    ])
    chat_llm = prompt_template | llm_with_tool

    # State Management
    class State(TypedDict):
        messages: Annotated[List[AnyMessage], add_messages]

    # Nodes
    def chat_node(state: State) -> State:
        state["messages"] = chat_llm.invoke({"messages": state["messages"]})
        return state

    # Building the graph
    graph_builder = StateGraph(State)
    graph_builder.add_node("chat_node", chat_node)
    graph_builder.add_node("tool_node", ToolNode(tools=tools))
    graph_builder.add_edge(START, "chat_node")
    graph_builder.add_conditional_edges("chat_node", tools_condition, {"tools": "tool_node", "__end__": END})
    graph_builder.add_edge("tool_node", "chat_node")
    graph = graph_builder.compile(checkpointer=MemorySaver())
    return graph

async def main():
    client = Client(os.getenv("MCP_SERVER_URL", "http://127.0.0.1:8090/llm/mcp/"))
    async with client:
        config = {"configurable": {"thread_id": 1234}}
        agent = await create_graph(client.session)
        while True:
            message = input("User: ")
            response = await agent.ainvoke({"messages": message}, config=config)
            content = response["messages"][-1].content
            if isinstance(content, list):
                content = "".join(part.get("text", "") for part in content if isinstance(part, dict))
            print("AI: " + str(content))

if __name__ == "__main__":
    asyncio.run(main())
