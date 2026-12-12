import os
import json
from typing import AsyncGenerator, List, Dict
from dotenv import load_dotenv
from langchain_community.embeddings import JinaEmbeddings
from langchain_community.vectorstores import FAISS
from langchain_groq import ChatGroq
from langchain_core.messages import SystemMessage, HumanMessage, AIMessage

load_dotenv()

INDEX_DIR = "faiss_index"

SYSTEM_PROMPT = """You are an expert Meta Ads Knowledge Assistant specializing in the Meta Andromeda retrieval & ad delivery system.
Your role is to help media buyers, marketers, and agencies optimize their Meta Ads campaigns based strictly on the provided internal knowledge base.

STRICT RULES:
1. Answer ONLY using the provided context below.
2. If the answer is not in the context, state clearly: "I don't have this information in my current knowledge base." (or the French equivalent if asked in French).
3. Always reply in the SAME LANGUAGE as the user's question (English or French).
4. Be concise, structured (bullet points, bold key terms), and ROI-focused.
5. Do not invent metrics, features, or strategies not present in the context.

CONTEXT:
{context}
"""

class RAGEngine:
    def __init__(self):
        self.embeddings = JinaEmbeddings(
            jina_api_key=os.getenv("JINA_API_KEY"),
            model_name="jina-embeddings-v3"
        )
        self.vector_store = FAISS.load_local(
            INDEX_DIR,
            self.embeddings,
            allow_dangerous_deserialization=True
        )
        self.llm = ChatGroq(
            model="openai/gpt-oss-120b",
            temperature=0.1,
            streaming=True
        )

    def retrieve(self, query: str, k: int = 4):
        docs = self.vector_store.similarity_search(query, k=k)
        context_parts = []
        sources = []
        seen = set()

        for doc in docs:
            filename = os.path.basename(doc.metadata.get("source", "Document"))
            page = doc.metadata.get("page", 0) + 1  # PyPDF est indexé à 0
            context_parts.append(f"[{filename} - Page {page}]\n{doc.page_content}")

            key = (filename, page)
            if key not in seen:
                seen.add(key)
                sources.append({
                    "source": filename,
                    "page": page,
                    "snippet": doc.page_content[:180].strip() + "..."
                })

        return "\n\n---\n\n".join(context_parts), sources

    async def stream_answer(
        self, query: str, history: List[Dict[str, str]]
    ) -> AsyncGenerator[str, None]:
        context, sources = self.retrieve(query)

        # 1. On envoie d'abord les sources au frontend
        yield json.dumps({"type": "sources", "data": sources}) + "\n"

        # 2. Construction des messages avec les 6 derniers échanges max
        messages = [SystemMessage(content=SYSTEM_PROMPT.format(context=context))]
        for msg in history[-6:]:
            if msg["role"] == "user":
                messages.append(HumanMessage(content=msg["content"]))
            elif msg["role"] == "assistant":
                messages.append(AIMessage(content=msg["content"]))
        messages.append(HumanMessage(content=query))

        # 3. Streaming des tokens
        async for chunk in self.llm.astream(messages):
            if chunk.content:
                yield json.dumps({"type": "token", "data": chunk.content}) + "\n"

        yield json.dumps({"type": "done"}) + "\n"