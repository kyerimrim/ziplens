"""법령 자료의 테이블과 읽기·교체."""

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    Column,
    Date,
    Engine,
    ForeignKey,
    Integer,
    MetaData,
    Table,
    Text,
    delete,
    insert,
    select,
)

from backend.core.session import engine as default_engine
from backend.law.schemas import LawData, LawStatus, StoredArticle

metadata = MetaData()

laws = Table(
    "laws",
    metadata,
    Column("law_name", Text, primary_key=True),
    Column("effective_date", Date, nullable=False),
    Column("collected_at", Date, nullable=False),
    Column("source_url", Text, nullable=False),
    Column("article_count", Integer, nullable=False),
)

law_articles = Table(
    "law_articles",
    metadata,
    Column("law_name", Text, ForeignKey("laws.law_name"), primary_key=True),
    Column("article_no", Integer, primary_key=True),
    Column("branch_no", Integer, primary_key=True),
    Column("title", Text, nullable=False),
    Column("text", Text, nullable=False),
    # 모델을 바꿔도 스키마를 고치지 않도록 차원을 고정하지 않고 인덱스도 두지 않는다.
    Column("embedding", Vector(), nullable=False),
    Column("model_id", Text, nullable=False),
    Column("dimension", Integer, nullable=False),
)


class LawRepository:
    def __init__(self, engine: Engine = default_engine) -> None:
        self.engine = engine

    def read(self) -> LawData:
        """두 조회가 같은 시점의 자료를 보도록 한 트랜잭션에서 읽는다."""
        # shortcut: 100여 행이라 벡터까지 모두 읽는다. 조문이 수천 개가 되면 DB에서 거른다.
        with self.engine.connect().execution_options(
            isolation_level="REPEATABLE READ", postgresql_readonly=True
        ) as connection:
            law_rows = connection.execute(select(laws)).mappings().all()
            rows = connection.execute(select(law_articles)).mappings().all()
        return LawData(
            laws=[LawStatus(**row) for row in law_rows],
            articles=[
                StoredArticle(**{**row, "embedding": [*map(float, row["embedding"])]})
                for row in rows
            ],
        )

    def replace(self, data: LawData) -> None:
        """트랜잭션 하나에서 모두 지우고 다시 넣는다."""
        with self.engine.begin() as connection:
            # 지운 행을 다른 적재가 동시에 다시 넣지 못하게 한다. 읽기는 막지 않는다.
            connection.exec_driver_sql("LOCK TABLE laws IN EXCLUSIVE MODE")
            connection.execute(delete(law_articles))
            connection.execute(delete(laws))
            connection.execute(insert(laws), [law.model_dump() for law in data.laws])
            connection.execute(
                insert(law_articles), [a.model_dump() for a in data.articles]
            )
