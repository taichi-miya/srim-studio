"""保存データにコードとして残りうる、saved.* でない辞書キー（coded/coded_n/CodedError/DegraderError/msg の第1引数が文字列定数のもの）を列挙する。"""
import ast, pathlib, sys

NAMES = {"coded", "coded_n", "code_msg", "CodedError", "DegraderError", "msg", "MergeError", "SchedulerError"}
keys = set()
for f in pathlib.Path("srim_studio").rglob("*.py"):
    for node in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Call) and node.args:
            fn = node.func
            name = fn.id if isinstance(fn, ast.Name) else fn.attr if isinstance(fn, ast.Attribute) else ""
            a = node.args[0]
            if name in NAMES:
                if isinstance(a, ast.Constant) and isinstance(a.value, str) and not a.value.startswith("saved."):
                    keys.add(a.value)
                elif isinstance(a, ast.JoinedStr):
                    keys.add("F:" + ast.unparse(a))
for k in sorted(keys):
    print(k)
