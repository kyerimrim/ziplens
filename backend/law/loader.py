"""수집본을 DB에 적재한다: uv run python -m backend.law.loader"""

import sys
from pathlib import Path

from pydantic import BaseModel

from backend.law import embedding, snapshot, statutes
from backend.law.repository import LawRepository
from backend.law.schemas import LawData, LawStatus, StoredArticle


class LoadCounts(BaseModel):
    added: int
    changed: int
    deleted: int
    kept: int


def embed_text(law_name: str, number: str, title: str, text: str) -> str:
    return f"{law_name} {number}({title})\n{text}"


def _stored_text(article: StoredArticle) -> str:
    number = statutes.article_label(article.article_no, article.branch_no)
    return embed_text(article.law_name, number, article.title, article.text)


def load(
    data: snapshot.Snapshot,
    model: embedding.EmbeddingModel,
    repository: LawRepository,
) -> LoadCounts:
    """달라진 조문만 임베딩한 뒤 자료 전체를 한 번에 바꾼다."""
    old = {
        (a.law_name, a.article_no, a.branch_no): a for a in repository.read().articles
    }
    laws, articles, pending = [], [], []
    added = changed = 0
    for law in data.laws:
        laws.append(
            LawStatus(
                law_name=law.law_name,
                effective_date=law.effective_date,
                collected_at=data.collected_at,
                source_url=statutes.source_url(law.law_name),
                article_count=len(law.articles),
            )
        )
        for source in law.articles:
            number, branch = statutes.parse_article_number(source.article_number)
            article = StoredArticle(
                law_name=law.law_name,
                article_no=number,
                branch_no=branch,
                title=source.title,
                text=source.text,
                model_id=model.model_id,
                dimension=model.dimension,
                embedding=[],
            )
            before = old.get((law.law_name, number, branch))
            if (
                before is not None
                and _stored_text(before) == _stored_text(article)
                and (before.model_id, before.dimension)
                == (model.model_id, model.dimension)
            ):
                article.embedding = before.embedding
            else:
                pending.append(article)
                added += before is None
                changed += before is not None
            articles.append(article)

    vectors = embedding.embed_checked(model, [_stored_text(a) for a in pending])
    for article, vector in zip(pending, vectors, strict=True):
        article.embedding = vector
    repository.replace(LawData(laws=laws, articles=articles))
    new = {(a.law_name, a.article_no, a.branch_no) for a in articles}
    return LoadCounts(
        added=added,
        changed=changed,
        deleted=len(old.keys() - new),
        kept=len(articles) - added - changed,
    )


def main(
    path: Path = snapshot.SNAPSHOT_PATH,
    model: embedding.EmbeddingModel | None = None,
    repository: LawRepository | None = None,
) -> int:
    try:
        counts = load(
            snapshot.read(path),
            model or embedding.get_model(),
            repository or LawRepository(),
        )
    except Exception as error:  # noqa: BLE001
        reason = str(error) if type(error) is ValueError else type(error).__name__
        print(f"적재 실패: {reason}")
        return 1
    print(
        f"추가 {counts.added}, 변경 {counts.changed}, "
        f"삭제 {counts.deleted}, 유지 {counts.kept}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
