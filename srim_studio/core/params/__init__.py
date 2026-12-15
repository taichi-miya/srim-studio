"""引用が要る入力値（密度・結合エネルギー・イオン質量）の文献データと、おすすめ。"""
from srim_studio.core.params.model import ParamRecord, load_params
from srim_studio.core.params.recommend import candidates, cite_param, recommend_param

__all__ = ["ParamRecord", "load_params", "candidates", "recommend_param", "cite_param"]
