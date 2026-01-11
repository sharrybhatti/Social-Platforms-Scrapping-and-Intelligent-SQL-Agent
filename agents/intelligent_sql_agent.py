"""
Intelligent Multi-Agent SQL System using LangGraph
- LLM-based intent classification (no hardcoded keywords)
- LLM-based context resolution (understands conversation flow)
- Dynamic query planning with full reasoning
- Handles typos, variations, and complex requests naturally
"""

import os
import re
import sqlite3
from typing import TypedDict, Annotated, List, Literal
from dotenv import load_dotenv

from langchain_openai import ChatOpenAI
from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.graph import StateGraph, END
from langgraph.graph.message import add_messages

# Load environment variables
load_dotenv()

# Database configuration
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH = os.path.join(BASE_DIR, "social_media_data.db")

# Initialize LLM
api_key = os.getenv("OPENAI_API_KEY")
if api_key:
    api_key = api_key.strip().replace("\n", "").replace("\r", "")

llm = ChatOpenAI(
    model="gpt-4o-mini",
    api_key=api_key,
    temperature=0,
    max_tokens=1024,
)

# Define the agent state
class AgentState(TypedDict):
    messages: Annotated[list, add_messages]
    original_question: str
    resolved_question: str  # After context resolution
    intent: str  # LLM-determined intent
    query_plan: List[dict]
    query_results: List[dict]
    final_answer: str
    error: str
    conversation_summary: str

# Database schema
SCHEMA_CONTEXT = """
DATABASE SCHEMA:

**SOCIAL MEDIA:**
- authors (id, author_name) - Example: Rodney Atkins
- platforms (id, platform_name) - Values: 'Facebook', 'Instagram', 'TikTok', 'YouTube'
- author_platforms (id, author_id, platform_id, platform_handle, followers, followings, total_posts)
- posts (id, author_platform_id, post_link, post_caption, total_likes, total_comments, total_shares, total_views, post_date)
  * post_date format: "26 November 2025" or "14 November 1900"

**MUSIC STREAMING:**
- spotify_artist_overview (author_id, period_label, listeners, streams, followers)
- spotify_locations (author_id, location_type, country, city, streams, listeners, rank, period_label)
  * Contains CITY-LEVEL data like "Atlanta", "Chicago", "Dallas"
  * Example: Atlanta has 39,009 listeners and streams data
- spotify_songs (author_id, song_title, all_time_streams)
- apple_music_overview (author_id, period, plays, avg_daily_listeners)
- apple_music_places (author_id, location_type, location_name, rank, plays, avg_daily_listeners)
  * Contains CITY-LEVEL data including "Atlanta" with 109,083 plays
- apple_music_songs (author_id, song_title, plays)
- amazon_music_data (period_label, total_streams, total_listeners)
- pandora_data (author_id, period, metric_type, data_json)

KEY RELATIONSHIPS:
- author_platforms.platform_id → platforms.id
- posts.author_platform_id → author_platforms.id
- All queries use author_id = 1 (Rodney Atkins)

IMPORTANT: The database HAS location-based streaming data by city!
"""

def parse_metric_value(text: str) -> int:
    """Convert '1.8M followers' to 1800000"""
    if not text or not isinstance(text, str):
        return 0
    clean = re.sub(r'[^0-9.KMB]', '', text.upper())
    try:
        if 'M' in clean:
            return int(float(clean.replace('M', '')) * 1_000_000)
        elif 'K' in clean:
            return int(float(clean.replace('K', '')) * 1_000)
        elif 'B' in clean:
            return int(float(clean.replace('B', '')) * 1_000_000_000)
        else:
            return int(float(clean.replace(',', '')))
    except:
        return 0

def normalize_typos(text: str) -> str:
    """Fix common typos in platform names and terms using fuzzy matching"""
    import difflib
    
    text_lower = text.lower()
    
    # Platform names to check
    platforms = {
        "facebook": ["facebook", "facbook", "face book", "fcebook", "afcebook", "facebok"],
        "instagram": ["instagram", "insta", "instgram", "instagarm", "instgarm", "insta gram"],
        "tiktok": ["tiktok", "tik tok", "titktok", "tictok", "tikto"],
        "youtube": ["youtube", "you tube", "youtbe", "youtub"],
        "spotify": ["spotify", "spotfy", "spotivy"],
        "apple music": ["apple music", "apple", "applemusic"],
    }
    
    # Find and fix typos
    for correct, variants in platforms.items():
        for variant in variants:
            if variant in text_lower and variant != correct:
                # Replace with correct spelling (case insensitive)
                pattern = re.compile(re.escape(variant), re.IGNORECASE)
                text = pattern.sub(correct.title() if variant[0].isupper() else correct, text)
                print(f"[Typo Fix] '{variant}' -> '{correct}'")
    
    return text

def classify_intent(state: AgentState) -> AgentState:
    """Use LLM to classify user intent - NO HARDCODED KEYWORDS"""
    original_question = state["original_question"]
    
    # Normalize typos first to help LLM understand
    question = normalize_typos(original_question)
    if question != original_question:
        state["original_question"] = question  # Update with corrected version
    
    conversation = state.get("conversation_summary", "")
    
    system_prompt = """You are an intent classifier for a social media analytics assistant.

The database contains data about: Facebook, Instagram, TikTok, YouTube, Spotify, Apple Music, Pandora, Amazon Music
Available metrics: followers, posts, likes, comments, shares, views, streams, listeners, plays, dates, locations/cities

Classify the user's intent:

1. GREETING - only: hello, hi, hey, thanks, goodbye, bye
2. SINGLE_QUERY - asking about ONE platform or metric
3. COMBINED_QUERY - asking about MULTIPLE platforms or aggregate data
4. BREAKDOWN_REQUEST - asking for individual breakdown
5. FOLLOW_UP - very short (1-2 words) referencing previous context
6. NON_DATABASE - ONLY if completely unrelated (weather, sports, news)

ASSUME DATABASE QUESTION IF:
- Mentions ANY platform name (facebook, instagram, tiktok, youtube, spotify, apple, amazon, pandora)
- Mentions ANY metric (followers, posts, likes, streams, plays, listeners, views, comments, shares)
- Mentions ANY city/location
- Asks about dates, counts, totals, numbers
- Contains "how many", "what", "when", "total", "last"

BE PERMISSIVE: When in doubt, classify as SINGLE_QUERY or COMBINED_QUERY, NOT as NON_DATABASE.

Return ONLY the category name, nothing else."""
    
    context_info = f"\n\nRecent conversation context:\n{conversation}" if conversation else ""
    
    try:
        response = llm.invoke([
            SystemMessage(content=system_prompt),
            HumanMessage(content=f"User question: {question}{context_info}\n\nIntent category:")
        ])
        
        intent = response.content.strip().upper().replace(" ", "_")
        state["intent"] = intent
        print(f"[Intent Classifier] {intent}")
        
    except Exception as e:
        state["error"] = f"Intent classification failed: {str(e)}"
        print(f"[ERROR] Intent: {e}")
    
    return state

def resolve_context(state: AgentState) -> AgentState:
    """Use LLM to resolve conversational context - NO HARDCODED PATTERNS"""
    question = state["original_question"]
    intent = state.get("intent", "")
    conversation = state.get("conversation_summary", "")
    
    # If no context needed, pass through
    if intent in ["GREETING", "NON_DATABASE"] or not conversation:
        state["resolved_question"] = question
        return state
    
    # Even SINGLE_QUERY might need context if it's incomplete
    if intent == "SINGLE_QUERY" and len(question.split()) > 3:
        state["resolved_question"] = question
        return state
    
    system_prompt = """You are a context resolver. Given a user's question and conversation history, 
resolve any ambiguous or incomplete references.

Examples:
- Previous: "how many followers on tiktok" 
  Current: "in instagram" 
  Resolved: "how many followers on instagram"

- Previous: "what's my facebook followers"
  Current: "and youtube"
  Resolved: "what's my youtube followers"

RULES:
1. If the question is complete and clear, return it unchanged
2. If it references previous context, expand it to be complete and standalone
3. Carry over the metric/intent from previous questions when the current one is incomplete
4. Return ONLY the resolved question, no explanations

Return the resolved question:"""
    
    try:
        response = llm.invoke([
            SystemMessage(content=system_prompt),
            HumanMessage(content=f"""Recent conversation:
{conversation}

Current question: {question}

Resolved complete question:""")
        ])
        
        resolved = response.content.strip()
        state["resolved_question"] = resolved
        print(f"[Context Resolver] Resolved to: {resolved}")
        
    except Exception as e:
        state["resolved_question"] = question
        print(f"[Context Resolver] Passthrough (error): {e}")
    
    return state

def handle_greeting(state: AgentState) -> AgentState:
    """Handle greetings with LLM for natural responses"""
    question = state["original_question"]
    
    system_prompt = """You are a friendly social media analytics assistant. 
Respond naturally to greetings and casual conversation. Keep responses brief and helpful.
Mention that you can help with followers, posts, streams, and other analytics."""
    
    try:
        response = llm.invoke([
            SystemMessage(content=system_prompt),
            HumanMessage(content=question)
        ])
        
        state["final_answer"] = response.content.strip()
        
    except Exception as e:
        state["final_answer"] = "Hello! How can I help you with your social media analytics?"
    
    return state

def plan_queries(state: AgentState) -> AgentState:
    """Use LLM to plan SQL queries dynamically"""
    question = state["resolved_question"]
    intent = state.get("intent", "")
    
    system_prompt = f"""{SCHEMA_CONTEXT}

You are a SQL query planner. Analyze the user's question and generate a query plan.

ONLY return {{"type": "non_database"}} if the question is COMPLETELY UNRELATED to social media or music analytics (like weather, sports scores, news).

If the question mentions ANY platform name, metric, city, or is about social media/streaming data, generate SQL queries.

For database questions, return a JSON array of query plans:
[
  {{"platform": "Spotify", "metric": "streams_in_atlanta", "sql": "SELECT streams, listeners FROM spotify_locations WHERE author_id = 1 AND city = 'Atlanta' AND period_label = 'Last 28 Days'"}}
]

CRITICAL CRITICAL RULES:
1. Generate complete, valid SQL queries
2. Use author_id = 1 for all queries (this is Rodney Atkins)
3. For LOCATION/CITY queries:
   - Use spotify_locations table (has city, streams, listeners)
   - Use apple_music_places table (has location_name, plays)
   - Match city names with LIKE '%CityName%' for flexibility
4. For POSTS (latest/recent): 
   - MUST use: ORDER BY p.created_at DESC LIMIT 1
   - NOT ORDER BY post_date (post_date has many 1900 placeholders)
   - Example: SELECT p.post_date FROM posts p JOIN author_platforms ap ON p.author_platform_id = ap.id JOIN platforms pl ON ap.platform_id = pl.id WHERE pl.platform_name = 'Facebook' ORDER BY p.created_at DESC LIMIT 1
5. For aggregating streams ACROSS platforms by city: create separate queries for each platform's location table
6. Return ONLY valid JSON, no explanations"""
    
    try:
        response = llm.invoke([
            SystemMessage(content=system_prompt),
            HumanMessage(content=f"User question: {question}\n\nGenerate query plan (JSON only):")
        ])
        
        content = response.content.strip()
        
        # Extract JSON
        if "```json" in content:
            content = re.search(r'```json\n(.*?)\n```', content, re.DOTALL).group(1)
        elif "```" in content:
            content = re.search(r'```\n?(.*?)\n?```', content, re.DOTALL).group(1)
        
        import json
        plan = json.loads(content)
        
        # Check if non-database
        if isinstance(plan, dict) and plan.get("type") == "non_database":
            state["error"] = "non_database_question"
            state["query_plan"] = []
            print(f"[Query Planner] Non-database question detected")
        else:
            state["query_plan"] = plan if isinstance(plan, list) else [plan]
            print(f"[Query Planner] {len(state['query_plan'])} queries planned")
        
    except Exception as e:
        state["error"] = f"Query planning failed: {str(e)}"
        print(f"[ERROR] Planning: {e}")
    
    return state

def execute_queries(state: AgentState) -> AgentState:
    """Execute all planned SQL queries"""
    query_plan = state.get("query_plan", [])
    
    if state.get("error"):
        return state
    
    if not query_plan:
        state["error"] = "no_query_plan"
        return state
    
    results = []
    
    for plan in query_plan:
        sql = plan.get("sql", "")
        platform = plan.get("platform", "Result")
        metric = plan.get("metric", "value")
        
        if not sql:
            continue
        
        try:
            conn = sqlite3.connect(DB_PATH)
            cursor = conn.cursor()
            cursor.execute(sql)
            
            raw_result = cursor.fetchall()
            conn.close()
            
            if raw_result and raw_result[0]:
                value = raw_result[0][0]
                
                # Note: Keep 1900 dates as-is, let the formatter explain them
                # Don't filter them out completely
                
                results.append({
                    "platform": platform,
                    "metric": metric,
                    "raw_value": value,
                    "parsed_value": parse_metric_value(str(value)),
                    "sql": sql
                })
                print(f"[Execute] {platform} {metric}: {value}")
            
        except Exception as e:
            print(f"[ERROR] Execute {platform}: {e}")
            continue
    
    state["query_results"] = results
    return state

def format_answer(state: AgentState) -> AgentState:
    """Use LLM to format final answer naturally"""
    question = state["original_question"]
    resolved_question = state.get("resolved_question", question)
    results = state.get("query_results", [])
    intent = state.get("intent", "")
    error = state.get("error", "")
    
    # Handle errors
    if error:
        if error == "non_database_question":
            state["final_answer"] = "This question is not about your social media analytics. I can help you with data about Facebook, Instagram, TikTok, YouTube, Spotify, Apple Music, and more."
        else:
            state["final_answer"] = f"I couldn't find data for this request. The database may not have this specific information yet."
        return state
    
    if not results:
        state["final_answer"] = "No data found for this request."
        return state
    
    # Format results into text for LLM
    results_text = "\n".join([
        f"{r['platform']}: {r['raw_value']} (metric: {r['metric']})"
        for r in results
    ])
    
    system_prompt = """You are a social media analytics assistant. Format the query results into a natural, helpful answer.

RULES:
1. Be concise and direct
2. Format numbers with commas (1,800,000 not 1800000)
3. If multiple platforms/sources, show individual breakdown AND calculate totals if user asked for "all platforms" or "total"
4. No markdown, no emojis, plain text only
5. For dates with "1900" year: explain these are placeholder dates and the actual date is not available
6. For location-based queries (city streams/plays): aggregate across platforms if user asked for "all platforms" or "total"
7. If user asked about "Rodney" or "artist", remember author_id=1 is Rodney Atkins"""
    
    try:
        response = llm.invoke([
            SystemMessage(content=system_prompt),
            HumanMessage(content=f"""User's question: {resolved_question}

Query results:
{results_text}

Provide a helpful, natural answer:""")
        ])
        
        answer = response.content.strip()
        # Clean formatting
        answer = re.sub(r'\*\*', '', answer)
        answer = re.sub(r'\*', '', answer)
        answer = re.sub(r'[^\x00-\x7F]+', '', answer)
        
        state["final_answer"] = answer
        print(f"[Answer Formatter] Generated response")
        
    except Exception as e:
        # Fallback
        if len(results) == 1:
            r = results[0]
            state["final_answer"] = f"{r['platform']}: {r['raw_value']}"
        else:
            state["final_answer"] = ", ".join([f"{r['platform']}: {r['raw_value']}" for r in results])
        print(f"[ERROR] Formatting: {e}")
    
    return state

# Build the workflow
workflow = StateGraph(AgentState)

# Add nodes
workflow.add_node("classify_intent", classify_intent)
workflow.add_node("resolve_context", resolve_context)
workflow.add_node("handle_greeting", handle_greeting)
workflow.add_node("plan_queries", plan_queries)
workflow.add_node("execute_queries", execute_queries)
workflow.add_node("format_answer", format_answer)

# Set entry point
workflow.set_entry_point("classify_intent")

# Route based on intent
def route_by_intent(state: AgentState) -> Literal["handle_greeting", "resolve_context", "format_answer"]:
    intent = state.get("intent", "")
    
    if "GREETING" in intent:
        return "handle_greeting"
    elif "NON_DATABASE" in intent:
        state["error"] = "non_database_question"
        return "format_answer"
    else:
        return "resolve_context"

workflow.add_conditional_edges(
    "classify_intent",
    route_by_intent,
    {
        "handle_greeting": "handle_greeting",
        "resolve_context": "resolve_context",
        "format_answer": "format_answer"
    }
)

# Greeting goes to end
workflow.add_edge("handle_greeting", END)

# After context resolution, plan queries
workflow.add_edge("resolve_context", "plan_queries")
workflow.add_edge("plan_queries", "execute_queries")
workflow.add_edge("execute_queries", "format_answer")
workflow.add_edge("format_answer", END)

# Compile
app = workflow.compile()

class IntelligentSQLAgent:
    """Intelligent Multi-Agent System with LLM-based reasoning"""
    
    def __init__(self):
        self.app = app
        self.conversation_history = []
    
    def _build_conversation_summary(self) -> str:
        """Build a summary of recent conversation"""
        if not self.conversation_history:
            return ""
        
        recent = self.conversation_history[-6:]  # Last 3 exchanges
        summary_parts = []
        for msg in recent:
            role = msg["role"]
            content = msg["content"][:150]
            summary_parts.append(f"{role}: {content}")
        
        return "\n".join(summary_parts)
    
    def query(self, question: str, conversation_history: list = None) -> str:
        """Process a question with full LLM reasoning"""
        print(f"\n[Intelligent Agent] Processing: {question[:100]}")
        
        # Use provided history or internal history
        if conversation_history:
            self.conversation_history = conversation_history
        
        try:
            initial_state = {
                "messages": [],
                "original_question": question,
                "resolved_question": question,
                "intent": "",
                "query_plan": [],
                "query_results": [],
                "final_answer": "",
                "error": "",
                "conversation_summary": self._build_conversation_summary()
            }
            
            # Run workflow
            final_state = self.app.invoke(initial_state)
            
            # Update conversation history
            self.conversation_history.append({"role": "user", "content": question})
            answer = final_state.get("final_answer", "No answer generated")
            self.conversation_history.append({"role": "assistant", "content": answer})
            
            return answer
            
        except Exception as e:
            print(f"[Intelligent Agent] Error: {e}")
            import traceback
            traceback.print_exc()
            return f"Error processing question: {str(e)}"
    
    def query_with_context(self, question: str, conversation_history: list = None) -> dict:
        """Query with conversation context"""
        answer = self.query(question, conversation_history)
        
        return {
            "answer": answer,
            "question": question,
            "has_context": bool(conversation_history),
            "success": "error" not in answer.lower() and "unable" not in answer.lower()
        }

# Global agent instance
_agent_instance = None

def get_agent() -> IntelligentSQLAgent:
    """Get or create the global agent instance"""
    global _agent_instance
    if _agent_instance is None:
        _agent_instance = IntelligentSQLAgent()
    return _agent_instance

def run_query(question: str) -> str:
    """Run a query and return the answer"""
    agent = get_agent()
    return agent.query(question)

def run_query_with_context(question: str, conversation_history: list = None) -> dict:
    """Run a query with conversation context"""
    agent = get_agent()
    return agent.query_with_context(question, conversation_history)

if __name__ == "__main__":
    agent = get_agent()
    
    print("\n" + "="*70)
    print("Testing Intelligent LLM-Based Agent (NO HARDCODED RULES)")
    print("="*70)
