"""Default knowledge saver: stores a product-research result as a KnowledgeItem."""
from collections.abc import Callable
from typing import Any

from app.agents.product_research import ProductResearchOutput
from app.integrations.embeddings import save_knowledge_item


def research_content(out: ProductResearchOutput) -> str:
    signals = "\n".join(f"- [{s.strength}] {s.signal}" for s in out.demand_signals)
    return f"{out.reasoning}\n\nDemand signals:\n{signals}"


def make_db_knowledge_saver(session_factory: Callable[[], Any]) -> Callable[[ProductResearchOutput], None]:
    def save(out: ProductResearchOutput) -> None:
        with session_factory() as db:
            # save_knowledge_item computes the embedding via embed() (None for now).
            save_knowledge_item(
                db, kind="product_research", title=out.product_name, content=research_content(out),
                metadata={"product_score": out.product_score, "recommendation": out.recommendation},
            )
    return save
