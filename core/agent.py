import os
import re

from langchain_huggingface import HuggingFaceEmbeddings
from langchain_chroma import Chroma
from langchain_ollama import OllamaLLM
from langchain_core.messages import HumanMessage, AIMessage

from core.router import route_question, extract_risk_score


print("Loading LLM and embeddings...")

MODEL_NAME = os.environ.get("LLM_MODEL", "mistral")
llm = OllamaLLM(model=MODEL_NAME)

embeddings = HuggingFaceEmbeddings(model_name="all-MiniLM-L6-v2")

DB_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "db")

vectorstore = Chroma(
    persist_directory=DB_PATH,
    embedding_function=embeddings
)

print("Agent ready.")


#Helpers

def _source_name(metadata: dict) -> str:
    """File name only. Works for both 'data\\file.pdf' (Windows-built DB) and 'data/file.pdf'."""
    raw = metadata.get("source", "Unknown")
    return re.split(r"[\\/]", raw)[-1]


def _retrieve(question: str, k: int = 4):
    docs = vectorstore.similarity_search(question, k=k)
    sources = sorted({_source_name(d.metadata) for d in docs})
    context = ""
    for i, doc in enumerate(docs):
        context += f"\n[Source {i+1} — {_source_name(doc.metadata)}]\n{doc.page_content}\n"
    return docs, sources, context


def _history_text(history) -> str:
    txt = ""
    for msg in (history or [])[-4:]:
        if isinstance(msg, HumanMessage):
            txt += f"User: {msg.content}\n"
        elif isinstance(msg, AIMessage):
            txt += f"Assistant: {msg.content}\n"
    return txt


#Main agent: automatic routing

def run_agent(question: str, history: list = None) -> dict:
    """
    1. THINK   : route the question to the right tool (keyword rules, see core/router.py)
    2. ACT     : call the tool (retrieval + LLM)
    3. OBSERVE : return a structured result
    """
    route = route_question(question)

    if route == "vague":
        return _ask_for_context()
    if route == "template":
        return _generate_template(question)
    if route == "compliance":
        return _compliance_check(question, history)
    if route == "risk":
        return _risk_assessment(question, history)
    return _search_gdpr(question, history)


#Tool 0: vague question -> ask for details (no LLM call)

def _ask_for_context() -> dict:
    return {
        "response": (
            "I need a bit more detail to give you a useful answer. "
            "Please describe what your company does with personal data, for example:\n\n"
            "- What data do you collect (emails, IP addresses, payment details...)?\n"
            "- Why do you collect it, and how long do you keep it?\n"
            "- Do you share it with third parties (analytics, hosting, marketing tools)?\n\n"
            "You can also ask a direct question about a GDPR rule, or request a template."
        ),
        "tool_used": "Clarification needed",
        "risk_score": None,
        "sources": []
    }


#Tool 1: GDPR document search (RAG)

def _search_gdpr(question: str, history: list = None) -> dict:
    print("   -> [Tool: Search] querying ChromaDB...")
    docs, sources, context = _retrieve(question, k=4)
    print(f"   -> [Tool: Search] got {len(docs)} chunks")

    history_txt = _history_text(history)

    prompt = f"""You are GDPR-Mentor, an expert GDPR compliance assistant for SMEs.
Answer based ONLY on the official documents provided below.
If the answer is not in the documents, say so clearly.

CONVERSATION HISTORY:
{history_txt if history_txt else "Start of conversation"}

OFFICIAL GDPR DOCUMENTS:
{context}

QUESTION: {question}

Provide a clear, structured answer. Always cite the specific article or
document section. Use plain language suitable for a non-legal SME owner."""

    print("   -> [Tool: Search] calling LLM, please wait...")
    response = llm.invoke(prompt)
    print("   -> [Tool: Search] done")

    return {
        "response": response,
        "tool_used": "GDPR Document Search",
        "risk_score": None,
        "sources": sources
    }


#Tool 2: Compliance check

def _compliance_check(question: str, history: list = None) -> dict:
    print("   -> [Tool: Compliance] querying ChromaDB...")
    docs, sources, context = _retrieve(question, k=4)
    print(f"   -> [Tool: Compliance] got {len(docs)} chunks")

    prompt = f"""You are a GDPR compliance expert for SMEs.
Evaluate the following practice or question against GDPR requirements.

OFFICIAL GDPR DOCUMENTS:
{context}

PRACTICE TO EVALUATE: {question}

Provide your analysis in this exact structure:

COMPLIANCE STATUS: [COMPLIANT / NON-COMPLIANT / REQUIRES ATTENTION]

Rules:
- Do not assume facts the user did not state. If the purpose, legal basis or other key facts are missing, use REQUIRES ATTENTION and list what is missing.
- Use NON-COMPLIANT only when the described practice clearly violates a specific article.
- Never mention "Source 1", "Source 2", etc.; cite article numbers or document names instead.

ANALYSIS:
- What GDPR says about this (cite specific articles)
- Why this practice is or is not compliant

REQUIRED ACTIONS:
- List of concrete steps the company must take

RISK LEVEL: [LOW / MEDIUM / HIGH]
RISK SCORE: [write a single integer from 1 to 10, where 10 is highest risk]

Keep the language simple and actionable for a small business owner."""

    print("   -> [Tool: Compliance] calling LLM, please wait...")
    response = llm.invoke(prompt)
    print("   -> [Tool: Compliance] done")

    return {
        "response": response,
        "tool_used": "Compliance Check",
        "risk_score": extract_risk_score(response),
        "sources": sources
    }


#Tool 3: Risk assessment

def _risk_assessment(question: str, history: list = None) -> dict:
    print("   -> [Tool: Risk] querying ChromaDB...")
    docs, sources, context = _retrieve(question, k=4)
    print(f"   -> [Tool: Risk] got {len(docs)} chunks")

    prompt = f"""You are a GDPR risk assessment expert.
Analyze the following situation and provide a detailed risk assessment.

GDPR REFERENCE DOCUMENTS:
{context}

SITUATION TO ASSESS: {question}

Provide your assessment in this exact structure:

OVERALL RISK SCORE: [write a single integer from 1 to 10]

TOP 3 RISKS IDENTIFIED:
1. [Risk name] — [Brief description] — Severity: [LOW/MEDIUM/HIGH]
2. [Risk name] — [Brief description] — Severity: [LOW/MEDIUM/HIGH]
3. [Risk name] — [Brief description] — Severity: [LOW/MEDIUM/HIGH]

IMMEDIATE ACTIONS REQUIRED:
- [Action 1]
- [Action 2]
- [Action 3]

RELEVANT GDPR ARTICLES: [List the specific articles that apply]

Be specific and practical for a small business with limited resources."""

    print("   -> [Tool: Risk] calling LLM, please wait...")
    response = llm.invoke(prompt)
    print("   -> [Tool: Risk] done")

    return {
        "response": response,
        "tool_used": "Risk Assessment",
        "risk_score": extract_risk_score(response),
        "sources": sources
    }


#Tool 4: Template generator

def _generate_template(question: str) -> dict:
    print("   -> [Tool: Template] querying ChromaDB...")
    docs, sources, context = _retrieve(question, k=3)
    print(f"   -> [Tool: Template] got {len(docs)} chunks")

    prompt = f"""You are a GDPR legal document expert.
Generate a professional, GDPR-compliant template based on the request below.
Base the template on official GDPR requirements from these documents:

{context}

REQUEST: {question}

Generate a complete, ready-to-use template with:
- All legally required sections under GDPR
- Clear placeholders marked as [COMPANY NAME], [DATE], etc.
- Plain language that non-lawyers can understand
- Reference to the relevant GDPR articles at the end

Make it practical and immediately usable by a small business."""

    print("   -> [Tool: Template] calling LLM, please wait...")
    response = llm.invoke(prompt)
    print("   -> [Tool: Template] done")

    return {
        "response": response,
        "tool_used": "Template Generator",
        "risk_score": None,
        "sources": sources
    }