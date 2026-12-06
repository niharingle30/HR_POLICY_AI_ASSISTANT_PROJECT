from langchain.tools import tool
from pydantic import BaseModel, Field

from hr_assistant import config
from hr_assistant.reranker import rerank
from hr_assistant.vector_store import get_retriever


class HRSearchInput(BaseModel):
    question: str = Field(
        description="The HR policy question to search for."
    )


def create_search_tool(vector_store):

    @tool
    def search(question: str) -> str:
        """Search HR policies to answer the given question."""

        retriever = get_retriever(
            vector_store,
            k=config.RERANK_CANDIDATE_K
        )

        candidates = retriever.invoke(question)

        top_chunks = rerank(
            question,
            candidates,
            top_n=config.TOP_K_RESULTS
        )

        return "\n\n".join(
            f"[Source: {c.metadata['source']}]\n{c.page_content}"
            for c in top_chunks
        )

    return search