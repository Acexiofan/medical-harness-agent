import logging
import os
import re
from pathlib import Path

from app.plugins.base import BasePlugin


logger = logging.getLogger(__name__)
EMBEDDING_MODEL_NAME = "all-MiniLM-L6-v2"


# Generic clinical wording must not make an unrelated knowledge-base chunk look
# relevant. Domain anchors such as 糖尿病、二甲双胍、青霉素 remain searchable.
GENERIC_TERMS = frozenset(
    {
        "患者",
        "病人",
        "医生",
        "主任",
        "如何",
        "怎么",
        "怎样",
        "什么",
        "哪些",
        "是否",
        "可以",
        "需要",
        "建议",
        "请问",
        "告知",
        "一下",
        "情况",
        "目前",
        "现在",
        "如果",
        "以及",
        "或者",
        "还是",
        "这个",
        "那个",
        "进行",
        "处理",
        "治疗",
        "用药",
        "药物",
        "服药",
        "注意",
        "评估",
        "检查",
        "方案",
        "原则",
        "风险",
        "问题",
        "症状",
        "病情",
        "临床",
        "医院",
        "门诊",
        "住院",
        "指导",
        "参考",
        "依据",
        "相关",
        "合并",
        "感染",
        "发热",
        "发烧",
        "出现",
        "应该",
        "能否",
        "有没有",
        "请给",
        "给出",
        "对应",
        "当前",
        "主要",
        "事项",
        "进一步",
        "下一步",
        "分析",
        "判断",
        "考虑",
        "可能",
        "时候",
        "并且",
        "因为",
        "所以",
        "结合",
        "针对",
        "有关",
        "关于",
        "控制",
        "适当",
    }
)


def informative_terms(text: str) -> set[str]:
    """Extract domain-bearing Chinese bigrams and Latin/number tokens."""
    normalized = text.lower()
    terms: set[str] = set()
    for sequence in re.findall(r"[\u4e00-\u9fff]+", normalized):
        for index in range(len(sequence) - 1):
            bigram = sequence[index : index + 2]
            if bigram not in GENERIC_TERMS:
                terms.add(bigram)
    for token in re.findall(r"[a-z0-9]{2,}", normalized):
        if token not in {"65", "70", "80"}:
            terms.add(token)
    return terms


def load_embedding_model():
    """Prefer the local cache; never block a request on the Hugging Face Hub."""
    try:
        from sentence_transformers import SentenceTransformer
    except Exception as import_error:
        logger.warning("嵌入模型依赖不可用，使用纯词面检索：%s", import_error)
        return None
    try:
        return SentenceTransformer(EMBEDDING_MODEL_NAME, local_files_only=True)
    except Exception as local_error:
        allow_download = os.getenv("RAG_ALLOW_MODEL_DOWNLOAD", "").strip().lower() in {
            "1",
            "true",
            "yes",
            "on",
        }
        if not allow_download:
            logger.warning(
                "未找到本地缓存的嵌入模型，已切换为纯词面检索（不访问网络）：%s",
                local_error,
            )
            return None
        logger.info("本地未找到嵌入模型，按 RAG_ALLOW_MODEL_DOWNLOAD 配置尝试下载")
        try:
            return SentenceTransformer(EMBEDDING_MODEL_NAME)
        except Exception:
            logger.exception("嵌入模型下载/加载失败，已切换为纯词面检索")
            return None


class MedicalRAGPlugin(BasePlugin):
    name = "search_medical_knowledge"
    description = (
        "检索临床指南、用药规范、过敏禁忌等医疗专业知识。"
        "仅返回与问题有直接词面关联且语义相近的知识库原文；未命中时不得编造依据。"
    )

    def __init__(self, lexical_only: bool | None = None):
        self.documents = self._read_documents()
        self.embedder = None
        self.client = None
        self.collection = None
        if lexical_only is None:
            lexical_only = os.getenv("RAG_MODE", "").strip().lower() in {
                "lexical",
                "lite",
                "lexical_only",
            }
        if lexical_only:
            return
        self.embedder = load_embedding_model()
        if self.embedder is None:
            return
        try:
            import chromadb

            self.client = chromadb.Client()
            self.collection = self.client.get_or_create_collection("medical_kb")
            self._load_docs()
        except Exception:
            logger.exception("向量索引初始化失败，切换为纯词面检索")
            self.embedder = None
            self.client = None
            self.collection = None

    def _read_documents(self) -> list[str]:
        kb_dir = Path(__file__).resolve().parent.parent / "data" / "knowledge"
        docs: list[str] = []
        for file_path in sorted(kb_dir.glob("*.txt")):
            heading = ""
            for raw_line in file_path.read_text(encoding="utf-8").splitlines():
                line = raw_line.strip()
                if not line:
                    continue
                # Preserve the section heading with every content chunk so
                # "糖尿病患者注意什么" can still retrieve the metformin guidance.
                if line.startswith("【") and line.endswith("】"):
                    heading = line
                    continue
                chunk = f"{heading} {line}".strip() if heading else line
                docs.append(chunk)
        return docs

    def _load_docs(self):
        if self.collection is None or self.collection.count() > 0 or not self.documents:
            return
        embeddings = [
            self.embedder.encode(chunk, normalize_embeddings=True).tolist()
            for chunk in self.documents
        ]
        ids = [f"doc_{index}" for index in range(len(self.documents))]
        self.collection.add(documents=self.documents, ids=ids, embeddings=embeddings)

    def execute(self, query: str, **kwargs):
        if not self.documents and (
            self.collection is None or self.collection.count() == 0
        ):
            return self._not_found()

        min_similarity = float(os.getenv("RAG_MIN_SIMILARITY", "0.25"))
        min_term_matches = int(os.getenv("RAG_MIN_TERM_MATCHES", "2"))
        strong_term_matches = int(os.getenv("RAG_STRONG_TERM_MATCHES", "4"))
        query_terms = informative_terms(query)
        if not query_terms:
            return self._not_found()

        semantic_available = (
            self.embedder is not None
            and self.collection is not None
            and self.collection.count() > 0
        )
        documents: list[str]
        distances: list[float]
        if semantic_available:
            try:
                query_embedding = self.embedder.encode(
                    query, normalize_embeddings=True
                ).tolist()
                result = self.collection.query(
                    query_embeddings=[query_embedding],
                    # The embedding model is primarily English-trained. Chinese
                    # lexical anchors can be strong even when cosine similarity
                    # is modest, so score every chunk, not only vector-top-k.
                    n_results=self.collection.count(),
                    include=["documents", "distances"],
                )
                documents = (result.get("documents") or [[]])[0]
                distances = (result.get("distances") or [[]])[0]
            except Exception:
                logger.exception("向量检索失败，切换为纯词面检索")
                semantic_available = False
        if not semantic_available:
            documents = list(self.documents)
            distances = [0.0] * len(documents)

        matches: list[tuple[str, float, int]] = []
        for document, distance in zip(documents, distances):
            similarity = max(0.0, 1.0 - float(distance) / 2.0)
            lexical_overlap = query_terms.intersection(informative_terms(document))
            if len(lexical_overlap) >= min_term_matches and (
                not semantic_available
                or similarity >= min_similarity
                or len(lexical_overlap) >= strong_term_matches
            ):
                matches.append((document, similarity, len(lexical_overlap)))

        if not matches:
            return self._not_found()

        # Prefer direct lexical relevance first, then semantic similarity.
        matches.sort(key=lambda item: (item[2], item[1]), reverse=True)
        matches = matches[:5]
        return {
            "status": "success",
            "results": [document for document, _, _ in matches],
            "scores": [round(score, 3) for _, score, _ in matches],
            "message": f"已命中 {len(matches)} 条与问题直接相关的知识库原文",
        }

    @staticmethod
    def _not_found() -> dict:
        return {
            "status": "not_found",
            "results": [],
            "scores": [],
            "message": "医学知识库未命中与问题直接相关的可引用依据",
        }
