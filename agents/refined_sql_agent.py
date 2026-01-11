import os
import re
import json
import sqlite3
from typing import TypedDict, Annotated, List, Literal, Union

from dotenv import load_dotenv
from langchain_openai import ChatOpenAI
from langchain_core.messages import HumanMessage, SystemMessage, AIMessage, BaseMessage
from langgraph.graph import StateGraph, END
from langgraph.graph.message import add_messages

# --- Configuration ---
load_dotenv()

# Setup Database Path
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH = os.path.join(BASE_DIR, "separate_media_db.db")

# Initialize LLM (Optimized for JSON/Structured output if needed later)
api_key = os.getenv("OPENAI_API_KEY")
if api_key:
    api_key = api_key.strip().replace("\n", "").replace("\r", "")

llm = ChatOpenAI(
    model="gpt-4o", 
    api_key=api_key,
    temperature=0,      # Deterministic for SQL
    max_tokens=2000,   # Enough for complex queries
)

# --- State Definition ---
class AgentState(TypedDict):
    messages: Annotated[list[BaseMessage], add_messages]
    original_question: str
    intent: Literal["DATABASE_QUERY", "GENERAL_CHAT", "ERROR"]
    sql_query: str                # Single optimized query
    sql_error: str                # Holds error message if SQL fails
    query_results: List[dict]     # Rows returned
    final_answer: str

# --- Schema & Prompts ---

SCHEMA = """
Table: youtube_data
- id, author_name, channel_url, subscribers (TEXT, e.g., "458K"), video_title, views (TEXT, e.g., "226,718 views"), likes, comments, post_date

Table: spotify_songs
- id, artist_name (Often NULL), song_title, song_url, all_time_streams (TEXT, e.g., "222,525,840"), release_date
- NOTE: Do NOT filter by artist_name unless explicitly asked.

Table: spotify_song_stats
- id, song_id, stat_date, streams (INT), listeners (INT)

Table: amazon_music_songs
- id, artist_name (Often 'N/A'), song_title, total_streams (INT), total_listeners (INT)

Table: pandora_lifetime_stats
- id, artist_name, total_spins, total_artist_stations
"""

# Few-Shot Examples to prevent syntax errors on text-numbers
FEW_SHOT_EXAMPLES = """
Examples:
1. User: "Top 5 most viewed YouTube videos"
   SQL: SELECT video_title, views FROM youtube_data ORDER BY CAST(REPLACE(REPLACE(views, ' views', ''), ',', '') AS INTEGER) DESC LIMIT 5;

2. User: "Total streams on Spotify"
    SQL: SELECT SUM(CAST(REPLACE(all_time_streams, ',', '') AS INTEGER)) FROM spotify_songs;

 3. User: "Top 5 Spotify songs"
    SQL: SELECT song_title, all_time_streams, release_date, song_url FROM spotify_songs ORDER BY CAST(REPLACE(all_time_streams, ',', '') AS INTEGER) DESC LIMIT 5;

 4. User: "How many songs on Amazon?"
    SQL: SELECT COUNT(*) FROM amazon_music_songs;
 """

# --- Helper Functions ---

def extract_sql_from_text(text: str) -> str:
    """
    Robustly extracts SQL code from LLM response.
    Handles markdown blocks ```sql ... ``` and plain text.
    """
    # Try to find content within ```sql ... ```
    match = re.search(r"```sql\s+(.*?)```", text, re.DOTALL | re.IGNORECASE)
    if match:
        return match.group(1).strip()
    
    # Fallback to ``` ... ```
    match = re.search(r"```\s+(.*?)```", text, re.DOTALL | re.IGNORECASE)
    if match:
        return match.group(1).strip()
        
    # Fallback to last statement if it looks like SQL
    lines = text.split('\n')
    sql_candidates = [line.strip() for line in lines if line.strip().upper().startswith(("SELECT", "INSERT", "UPDATE", "WITH"))]
    if sql_candidates:
        return "\n".join(sql_candidates)
        
    return text.strip()

def execute_sql(query: str) -> Union[List[dict], str]:
    """Executes SQL within a connection context."""
    try:
        # Use context manager for connection safety
        with sqlite3.connect(DB_PATH) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute(query)
            rows = cursor.fetchall()
            return [dict(row) for row in rows]
    except Exception as e:
        return str(e)

# --- Node Functions ---

def classify_intent(state: AgentState) -> AgentState:
    """Determines if the user needs data or just chatting."""
    prompt = f"""
    You are a router. Analyze the user input.
    The database contains specific data for:
    - YouTube (videos, views, subscribers for specific channels)
    - Spotify (songs, streams, stats)
    - Amazon Music (songs, streams)
    - Pandora (artist stats, placements)
    
    If the user asks about ANY of these metrics (views, songs, subscribers, streams, etc.), classify as "DATABASE_QUERY".
    Only use "GENERAL_CHAT" for greetings ("hi", "hello") or questions completely unrelated to social media stats (e.g. "what is the capital of France").
    
    Output ONLY one word: "DATABASE_QUERY" or "GENERAL_CHAT".
    
    Input: {state['original_question']}
    """
    response = llm.invoke([SystemMessage(content=prompt)])
    intent = response.content.strip().upper()
    
    if "DATABASE" in intent:
        state["intent"] = "DATABASE_QUERY"
    else:
        state["intent"] = "GENERAL_CHAT"
    return state

def generate_sql(state: AgentState) -> AgentState:
    """Generates SQL, correcting previous errors if any."""
    
    # Construct error context if we are in a retry loop
    error_context = f"\nPREVIOUS ERROR:\n{state['sql_error']}\nPlease fix the query." if state.get("sql_error") else ""
    
    system_msg = f"""
    You are a SQLite expert. {SCHEMA}
    
    {FEW_SHOT_EXAMPLES}
    
    CRITICAL RULES:
    1. Numeric columns in YouTube/Spotify often contain TEXT (e.g., "1,000", "5.2M").
       You MUST cast them to INTEGER/REAL to sort or sum.
       Pattern: CAST(REPLACE(REPLACE(col_name, ' suffix', ''), ',', '') AS INTEGER)
    2. DO NOT filter by artist_name in Spotify/Amazon unless explicitly asked (many are NULL).
    3. Return ONLY the SQL query. No markdown blocks, no explanation.
    
    User Question: {state['original_question']}
    {error_context}
    """
    
    response = llm.invoke([SystemMessage(content=system_msg)])
    clean_query = extract_sql_from_text(response.content)
    
    state["sql_query"] = clean_query
    # Clear previous error on new generation attempt
    state["sql_error"] = "" 
    return state

def execute_sql_node(state: AgentState) -> AgentState:
    """Executes the query. Checks for errors to trigger self-correction."""
    query = state["sql_query"]
    print(f"[DEBUG] SQL: {query}")
    
    # Basic safety check (prevent drop/delete)
    if any(keyword in query.upper() for keyword in ["DROP", "DELETE", "TRUNCATE", "ALTER"]):
        state["sql_error"] = "Unsafe operation detected."
        state["query_results"] = []
        return state

    result = execute_sql(query)
    
    if isinstance(result, str):
        # An error occurred
        state["sql_error"] = result
        state["query_results"] = []
    else:
        state["sql_error"] = "" # Clear error
        state["query_results"] = result
        
    return state

def check_results(state: AgentState) -> Literal["format_answer", "generate_sql"]:
    """
    Conditional Edge Logic:
    - If there is an SQL error, go back to 'generate_sql' to fix it.
    - If successful, go to 'format_answer'.
    """
    if state.get("sql_error"):
        return "generate_sql"
    return "format_answer"

def format_response(state: AgentState) -> AgentState:
    """Turns raw data into natural language."""
    
    # If we had an intent error or general chat routing
    if state["intent"] == "GENERAL_CHAT":
        system_prompt = """
        You are a strict assistant for a specific database.
        - If the user says 'hi', 'hello', or asks who you are, answer politely.
        - If the user asks ANY question that requires external knowledge (e.g., "what is the population of France", "who is the CEO of YouTube"), refuse to answer.
        - Say: "I can only provide information stored in the local separate_media_db database."
        """
        response = llm.invoke([SystemMessage(content=system_prompt), HumanMessage(content=state["original_question"])])
        state["final_answer"] = response.content
        return state

    # Format database results
    results_json = json.dumps(state["query_results"], default=str)
    
    prompt = f"""
    You are a data analyst. Answer the user's question STRICTLY based on the provided Data.
    
    Question: {state['original_question']}
    Data: {results_json}
    
    CRITICAL INSTRUCTIONS:
    1. Answer ONLY using the content in the 'Data' section above.
    2. Do NOT use any external knowledge.
    3. If the 'Data' list is empty, say "The requested information is not available in the database."
    4. SPOTIFY SPECIFIC: If 'song_title' is "Songs", list the 'all_time_streams' and 'release_date' or 'song_url' instead. Do NOT say data is unavailable just because titles are generic.
    5. Do NOT hallucinate.
    
    Formatting:
    - Be concise.
    - If the list is long, show top 5 and say "and more...".
    - Use bullet points for lists.
    """
    
    response = llm.invoke([SystemMessage(content=prompt)])
    state["final_answer"] = response.content
    return state

# --- Graph Construction ---

workflow = StateGraph(AgentState)

# Nodes
workflow.add_node("classify_intent", classify_intent)
workflow.add_node("generate_sql", generate_sql)
workflow.add_node("execute_sql", execute_sql_node)
workflow.add_node("format_response", format_response)

# Edges
workflow.set_entry_point("classify_intent")

# Conditional routing based on Intent
workflow.add_conditional_edges(
    "classify_intent",
    lambda state: "generate_sql" if state["intent"] == "DATABASE_QUERY" else "format_response",
    {
        "generate_sql": "generate_sql",
        "format_response": "format_response"
    }
)

# SQL Self-Correction Loop
workflow.add_edge("generate_sql", "execute_sql")
workflow.add_conditional_edges(
    "execute_sql",
    check_results,
    {
        "generate_sql": "generate_sql", # Retry on error
        "format_answer": "format_response"
    }
)

workflow.add_edge("format_response", END)

# Compile
app = workflow.compile()

# --- Interface ---

class OptimizedSQLAgent:
    def __init__(self):
        self.app = app

    def run(self, question: str) -> str:
        print(f"\n[Agent] Processing: {question}")
        
        initial_state: AgentState = {
            "messages": [],
            "original_question": question,
            "intent": "GENERAL_CHAT",
            "sql_query": "",
            "sql_error": "",
            "query_results": [],
            "final_answer": ""
        }
        
        try:
            final_state = self.app.invoke(initial_state)
            return final_state["final_answer"]
        except Exception as e:
            return f"System Error: {str(e)}"

if __name__ == "__main__":
    agent = OptimizedSQLAgent()
    print("-----------------------------------------------------------")
    print("OPTIMIZED SQL AGENT (Self-Correction Enabled)")
    print("-----------------------------------------------------------")

    while True:
        user_input = input("\nQuestion: ").strip()
        if user_input.lower() in ["exit", "quit"]:
            break
        
        answer = agent.run(user_input)
        print(f"\nAnswer: {answer}")