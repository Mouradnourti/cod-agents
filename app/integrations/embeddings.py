import uuid

from sqlalchemy.orm import Session

from app.db.models import KnowledgeItem


def embed(text: str) -> list[float] | None:
    # MOCK: no embedding provider is wired yet. A real implementation would call an
    # embeddings API (dimension must equal settings.embedding_dim) and return the vector.
    return None


def save_knowledge_item(
    db: Session, *, kind: str, title: str, content: str, metadata: dict | None = None
) -> KnowledgeItem:
    item = KnowledgeItem(
        id=uuid.uuid4(), kind=kind, title=title[:255], content=content,
        metadata_=metadata, embedding=embed(content),
    )
    db.add(item)
    db.commit()
    return item
