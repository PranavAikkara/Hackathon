"""
Layer 3: Intelligent Reasoning - LangGraph Agent

Orchestrates the "Plan-then-Execute" workflow for spatial queries.
Uses LangGraph for state management and tool execution.
"""

import json
from dataclasses import dataclass, field
from typing import Annotated, Any, Optional, Sequence, TypedDict

# Load environment variables BEFORE importing litellm
from dotenv import load_dotenv
load_dotenv()

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage
from langgraph.graph import END, StateGraph
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode
from litellm import completion
from rich.console import Console

from config import get_settings
from .tools import AGENT_TOOLS

console = Console()


class AgentState(TypedDict):
    """State for the LangGraph agent."""
    messages: Annotated[Sequence[BaseMessage], add_messages]
    current_step: str
    dataset_info: Optional[dict]
    generated_sql: Optional[str]
    validation_result: Optional[dict]
    query_result: Optional[dict]
    error: Optional[str]


class OmniSpatialAgent:
    """
    LangGraph Agent for OmniSpatial spatial reasoning.
    
    Implements a multi-step workflow:
    1. Parse user query
    2. Search STAC for relevant datasets
    3. Query Knowledge Graph for context
    4. Generate SQL query
    5. Validate SQL with SQLGlot
    6. Execute with DuckDB
    7. Format results
    """
    
    def __init__(self):
        """Initialize the OmniSpatial Agent."""
        self.settings = get_settings()
        self.tools = AGENT_TOOLS
        self.tool_node = ToolNode(self.tools)
        self.graph = self._build_graph()
    
    def _call_llm(self, messages: list[dict], tools: Optional[list] = None) -> dict:
        """Call the LLM using litellm."""
        # Convert to litellm format
        litellm_messages = []
        for msg in messages:
            if isinstance(msg, HumanMessage):
                litellm_messages.append({"role": "user", "content": msg.content})
            elif isinstance(msg, AIMessage):
                litellm_messages.append({"role": "assistant", "content": msg.content})
            elif isinstance(msg, ToolMessage):
                litellm_messages.append({
                    "role": "tool",
                    "content": msg.content,
                    "tool_call_id": msg.tool_call_id,
                })
            elif isinstance(msg, dict):
                litellm_messages.append(msg)
        
        # Build tool definitions for litellm
        litellm_tools = None
        if tools:
            litellm_tools = []
            for tool in tools:
                tool_def = {
                    "type": "function",
                    "function": {
                        "name": tool.name,
                        "description": tool.description,
                        "parameters": tool.args_schema.schema() if hasattr(tool, 'args_schema') else {},
                    }
                }
                litellm_tools.append(tool_def)
        
        # Call LLM
        response = completion(
            model=self.settings.llm.model,
            messages=litellm_messages,
            tools=litellm_tools,
            temperature=self.settings.llm.temperature,
            max_tokens=self.settings.llm.max_tokens,
        )
        
        return response
    
    def _build_graph(self) -> StateGraph:
        """Build the LangGraph state machine."""
        
        def agent_node(state: AgentState) -> dict:
            """Main agent node that decides next action."""
            messages = list(state["messages"])
            
            # System prompt for spatial reasoning
            system_prompt = """You are OmniSpatial, an expert spatial data analyst. 
Your job is to help users query geospatial data stored in a Data Lakehouse.

Follow this workflow:
1. Use search_stac to find relevant datasets
2. Use query_knowledge_graph if you need context about regions or policies
3. Use generate_sql to create a query using the exact column names from STAC
4. Use validate_sql to ensure the query is correct
5. Use execute_spatial_query to run the validated query

Always use the exact column names from the STAC schema - never guess column names.
If you can't find relevant data, explain what data would be needed.

Be concise and focused on answering the user's spatial query."""

            # Add system message if not present
            if not any(isinstance(m, dict) and m.get("role") == "system" for m in messages):
                messages = [{"role": "system", "content": system_prompt}] + messages
            
            # Call LLM with tools
            response = self._call_llm(messages, self.tools)
            
            # Extract response
            ai_message = response.choices[0].message
            
            # Check for tool calls
            if hasattr(ai_message, 'tool_calls') and ai_message.tool_calls:
                # Return tool calls for processing
                tool_calls = []
                for tc in ai_message.tool_calls:
                    tool_calls.append({
                        "id": tc.id,
                        "name": tc.function.name,
                        "args": json.loads(tc.function.arguments) if tc.function.arguments else {},
                    })
                
                return {
                    "messages": [AIMessage(
                        content=ai_message.content or "",
                        tool_calls=tool_calls,
                    )],
                    "current_step": "tool_call",
                }
            else:
                # Final response
                return {
                    "messages": [AIMessage(content=ai_message.content or "")],
                    "current_step": "complete",
                }
        
        def should_continue(state: AgentState) -> str:
            """Determine if agent should continue or end."""
            messages = state["messages"]
            last_message = messages[-1] if messages else None
            
            if isinstance(last_message, AIMessage):
                if hasattr(last_message, 'tool_calls') and last_message.tool_calls:
                    return "tools"
            
            return "end"
        
        # Build the graph
        workflow = StateGraph(AgentState)
        
        # Add nodes
        workflow.add_node("agent", agent_node)
        workflow.add_node("tools", self.tool_node)
        
        # Add edges
        workflow.set_entry_point("agent")
        
        workflow.add_conditional_edges(
            "agent",
            should_continue,
            {
                "tools": "tools",
                "end": END,
            }
        )
        
        workflow.add_edge("tools", "agent")
        
        return workflow.compile()
    
    def query(self, user_query: str) -> dict:
        """
        Process a user query through the agent.
        
        Args:
            user_query: Natural language spatial query
            
        Returns:
            Dictionary with response and any query results
        """
        console.print(f"\n[bold blue]Query:[/bold blue] {user_query}")
        console.print("[yellow]Processing...[/yellow]")
        
        # Initialize state
        initial_state: AgentState = {
            "messages": [HumanMessage(content=user_query)],
            "current_step": "start",
            "dataset_info": None,
            "generated_sql": None,
            "validation_result": None,
            "query_result": None,
            "error": None,
        }
        
        try:
            # Run the graph
            final_state = self.graph.invoke(initial_state)
            
            # Extract final response
            messages = final_state.get("messages", [])
            final_message = messages[-1] if messages else None
            
            response = {
                "status": "success",
                "response": final_message.content if final_message else "No response",
                "steps": len(messages),
            }
            
            # Include any data from state
            if final_state.get("query_result"):
                response["data"] = final_state["query_result"]
            
            console.print(f"\n[bold green]Response:[/bold green]")
            console.print(response["response"])
            
            return response
            
        except Exception as e:
            console.print(f"[red]Error: {e}[/red]")
            return {
                "status": "error",
                "error": str(e),
            }
    
    def chat(self):
        """Interactive chat mode."""
        console.print(Panel.fit(
            "[bold blue]OmniSpatial Agent[/bold blue]\n"
            "Ask questions about your spatial data.\n"
            "Type 'exit' to quit.",
            border_style="blue"
        ))
        
        while True:
            try:
                user_input = console.input("\n[bold cyan]You:[/bold cyan] ")
                
                if user_input.lower() in ["exit", "quit", "q"]:
                    console.print("[yellow]Goodbye![/yellow]")
                    break
                
                if not user_input.strip():
                    continue
                
                self.query(user_input)
                
            except KeyboardInterrupt:
                console.print("\n[yellow]Interrupted. Goodbye![/yellow]")
                break


# Import Panel for chat
from rich.panel import Panel


def create_agent() -> OmniSpatialAgent:
    """Factory function to create an OmniSpatial agent."""
    return OmniSpatialAgent()
