from typing import Dict, List, Optional, Union


def total(xs: List[int]) -> int:
    return sum(xs)


def find(d: Dict[str, int], k: str) -> Optional[int]:
    return d.get(k)


def show(x: Union[int, str]) -> str:
    return str(x)
