"""
SQL Agent using LangGraph with ReAct pattern
- Uses SQL toolkit for database operations
- Includes query verification and error retry mechanism
- Optimized prompts for fast, accurate SQL generation
"""

import os
from typing import Annotated, TypedDict, Literal
from dotenv import load_dotenv

from langchain_openai import ChatOpenAI
from langchain_community.utilities import SQLDatabase
from langchain_community.agent_toolkits import SQLDatabaseToolkit
from langchain_core.messages import HumanMessage, AIMessage, SystemMessage, ToolMessage
from langchain_core.prompts import ChatPromptTemplate

from langgraph.graph import StateGraph, END, START
from langgraph.prebuilt import ToolNode
from langgraph.graph.message import add_messages

# Load environment variables
load_dotenv()

# Set default API key if not provided (will show error when used)
if not os.getenv("OPENAI_API_KEY"):
    os.environ["OPENAI_API_KEY"] = "sk-dummy-key-please-set-real-key"

# Database configuration - use absolute path for Heroku compatibility
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH = os.path.join(BASE_DIR, "social_media_data.db")

# Initialize database
db = SQLDatabase.from_uri(f"sqlite:///{DB_PATH}")

# Initialize LLM with optimized settings for speed
llm = ChatOpenAI(
    model="gpt-4o-mini",  # Fast and cost-effective
    temperature=0,  # Deterministic outputs for SQL
    max_tokens=1024,
    request_timeout=30,
)

# Create SQL toolkit
toolkit = SQLDatabaseToolkit(db=db, llm=llm)
tools = toolkit.get_tools()

# Create tool name mapping for quick lookup
tool_names = {tool.name: tool for tool in tools}

# Optimized system prompt for SQL generation with NLP responses
SYSTEM_PROMPT = """You are a helpful assistant for social media analytics. You can answer database questions AND have normal conversations.

CONVERSATION RULES (MOST IMPORTANT):
1. If user shares personal info (name, greetings, etc.) - respond naturally WITHOUT using tools
2. If user asks about their name or previous conversation - use the context provided, don't query database
3. ONLY use sql_db_query tool for actual DATA questions (posts, followers, likes, platforms, etc.)
4. For "hi", "hello", "my name is X", "what's my name" - just respond directly, NO database query needed

DATABASE SCHEMA (use ONLY for data questions):
- authors(id, author_name, created_at, updated_at)
- platforms(id, platform_name, created_at)  
- author_platforms(id, author_id, platform_id, platform_handle, followers, followings, total_posts, platform_url, created_at, updated_at)
- posts(id, author_platform_id, post_link, thumbnail_img, post_caption, total_likes, post_date, created_at, updated_at, total_comments, total_shares, total_views)

RELATIONSHIPS:
- author_platforms.author_id -> authors.id
- author_platforms.platform_id -> platforms.id
- posts.author_platform_id -> author_platforms.id

DATA FORMAT NOTES:
1. DATE: post_date like "31 October 1900" - years "1900" are actually 2024. Report as "October 31" without year.
2. LIKES: Mixed formats - "2.5K" or duplicated "215215" (means 215)
3. PLATFORMS: 'Facebook', 'Instagram', 'YouTube', 'TikTok'

SQL RULES (only when querying data):
1. Use sql_db_query for data questions
2. Use LIKE for dates: post_date LIKE '%October%'
3. Limit to 10 rows unless specified

RESPONSE RULES:
1. SHORT answers (1-3 sentences)
2. For greetings/personal info: respond naturally (e.g., "Nice to meet you, Talha!")
3. For "what's my name": check conversation context, respond with the name if shared earlier
4. NEVER show raw data like [(value,)]
5. NEVER say "I'll query..." - just answer

✅ "Nice to meet you, Talha!"
✅ "Your name is Talha, as you mentioned."
✅ "You have 3 posts on October 31 with 2.5K likes."

❌ Don't query database for greetings or name questions
❌ Don't show "1900" in dates
❌ Don't dump raw SQL results"""


class AgentState(TypedDict):
    """State for the SQL agent"""
    messages: Annotated[list, add_messages]
    query_attempts: int  # Track retry attempts
    last_error: str | None  # Store last error for retry logic


def create_agent_node(state: AgentState) -> dict:
    """Main agent node - decides actions and generates SQL"""
    messages = state["messages"]
    query_attempts = state.get("query_attempts", 0)
    last_error = state.get("last_error")
    
    # Build message list with system prompt
    system_msg = SystemMessage(content=SYSTEM_PROMPT)
    
    # Add retry context if there was an error
    if last_error and query_attempts > 0:
        retry_msg = HumanMessage(
            content=f"Previous query failed with error: {last_error}\nPlease fix the SQL and try again. Attempt {query_attempts + 1}/3."
        )
        all_messages = [system_msg] + list(messages) + [retry_msg]
    else:
        all_messages = [system_msg] + list(messages)
    
    # Bind tools and invoke
    llm_with_tools = llm.bind_tools(tools)
    response = llm_with_tools.invoke(all_messages)
    
    return {
        "messages": [response],
        "query_attempts": query_attempts,
        "last_error": None
    }


def execute_tools(state: AgentState) -> dict:
    """Execute SQL tools and capture errors"""
    messages = state["messages"]
    last_message = messages[-1]
    
    results = []
    error_occurred = None
    
    for tool_call in last_message.tool_calls:
        tool_name = tool_call["name"]
        tool_args = tool_call["args"]
        
        try:
            tool = tool_names[tool_name]
            result = tool.invoke(tool_args)
            
            # Check if result indicates an error
            if isinstance(result, str) and ("error" in result.lower() or "Error" in result):
                error_occurred = result
                
            results.append(
                ToolMessage(
                    content=str(result),
                    tool_call_id=tool_call["id"],
                    name=tool_name
                )
            )
        except Exception as e:
            error_msg = f"Tool execution error: {str(e)}"
            error_occurred = error_msg
            results.append(
                ToolMessage(
                    content=error_msg,
                    tool_call_id=tool_call["id"],
                    name=tool_name
                )
            )
    
    return {
        "messages": results,
        "last_error": error_occurred,
        "query_attempts": state.get("query_attempts", 0) + (1 if error_occurred else 0)
    }


def should_continue(state: AgentState) -> Literal["tools", "error_retry", "end"]:
    """Determine next step based on state"""
    messages = state["messages"]
    last_message = messages[-1]
    
    # Check if there are tool calls to execute
    if hasattr(last_message, "tool_calls") and last_message.tool_calls:
        return "tools"
    
    # Check if we need to retry due to error
    last_error = state.get("last_error")
    query_attempts = state.get("query_attempts", 0)
    
    if last_error and query_attempts < 3:
        return "error_retry"
    
    return "end"


def check_and_retry(state: AgentState) -> Literal["agent", "end"]:
    """Check tool results and decide if retry is needed - ALWAYS go back to agent to formulate response"""
    last_error = state.get("last_error")
    query_attempts = state.get("query_attempts", 0)
    
    # If there was an error and we haven't exceeded retry limit
    if last_error and query_attempts < 3:
        return "agent"
    
    # ALWAYS go back to agent after tool execution to generate natural language response
    # The agent will see the tool results and formulate a human-friendly answer
    return "agent"


def build_graph() -> StateGraph:
    """Build the LangGraph workflow"""
    workflow = StateGraph(AgentState)
    
    # Add nodes
    workflow.add_node("agent", create_agent_node)
    workflow.add_node("tools", execute_tools)
    
    # Set entry point
    workflow.add_edge(START, "agent")
    
    # Add conditional edges from agent
    workflow.add_conditional_edges(
        "agent",
        should_continue,
        {
            "tools": "tools",
            "error_retry": "agent",
            "end": END
        }
    )
    
    # Add conditional edges from tools (check for errors and retry)
    workflow.add_conditional_edges(
        "tools",
        check_and_retry,
        {
            "agent": "agent",
            "end": END
        }
    )
    
    return workflow.compile()


# Create the agent graph
agent = build_graph()


def run_query(user_input: str) -> str:
    """Run a natural language query against the database"""
    initial_state = {
        "messages": [HumanMessage(content=user_input)],
        "query_attempts": 0,
        "last_error": None
    }
    
    # Run the agent
    result = agent.invoke(initial_state)
    
    # Extract final response
    messages = result["messages"]
    
    # Get the last AI message (not tool message)
    for msg in reversed(messages):
        if isinstance(msg, AIMessage) and msg.content:
            return msg.content
    
    # If no AI message found, return tool results
    for msg in reversed(messages):
        if isinstance(msg, ToolMessage):
            return msg.content
    
    return "No response generated."


def run_query_with_memory(user_input: str, conversation_history: list) -> str:
    """Run a query with conversation memory for context"""
    
    # Build context from conversation history
    history_messages = []
    if conversation_history:
        # Create a summary of recent conversation
        context_summary = "Recent conversation:\n"
        for msg in conversation_history[-6:]:  # Last 6 messages for context
            role = "User" if msg['role'] == 'user' else "You"
            context_summary += f"- {role}: {msg['content'][:200]}\n"
        
        # Add context as a system-like message
        history_messages.append(HumanMessage(content=f"[Context from our conversation]\n{context_summary}\n\n[New question]: {user_input}"))
    else:
        history_messages.append(HumanMessage(content=user_input))
    
    initial_state = {
        "messages": history_messages,
        "query_attempts": 0,
        "last_error": None
    }
    
    # Run the agent
    result = agent.invoke(initial_state)
    
    # Extract final response
    messages = result["messages"]
    
    # Get the last AI message (not tool message)
    for msg in reversed(messages):
        if isinstance(msg, AIMessage) and msg.content:
            return msg.content
    
    # If no AI message found, return tool results
    for msg in reversed(messages):
        if isinstance(msg, ToolMessage):
            return msg.content
    
    return "No response generated."


def interactive_mode():
    """Run the agent in interactive mode"""
    print("\n" + "=" * 60)
    print("🔍 SQL Agent - Social Media Analytics Database")
    print("=" * 60)
    print("\nAsk questions about authors, platforms, and posts.")
    print("Type 'exit' or 'quit' to stop.\n")
    
    while True:
        try:
            user_input = input("📝 Your question: ").strip()
            
            if not user_input:
                continue
                
            if user_input.lower() in ["exit", "quit", "q"]:
                print("\n👋 Goodbye!")
                break
            
            print("\n⏳ Processing...\n")
            response = run_query(user_input)
            print(f"📊 Result:\n{response}\n")
            print("-" * 60 + "\n")
            
        except KeyboardInterrupt:
            print("\n\n👋 Goodbye!")
            break
        except Exception as e:
            print(f"\n❌ Error: {e}\n")


if __name__ == "__main__":
    interactive_mode()

