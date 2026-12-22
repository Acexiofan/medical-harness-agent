from typing import Annotated

from fastapi import Depends, HTTPException, Query


def clean_required(value: str, label: str, max_length: int) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise HTTPException(status_code=422, detail=f"{label}不能为空")
    if len(cleaned) > max_length:
        raise HTTPException(status_code=422, detail=f"{label}不能超过 {max_length} 个字符")
    return cleaned


def keyword_query(
    keyword: Annotated[
        str,
        Query(
            min_length=1,
            max_length=100,
            description="患者 ID、住院号、姓名或科室",
        ),
    ],
) -> str:
    return clean_required(keyword, "检索关键词", 100)


KeywordQuery = Annotated[str, Depends(keyword_query)]
