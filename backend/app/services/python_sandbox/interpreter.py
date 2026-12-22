"""A small Python expression/statement interpreter. No user code reaches exec or eval."""

from __future__ import annotations

import ast
import operator
import re
from io import StringIO

from . import MAX_OUTPUT
from .api import BUILTINS, MODULES, api_call, attribute

_BINARY = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
    ast.MatMult: operator.matmul,
    ast.BitAnd: operator.and_,
    ast.BitOr: operator.or_,
}
_COMPARE = {
    ast.Eq: operator.eq,
    ast.NotEq: operator.ne,
    ast.Lt: operator.lt,
    ast.LtE: operator.le,
    ast.Gt: operator.gt,
    ast.GtE: operator.ge,
    ast.Is: operator.is_,
    ast.IsNot: operator.is_not,
    ast.In: lambda a, b: a in b,
    ast.NotIn: lambda a, b: a not in b,
}
_UNARY = {ast.UAdd: operator.pos, ast.USub: operator.neg, ast.Not: operator.not_, ast.Invert: operator.invert}


def _binary(left, op, right):
    if type(op) not in _BINARY:
        raise ValueError("不支持该运算符")
    if (
        isinstance(op, ast.Pow)
        and isinstance(left, int)
        and isinstance(right, int)
        and left.bit_length() * right > 1_000_000
    ):
        raise ValueError("整数幂过大")
    if isinstance(op, ast.Mod) and isinstance(left, str):
        raise ValueError("请使用 f-string 格式化字符串")
    if isinstance(op, ast.Mult):
        for seq, count in ((left, right), (right, left)):
            if isinstance(seq, (str, list, tuple)) and isinstance(count, int) and len(seq) * count > 1_000_000:
                raise ValueError("重复次数过多")
    return _BINARY[type(op)](left, right)


class Interpreter:
    """Variables live only inside one request's worker. Imports are symbolic aliases."""

    def __init__(self, save_chart):
        self.values = {}
        self.modules = {}
        self.imports = {}
        self.functions = {**BUILTINS, "save_chart": save_chart, "print": self._print}

    def _print(self, *args, sep=" ", end="\n"):
        text = sep.join(map(str, args)) + end
        if len(text) + self.output.tell() > MAX_OUTPUT:
            raise ValueError("输出超过 32K 字符，请只打印摘要")
        self.output.write(text)

    def run(self, query: str) -> str:
        self.steps = 200_000
        self.output = StringIO()
        tree = ast.parse(query)
        self._block(tree.body)
        return self.output.getvalue()

    def _step(self):
        self.steps -= 1
        if self.steps < 0:
            raise ValueError("计算步数超过限制")

    def _assign(self, target, value):
        if isinstance(target, ast.Name):
            self.values[target.id] = value
        elif isinstance(target, (ast.Tuple, ast.List)):
            for item, element in zip(target.elts, value, strict=True):
                self._assign(item, element)
        elif isinstance(target, ast.Subscript):
            obj = self._expr(target.value)
            if type(obj) not in (list, dict) and type(obj).__name__ not in ("DataFrame", "Series", "ndarray"):
                raise ValueError("不允许修改此对象")
            obj[self._expr(target.slice)] = value
        else:
            raise ValueError("不允许修改对象属性")

    def _block(self, nodes):
        for node in nodes:
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name not in MODULES:
                        raise ValueError(f"禁止导入 {alias.name}")
                    self.modules[alias.asname or alias.name] = alias.name
            elif isinstance(node, ast.ImportFrom):
                for alias in node.names:
                    if not node.level and f"{node.module}.{alias.name}" in MODULES:
                        self.modules[alias.asname or alias.name] = f"{node.module}.{alias.name}"
                        continue
                    if node.level or alias.name not in MODULES.get(node.module, ()):
                        raise ValueError(f"禁止导入 {node.module}.{alias.name}")
                    self.imports[alias.asname or alias.name] = (node.module, alias.name)
            elif isinstance(node, ast.Expr):
                self._expr(node.value)
            elif isinstance(node, ast.Assign):
                value = self._expr(node.value)
                for target in node.targets:
                    self._assign(target, value)
            elif isinstance(node, ast.AugAssign) and isinstance(node.target, ast.Name):
                self._assign(node.target, _binary(self._expr(node.target), node.op, self._expr(node.value)))
            elif isinstance(node, ast.If):
                self._block(node.body if self._expr(node.test) else node.orelse)
            elif isinstance(node, ast.For):
                for value in self._expr(node.iter):
                    self._step()
                    self._assign(node.target, value)
                    self._block(node.body)
                self._block(node.orelse)
            elif isinstance(node, ast.Assert):
                if not self._expr(node.test):
                    raise AssertionError("断言失败")
            else:
                raise ValueError(f"不支持语句 {type(node).__name__}")

    def _expr(self, node, *, call=False):
        self._step()
        if node is None:
            return None
        if isinstance(node, ast.Constant) and type(node.value) in (int, float, complex, str, bool, type(None)):
            return node.value
        if isinstance(node, ast.Name):
            if node.id in self.values and not call:
                return self.values[node.id]
            if node.id in self.imports:
                return attribute(*self.imports[node.id], module=True, call=call)
            if node.id in ("int", "float", "str", "bool"):
                return BUILTINS[node.id]
            raise ValueError(f"变量未定义或不可用：{node.id}")
        if isinstance(node, ast.Attribute):
            if isinstance(node.value, ast.Name) and node.value.id in self.modules:
                return attribute(self.modules[node.value.id], node.attr, module=True, call=call)
            return attribute(self._expr(node.value), node.attr, call=call)
        if isinstance(node, ast.Call):
            if any(k.arg is None for k in node.keywords):
                raise ValueError("不支持动态关键字参数")
            if isinstance(node.func, ast.Name) and node.func.id in self.functions:
                function = self.functions[node.func.id]
            elif isinstance(node.func, (ast.Name, ast.Attribute)):
                function = self._expr(node.func, call=True)
            else:
                raise ValueError("不支持动态调用")
            args = [self._expr(arg) for arg in node.args]
            kwargs = {k.arg: self._expr(k.value) for k in node.keywords}
            return api_call(function, args, kwargs)
        if isinstance(node, ast.Subscript):
            return self._expr(node.value)[self._expr(node.slice)]
        if isinstance(node, ast.Slice):
            return slice(self._expr(node.lower), self._expr(node.upper), self._expr(node.step))
        if isinstance(node, (ast.Tuple, ast.List, ast.Set)):
            return {ast.Tuple: tuple, ast.List: list, ast.Set: set}[type(node)](self._expr(e) for e in node.elts)
        if isinstance(node, ast.Dict):
            return {self._expr(k): self._expr(v) for k, v in zip(node.keys, node.values, strict=True)}
        if isinstance(node, (ast.ListComp, ast.GeneratorExp)) and len(node.generators) == 1:
            gen = node.generators[0]
            result = []
            for item in self._expr(gen.iter):
                self._assign(gen.target, item)
                if all(self._expr(predicate) for predicate in gen.ifs):
                    result.append(self._expr(node.elt))
            return result
        if isinstance(node, ast.BinOp):
            return _binary(self._expr(node.left), node.op, self._expr(node.right))
        if isinstance(node, ast.UnaryOp):
            return _UNARY[type(node.op)](self._expr(node.operand))
        if isinstance(node, ast.BoolOp):
            for part in node.values:
                result = self._expr(part)
                if bool(result) == isinstance(node.op, ast.Or):
                    break
            return result
        if isinstance(node, ast.Compare):
            left = self._expr(node.left)
            for i, (op, right) in enumerate(zip(node.ops, node.comparators, strict=True)):
                if i and not result:
                    return result
                value = self._expr(right)
                result = _COMPARE[type(op)](left, value)
                left = value
            return result
        if isinstance(node, ast.IfExp):
            return self._expr(node.body if self._expr(node.test) else node.orelse)
        if isinstance(node, ast.JoinedStr):
            return "".join(self._expr(e) for e in node.values)
        if isinstance(node, ast.FormattedValue):
            spec = self._expr(node.format_spec) or ""
            if len(spec) > 24 or any(int(part) > MAX_OUTPUT for part in re.findall(r"\d+", spec)):
                raise ValueError("格式化宽度过大")
            return format(self._expr(node.value), spec)
        raise ValueError(f"不支持表达式 {type(node).__name__}")
